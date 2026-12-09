"""App web: página de inicio para lanzar y retomar colmenas, y la vista en vivo de cada una."""

import asyncio
import base64
import json
import os
import string
import time
from contextlib import asynccontextmanager
from pathlib import Path

from starlette.applications import Starlette
from starlette.responses import FileResponse, JSONResponse, RedirectResponse, Response, StreamingResponse
from starlette.routing import Route

from . import arranque, db, herramientas as H, skills as SK, topologia as T
from .motor import Motor

WEB = Path(__file__).parent / "web"
SIN_CACHE = {"Cache-Control": "no-store, max-age=0"}  # tras actualizar Colmena, el navegador nunca muestra una página vieja


class Gestor:
    """Lleva las colmenas de una carpeta de ejecuciones y las que están en marcha en este proceso."""

    def __init__(self, base):
        self.base = Path(base).resolve()
        self.base.mkdir(parents=True, exist_ok=True)
        self.activas = {}  # id -> (motor, tarea)

    def ruta(self, eid):
        d = (self.base / eid).resolve()
        if d.parent != self.base or not (d / "colmena.db").exists():
            return None
        return d

    def activa(self, eid):
        par = self.activas.get(eid)
        return bool(par and not par[1].done())

    def resumen(self, d):
        con = db.conectar(str(d / "colmena.db"))
        try:
            cfg = db.meta_get(con, "config", {}) or {}
            fase = con.execute("SELECT datos FROM eventos WHERE tipo='estado' ORDER BY id DESC LIMIT 1").fetchone()
            ultimo = con.execute("SELECT MAX(ts) t FROM eventos").fetchone()["t"]
            nodos = con.execute("SELECT COUNT(*) c FROM nodos WHERE grupo IS NOT NULL").fetchone()["c"]
            turnos = con.execute("SELECT COALESCE(SUM(turnos),0) t FROM nodos").fetchone()["t"]
            return {
                "id": d.name, "objetivo": db.meta_get(con, "objetivo", "") or "", "titulo": H.titulo(con),
                "proyecto": cfg.get("proyecto"), "simulado": bool(cfg.get("simulado")),
                "fase": json.loads(fase["datos"])["fase"] if fase else "diseño",
                "nodos": nodos, "turnos": turnos, "resultado": bool(db.meta_get(con, "resultado")),
                "ultimo": ultimo or d.stat().st_mtime, "activa": self.activa(d.name),
            }
        finally:
            con.close()

    def listar(self):
        salida = []
        for d in self.base.iterdir():
            if (d / "colmena.db").exists():
                try:
                    salida.append(self.resumen(d))
                except Exception:
                    continue
        return sorted(salida, key=lambda r: r["ultimo"], reverse=True)

    def _arrancar(self, eid, motor):
        tarea = asyncio.create_task(motor.ejecutar())
        self.activas[eid] = (motor, tarea)
        return eid

    def lanzar(self, opciones, disponibles=None):
        cfg = arranque.configuracion(**opciones)
        cmd = arranque.comando_claude(cfg["simulado"])
        if not cmd:
            raise RuntimeError("No encuentro Claude Code. Instálalo y abre `claude` una vez para iniciar sesión.")
        cfg["claude_cmd"] = cmd
        cfg["plugin_dirs"] = SK.plugin_dirs()
        if disponibles is None:
            disponibles = SK.descubrir(arranque.resolver_claude(), cfg.get("proyecto"))
        elegidas = cfg.get("skills")
        cfg["skills_info"] = [sk for sk in disponibles if elegidas is None or sk["nombre"] in elegidas]
        eid = time.strftime("%Y-%m-%d_%H%M%S")
        while (self.base / eid).exists():
            time.sleep(1)
            eid = time.strftime("%Y-%m-%d_%H%M%S")
        return self._arrancar(eid, Motor(cfg, self.base / eid))

    def retomar(self, eid):
        d = self.ruta(eid)
        if d is None:
            raise RuntimeError("Esa colmena no existe.")
        if self.activa(eid):
            return eid
        previa = db.meta_get(db.inicializar(str(d / "colmena.db")), "config", {}) or {}
        previa.pop("claude_cmd", None)
        cfg = arranque.configuracion(**previa)
        cmd = arranque.comando_claude(cfg["simulado"])
        if not cmd:
            raise RuntimeError("No encuentro Claude Code.")
        cfg["claude_cmd"] = cmd
        cfg["plugin_dirs"] = SK.plugin_dirs()
        return self._arrancar(eid, Motor(cfg, d, continuar=True))

    def detener(self, eid):
        par = self.activas.get(eid)
        if par and not par[1].done():
            par[0].detener()
            return True
        return False


def _carpetas(ruta):
    p = Path(os.path.expanduser(ruta or "~")).resolve()
    while not p.is_dir() and p != p.parent:
        p = p.parent
    try:
        hijas = sorted((c.name for c in p.iterdir() if c.is_dir() and not c.name.startswith((".", "$"))),
                       key=str.lower)
    except PermissionError:
        hijas = []
    unidades = [f"{u}:\\" for u in string.ascii_uppercase if os.name == "nt" and os.path.exists(f"{u}:\\")]
    return {"ruta": str(p), "padre": str(p.parent) if p.parent != p else None, "carpetas": hijas, "unidades": unidades}


class CacheSkills:
    """La lista de skills se lee una vez (al abrir Colmena, en segundo plano) y se reutiliza unos minutos."""

    def __init__(self):
        self.datos = {}
        self.cerrojo = asyncio.Lock()

    async def obtener(self, proyecto=None, refrescar=False):
        clave = proyecto or ""
        async with self.cerrojo:
            guardado = self.datos.get(clave)
            if guardado and not refrescar and time.time() - guardado[0] < 300:
                return guardado[1]
            lista = await asyncio.to_thread(SK.descubrir, arranque.resolver_claude(), proyecto)
            self.datos[clave] = (time.time(), lista)
            return lista


def crear_app(gestor):
    sistema_cache = {}
    cache_skills = CacheSkills()

    async def precargar():
        try:
            await cache_skills.obtener()
        except Exception:
            pass

    def con_de(request):
        d = gestor.ruta(request.path_params["eid"])
        return (db.conectar(str(d / "colmena.db")), d) if d else (None, None)

    async def inicio(_):
        return FileResponse(WEB / "inicio.html", headers=SIN_CACHE)

    async def vista(request):
        if gestor.ruta(request.path_params["eid"]) is None:
            return RedirectResponse("/")
        return FileResponse(WEB / "index.html", headers=SIN_CACHE)

    async def vista_sin_barra(request):
        return RedirectResponse(f"/e/{request.path_params['eid']}/")

    async def icono(_):
        return FileResponse(WEB / "colmena.svg", media_type="image/svg+xml")

    async def sistema(_):
        if "claude" not in sistema_cache:
            cmd = arranque.resolver_claude()
            sistema_cache["claude"] = {"ruta": cmd[-1] if cmd else None,
                                       "version": await asyncio.to_thread(arranque.version_claude, cmd) if cmd else None}
        return JSONResponse({"claude": sistema_cache["claude"], "base": str(gestor.base),
                             "inicio": str(Path.home()), "por_defecto": arranque.POR_DEFECTO})

    async def ejecuciones(_):
        return JSONResponse(await asyncio.to_thread(gestor.listar))

    async def lanzar(request):
        datos = await request.json()
        permitidas = {"plan", "proyecto", "max_nodos", "max_paralelo", "modelo_orquestador", "permisos", "simulado",
                      "respuesta_inmediata", "skills", "ahorro", "opus_agentes"}
        opciones = {k: v for k, v in datos.items() if k in permitidas}
        if opciones.get("proyecto"):
            opciones["proyecto"] = os.path.expanduser(str(opciones["proyecto"]).strip().strip('"'))
        else:
            opciones["proyecto"] = None
        if "skills" in opciones and opciones["skills"] is not None:
            opciones["skills"] = [str(x) for x in opciones["skills"]]
        try:
            disponibles = await cache_skills.obtener(opciones["proyecto"])
            eid = gestor.lanzar(opciones, disponibles)
        except Exception as e:
            return JSONResponse({"error": str(e)}, status_code=400)
        return JSONResponse({"id": eid})

    async def accion(request):
        eid, que = request.path_params["eid"], request.path_params["accion"]
        try:
            if que == "retomar":
                gestor.retomar(eid)
            elif que == "detener":
                gestor.detener(eid)
            else:
                return JSONResponse({"error": "acción desconocida"}, status_code=404)
        except Exception as e:
            return JSONResponse({"error": str(e)}, status_code=400)
        return JSONResponse({"ok": True})

    async def skills_lista(request):
        try:
            lista = await cache_skills.obtener(request.query_params.get("proyecto") or None,
                                               bool(request.query_params.get("refrescar")))
        except Exception as e:
            return JSONResponse({"error": f"No he podido leer tus skills: {e}"}, status_code=500)
        return JSONResponse({"skills": lista, "biblioteca": str(SK.biblioteca())})

    async def skills_subir(request):
        datos = await request.json()
        try:
            contenido = base64.b64decode(datos.get("datos", ""))
            nombre = await asyncio.to_thread(SK.importar, str(datos.get("archivo", "skill.zip")), contenido)
            await cache_skills.obtener(refrescar=True)
        except Exception as e:
            return JSONResponse({"error": str(e)}, status_code=400)
        return JSONResponse({"nombre": nombre})

    async def skills_quitar(request):
        ok = await asyncio.to_thread(SK.quitar, request.path_params["nombre"])
        await cache_skills.obtener(refrescar=True)
        return JSONResponse({"ok": ok}, status_code=200 if ok else 404)

    async def carpetas(request):
        return JSONResponse(await asyncio.to_thread(_carpetas, request.query_params.get("ruta")))

    async def estado(request):
        c, d = con_de(request)
        if c is None:
            return JSONResponse({"error": "no existe"}, status_code=404)
        ultimo = c.execute("SELECT COALESCE(MAX(id),0) m FROM eventos").fetchone()["m"]
        fase = c.execute("SELECT datos FROM eventos WHERE tipo='estado' ORDER BY id DESC LIMIT 1").fetchone()
        mensajes = [dict(f) for f in c.execute(
            "SELECT id, de, para, ambito, substr(contenido,1,8000) contenido, ts FROM mensajes ORDER BY id DESC LIMIT 300")]
        entradas = [dict(f) for f in c.execute(
            "SELECT seccion, autor, substr(contenido,1,20000) contenido, ts FROM entradas ORDER BY id DESC LIMIT 300")]
        actividad = [{"id": f["id"], "ts": f["ts"], "tipo": f["tipo"], "datos": json.loads(f["datos"])} for f in c.execute(
            "SELECT * FROM eventos WHERE tipo IN ('pensamiento','herramienta','turno','error') ORDER BY id DESC LIMIT 400")]
        orq = c.execute("SELECT estado, turnos, coste FROM nodos WHERE id=?", (T.ORQUESTADOR,)).fetchone()
        consumo, gasto, accion = {}, [], {}
        for f in c.execute("SELECT ts, tipo, datos FROM eventos WHERE tipo IN ('turno','herramienta') ORDER BY id"):
            t = json.loads(f["datos"])
            if f["tipo"] == "herramienta":
                accion[t.get("nodo")] = (t.get("nombre", "") + (": " + t["resumen"] if t.get("resumen") else ""))[:120]
                continue
            u = t.get("uso") or {}
            tk = sum(int(u.get(k) or 0) for k in ("input_tokens", "cache_read_input_tokens",
                                                  "cache_creation_input_tokens", "output_tokens"))
            x = consumo.setdefault(t["nodo"], {"tokens": 0, "pasos": 0, "contexto": 0, "relecturas": 0})
            x["tokens"] += tk
            x["relecturas"] += int(u.get("cache_read_input_tokens") or 0)
            x["pasos"] += int(t.get("turnos_api") or 0)
            if t.get("contexto"):
                x["contexto"] = t["contexto"]
            gasto.append({"nodo": t["nodo"], "ts": f["ts"], "tokens": tk, "pasos": int(t.get("turnos_api") or 0),
                          "accion": accion.pop(t["nodo"], "")})
        cfg = db.meta_get(c, "config", {}) or {}
        cfg.pop("claude_cmd", None)
        return JSONResponse({
            "id": d.name, "activa": gestor.activa(d.name),
            "objetivo": db.meta_get(c, "objetivo", ""), "plan": db.meta_get(c, "plan", ""), "config": cfg,
            "titulo": H.titulo(c),
            "fase": json.loads(fase["datos"]) if fase else {"fase": "diseño", "texto": ""},
            "resultado": db.meta_get(c, "resultado"), "rama": db.meta_get(c, "rama"),
            "permisos": [dict(f) for f in c.execute(
                "SELECT id, nodo, herramienta, resumen, estado, ts FROM permisos ORDER BY id DESC LIMIT 100")][::-1],
            "topologia": T.snapshot_topologia(c), "orquestador": dict(orq) if orq else None,
            "mensajes": list(reversed(mensajes)), "entradas": list(reversed(entradas)),
            "actividad": list(reversed(actividad)), "ultimo_evento": ultimo, "consumo": consumo, "gasto": gasto[-500:],
        })

    async def eventos(request):
        c, _ = con_de(request)
        if c is None:
            return Response(status_code=404)
        desde = int(request.query_params.get("desde", 0))
        eid = request.path_params["eid"]

        async def flujo():
            nonlocal desde
            activa = None
            while not await request.is_disconnected():
                for ev in db.eventos_desde(c, desde):
                    desde = ev["id"]
                    yield f"id: {ev['id']}\ndata: {json.dumps(ev, ensure_ascii=False)}\n\n"
                ahora = gestor.activa(eid)
                if ahora != activa:
                    activa = ahora
                    yield f"event: activa\ndata: {json.dumps(ahora)}\n\n"
                yield ": latido\n\n"
                await asyncio.sleep(0.25)

        return StreamingResponse(flujo(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    async def mensaje(request):
        c, _ = con_de(request)
        datos = await request.json()
        ok = c is not None and H.mensaje_usuario(c, str(datos.get("texto", ""))[:20000])
        return JSONResponse({"ok": ok, "activa": gestor.activa(request.path_params["eid"])},
                            status_code=200 if ok else 400)

    async def renombrar(request):
        c, _ = con_de(request)
        datos = await request.json()
        ok = c is not None and not H.poner_titulo(c, None, str(datos.get("titulo", "")), autor=T.USUARIO).startswith("Error")
        return JSONResponse({"ok": ok}, status_code=200 if ok else 400)

    async def permiso(request):
        c, _ = con_de(request)
        datos = await request.json()
        ok = c is not None and H.resolver_permiso(c, int(datos.get("id", 0)), str(datos.get("decision", "")))
        return JSONResponse({"ok": ok}, status_code=200 if ok else 409)

    @asynccontextmanager
    async def ciclo_vida(_app):
        tarea = asyncio.create_task(precargar())
        yield
        tarea.cancel()

    return Starlette(lifespan=ciclo_vida, routes=[
        Route("/", inicio),
        Route("/colmena.svg", icono),
        Route("/api/sistema", sistema),
        Route("/api/ejecuciones", ejecuciones),
        Route("/api/lanzar", lanzar, methods=["POST"]),
        Route("/api/carpetas", carpetas),
        Route("/api/skills", skills_lista),
        Route("/api/skills", skills_subir, methods=["POST"]),
        Route("/api/skills/{nombre}", skills_quitar, methods=["DELETE"]),
        Route("/api/ejecuciones/{eid}/{accion}", accion, methods=["POST"]),
        Route("/e/{eid}", vista_sin_barra),
        Route("/e/{eid}/", vista),
        Route("/e/{eid}/api/estado", estado),
        Route("/e/{eid}/api/eventos", eventos),
        Route("/e/{eid}/api/mensaje", mensaje, methods=["POST"]),
        Route("/e/{eid}/api/permiso", permiso, methods=["POST"]),
        Route("/e/{eid}/api/titulo", renombrar, methods=["POST"]),
    ])
