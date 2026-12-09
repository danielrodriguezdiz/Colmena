"""Motor: despierta nodos con mensajes pendientes lanzando `claude -p` con tu sesión de Claude Code."""

import asyncio
import json
import os
import re
import shutil
import subprocess
import sys
import time
import uuid
from pathlib import Path

from . import db, herramientas as H, prompts, topologia as T

TOOLS_MCP = ["mi_contexto", "enviar_mensaje", "revisar_bandeja", "leer_pizarra", "escribir_pizarra"]
TOOLS_ORQ = TOOLS_MCP + ["poner_titulo", "definir_topologia", "ampliar_topologia", "otorgar_herramientas", "crear_seccion_pizarra", "finalizar"]
PATRON_AUTH = re.compile(r"not logged in|please run /login|invalid api key|authenticat|No encuentro el ejecutable", re.I)
PATRON_LIMITE = re.compile(r"usage limit|rate.?limit|hit your limit|429|overloaded|resets? (at|in)", re.I)


class Motor:
    def __init__(self, cfg, dir_ejecucion, continuar=False):
        self.cfg = cfg
        self.dir = Path(dir_ejecucion).resolve()  # los nodos se lanzan desde otra carpeta: rutas absolutas
        self.ruta_db = str(self.dir / "colmena.db")
        self.dir_trabajo = self.dir / "trabajo"
        self.dir_mcp = self.dir / "mcp"
        self.dir_logs = self.dir / "logs"
        for d in (self.dir_trabajo, self.dir_mcp, self.dir_logs):
            d.mkdir(parents=True, exist_ok=True)
        self.con = db.inicializar(self.ruta_db)
        self.en_curso = {}
        self.reintentos = {}
        self.no_antes = {}
        self.fatal = None
        self.parar = False
        self.rapida = None  # respuesta inmediata en curso (sesión bifurcada del orquestador)
        self.inicio_turno = {}
        self.ids_rapidos = set()  # respuestas dadas por la copia del orquestador
        self.contexto = {}        # tamaño de contexto (tokens) visto en el último turno de cada nodo
        self.pausa_hasta = 0.0
        self.avisos_inactividad = 0
        self.esperando = False
        self.resultado_escrito = bool(db.meta_get(self.con, "finalizado", False))
        self.ultimo_usuario = self._ultimo_usuario()
        self.proyecto = Path(cfg["proyecto"]).resolve() if cfg.get("proyecto") else None
        if self.proyecto:
            self.proyecto.mkdir(parents=True, exist_ok=True)
            self.cfg["proyecto"] = str(self.proyecto)
        self.turnos_totales = self.con.execute("SELECT COALESCE(SUM(turnos),0) t FROM nodos").fetchone()["t"]
        self.inicio = time.time()
        if not continuar:
            self._sembrar()

    # ---------- preparación ----------

    def _sembrar(self):
        c = self.cfg
        herr_orq = ["default"]
        with db.transaccion(self.con):
            db.meta_set(self.con, "config", {k: v for k, v in c.items() if k not in ("plan", "skills_info")})
            db.meta_set(self.con, "skills", c.get("skills_info") or [])
            self.con.execute(
                "INSERT OR IGNORE INTO nodos (id, grupo, rol, mision, modelo, herramientas, es_rep, sesion) VALUES (?,?,?,?,?,?,?,?)",
                (T.ORQUESTADOR, None, "Orquestador", "Diseñar la colmena, coordinarla y entregar el resultado.",
                 c["modelo_orquestador"], json.dumps(herr_orq), 0, str(uuid.uuid4())),
            )
            if not c["plan"]:
                db.evento(self.con, "estado", fase="esperando", texto="Escribe al orquestador para empezar.")
        if self.proyecto:
            self._rama_git()
        if c["plan"]:
            H.mensaje_usuario(self.con, "PLAN DEL USUARIO:\n\n" + c["plan"])
            with db.transaccion(self.con):
                db.meta_set(self.con, "objetivo", c["plan"][:400])
                db.evento(self.con, "estado", fase="diseño", texto="El orquestador está diseñando la topología.")
        self.ultimo_usuario = self._ultimo_usuario()

    def _rama_git(self):
        """Si el proyecto es un repositorio git, trabajamos en una rama propia para que puedas revisar el diff."""
        if self.cfg.get("sin_rama") or not (self.proyecto / ".git").exists() or not shutil.which("git"):
            return
        rama = "colmena/" + time.strftime("%Y%m%d-%H%M%S")
        r = subprocess.run(["git", "-C", str(self.proyecto), "checkout", "-b", rama], capture_output=True, text=True)
        with db.transaccion(self.con):
            if r.returncode == 0:
                db.meta_set(self.con, "rama", rama)
                db.evento(self.con, "sistema", texto=f"Trabajando en la rama git {rama}. Revisa luego con: git diff <tu-rama>...{rama}")
            else:
                db.evento(self.con, "sistema", texto=f"No pude crear la rama git ({r.stderr.strip()[:200]}); se trabaja en la rama actual.")

    def _ultimo_usuario(self):
        return self.con.execute("SELECT COALESCE(MAX(id),0) m FROM mensajes WHERE de=?", (T.USUARIO,)).fetchone()["m"]

    def _config_mcp(self, nodo):
        ruta = self.dir_mcp / f"{nodo}.json"
        raiz = str(Path(__file__).resolve().parent.parent)
        espera = int(self.cfg.get("espera_permiso", 600))
        env = {"COLMENA_DB": self.ruta_db, "COLMENA_NODO": nodo, "COLMENA_MAX_NODOS": str(self.cfg["max_nodos"]),
               "COLMENA_ESPERA_PERMISO": str(espera),
               "PYTHONPATH": raiz + os.pathsep + os.environ.get("PYTHONPATH", "")}
        # timeout por servidor: la consulta de permisos puede esperar al usuario varios minutos
        ruta.write_text(json.dumps({"mcpServers": {"colmena": {
            "command": sys.executable, "args": ["-m", "colmena.mcp_server"], "env": env,
            "timeout": (espera + 60) * 1000}}}, indent=2))
        return str(ruta)

    def _entorno(self):
        env = dict(os.environ)
        raiz = str(Path(__file__).resolve().parent.parent)
        env["PYTHONPATH"] = raiz + os.pathsep + env.get("PYTHONPATH", "")
        env["MCP_TOOL_TIMEOUT"] = str((int(self.cfg.get("espera_permiso", 600)) + 60) * 1000)
        if not self.cfg["permitir_api_key"]:
            # Sin clave de API, Claude Code usa la sesión iniciada con tu plan Pro/Max
            env.pop("ANTHROPIC_API_KEY", None)
            env.pop("ANTHROPIC_AUTH_TOKEN", None)
        return env

    def _comando(self, nodo, fila, sistema):
        orq = nodo == T.ORQUESTADOR
        asignadas = ["default"] if orq else json.loads(fila["herramientas"] or "[]")
        completo = "default" in asignadas
        reglas = T.HERRAMIENTAS_COMPLETAS + [h for h in asignadas if h != "default"] if completo else list(asignadas)
        if os.name == "nt" and any(T.nombre_base(h) == "Bash" for h in reglas):
            # En Windows, Claude Code solo ofrece Bash si encuentra Git Bash; si no, su terminal es PowerShell
            reglas += [h.replace("Bash", "PowerShell", 1) for h in reglas if T.nombre_base(h) == "Bash"]
        reglas = list(dict.fromkeys(reglas))
        mcp_tools = [f"mcp__colmena__{t}" for t in (TOOLS_ORQ if orq else TOOLS_MCP)]
        zonas = [] if orq or not self.proyecto else T.zonas_de(self.con, nodo)
        if zonas and {"Write", "Edit"} & set(reglas):
            # Escritura preaprobada solo dentro de las zonas del grupo; fuera, se pregunta al usuario
            reglas = [t for t in reglas if t not in ("Write", "Edit")]
            for z in zonas:
                reglas += [f"Edit({z.rstrip('/')}/**)", f"Write({z.rstrip('/')}/**)"]
        if orq:
            # El orquestador puede usar las skills que la colmena tenga disponibles
            elegidas = self.cfg.get("skills")
            reglas += ["Skill"] if elegidas is None else [f"Skill({n})" for n in elegidas]
        siempre = [f["herramienta"] for f in self.con.execute(
            "SELECT herramienta FROM permisos_siempre WHERE nodo IN (?, '*')", (nodo,))]
        permitidas = list(dict.fromkeys(reglas + siempre))
        disponibles = "default" if completo else ",".join(dict.fromkeys(T.nombre_base(h) for h in permitidas))
        if self.cfg.get("permisos", "preguntar") == "preguntar":
            modo = ["--permission-mode", "default", "--permission-prompt-tool", "mcp__colmena__pedir_permiso"]
        else:
            modo = ["--permission-mode", "dontAsk"]
        cmd = list(self.cfg["claude_cmd"]) + [
            "-p", "--output-format", "stream-json", "--verbose",
            "--model", self._modelo(fila),
            "--mcp-config", self._config_mcp(nodo), "--strict-mcp-config",
            "--tools", disponibles,
            "--allowedTools", ",".join(mcp_tools + permitidas),
            *modo,
            "--append-system-prompt-file", self._archivo_sistema(nodo, sistema),
        ]
        for d in self.cfg.get("plugin_dirs") or []:
            cmd += ["--plugin-dir", d]
        if self.cfg.get("ahorro"):
            cmd += ["--max-turns", str(self.cfg.get("max_pasos", 40))]
            if not orq and not any(h.startswith("Skill(") for h in asignadas):
                # Sin skills asignadas no necesita tus plugins, hooks ni la lista de skills: contexto más pequeño
                cmd += ["--setting-sources", "project,local", "--disable-slash-commands"]
        cmd += ["--resume", fila["sesion"]] if fila["iniciado"] else ["--session-id", fila["sesion"]]
        return cmd

    def _archivo_sistema(self, nodo, sistema):
        ruta = self.dir_mcp / f"{nodo}.sistema.md"
        ruta.write_text(sistema, encoding="utf-8")
        return str(ruta)

    def _cwd(self, fila):
        if self.proyecto:
            return self.proyecto
        if fila["grupo"] is None:
            return self.dir_trabajo
        # Cada grupo comparte una carpeta: colaboración por archivos dentro del grupo, aislada del resto
        d = self.dir_trabajo / fila["grupo"]
        d.mkdir(exist_ok=True)
        return d

    # ---------- turno de un nodo ----------

    def _modelo(self, fila):
        m = fila["modelo"] or "sonnet"
        if m == "opus" and fila["id"] != T.ORQUESTADOR and not self.cfg.get("opus_agentes"):
            return "sonnet"
        return m

    async def _turno(self, nodo):
        con = db.conectar(self.ruta_db)
        with db.transaccion(con):
            filas = con.execute("SELECT id, de, contenido, ambito, respondido FROM mensajes WHERE para=? AND entregado=0 ORDER BY id",
                                (nodo,)).fetchall()
            ids = [f["id"] for f in filas]
            con.execute(f"UPDATE mensajes SET entregado=1 WHERE id IN ({','.join('?' * len(ids))})", ids)
        if not filas:
            return
        fila = con.execute("SELECT * FROM nodos WHERE id=?", (nodo,)).fetchone()
        if fila["turnos"] >= self.cfg["max_turnos_nodo"]:
            with db.transaccion(con):
                db.evento(con, "sistema", texto=f"{nodo} alcanzó su máximo de turnos; se descartan sus mensajes.")
            return
        if nodo == T.ORQUESTADOR:
            sistema = prompts.sistema_orquestador(self.cfg["max_nodos"], self.cfg.get("proyecto"),
                                                  db.meta_get(con, "skills", []))
        else:
            sistema = prompts.sistema_nodo(H.contexto(con, nodo), bool(fila["es_rep"]), bool(self.cfg.get("ahorro")))
        if nodo == T.ORQUESTADOR and self.cfg.get("ahorro"):
            sistema += prompts.AHORRO
        del_usuario = [f for f in filas if f["de"] == T.USUARIO]
        prompt = prompts.turno(H.formatear_mensajes(filas), not fila["iniciado"],
                               usuario=bool(del_usuario), ya_respondido=bool(del_usuario) and all(f["respondido"] for f in del_usuario))
        nota = db.meta_get(con, f"relevo:{nodo}")
        if nota and not fila["iniciado"]:
            prompt = prompts.inicio_tras_relevo(nota, H.contexto(con, nodo) if nodo == T.ORQUESTADOR else None) + prompt
        tope_respuesta = con.execute("SELECT COALESCE(MAX(id),0) m FROM mensajes").fetchone()["m"]
        cmd = self._comando(nodo, fila, sistema)

        self._estado(con, nodo, "pensando")
        t0 = time.time()
        self.inicio_turno[nodo] = t0
        log = open(self.dir_logs / f"{nodo}.jsonl", "a", encoding="utf-8")
        resultado, error = None, None
        proc = None
        try:
            proc = await asyncio.create_subprocess_exec(
                *cmd, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE, cwd=self._cwd(fila), env=self._entorno(), limit=16 * 1024 * 1024)
            proc.stdin.write(prompt.encode())
            await proc.stdin.drain()
            proc.stdin.close()
            resultado = await asyncio.wait_for(self._leer_stream(con, nodo, proc, log),
                                               self.cfg["timeout_turno"] + int(self.cfg.get("espera_permiso", 600)))
            stderr = (await proc.stderr.read()).decode(errors="replace")
            await proc.wait()
            if resultado is None:
                error = stderr.strip()[-800:] or f"claude terminó con código {proc.returncode} sin resultado"
            elif resultado.get("subtype") == "error_max_turns":
                resultado["tope"] = True  # agotó los pasos del turno: no es un fallo, seguirá en otro turno
            elif resultado.get("is_error"):
                error = str(resultado.get("result") or resultado.get("subtype"))
        except asyncio.TimeoutError:
            proc.kill()
            error = f"turno de {nodo} cancelado por superar {self.cfg['timeout_turno']} s"
        except FileNotFoundError:
            error = "No encuentro el ejecutable de Claude Code. Instálalo y comprueba que `claude` funciona."
        except asyncio.CancelledError:
            # Parada pedida por el usuario: cortamos la sesión y devolvemos los mensajes a la bandeja
            try:
                proc.kill()
            except Exception:
                pass
            log.close()
            with db.transaccion(con):
                con.execute(f"UPDATE mensajes SET entregado=0 WHERE id IN ({','.join('?' * len(ids))})", ids)
            self._estado(con, nodo, "inactivo")
            raise
        finally:
            log.close()

        with db.transaccion(con):
            if error:
                # Devolvemos los mensajes a la bandeja para reintentar
                con.execute(f"UPDATE mensajes SET entregado=0 WHERE id IN ({','.join('?' * len(ids))})", ids)
                if not fila["iniciado"] or "already in use" in error:
                    # Un primer turno fallido deja la sesión a medias: el siguiente intento abre una nueva
                    con.execute("UPDATE nodos SET iniciado=0, sesion=? WHERE id=?", (str(uuid.uuid4()), nodo))
                if "already in use" in error:
                    db.evento(con, "sistema", texto=f"La sesión de {nodo} estaba ocupada; se abre una nueva.")
                elif "No conversation found" in error:
                    # La sesión se perdió: el nodo empieza una nueva (su contexto se reconstruye con la pizarra)
                    con.execute("UPDATE nodos SET iniciado=0, sesion=? WHERE id=?", (str(uuid.uuid4()), nodo))
                    db.evento(con, "sistema", texto=f"La sesión de {nodo} no existía; se abre una nueva.")
                elif PATRON_LIMITE.search(error):
                    espera = self.cfg["espera_limite"]
                    self.pausa_hasta = time.time() + espera
                    db.evento(con, "estado", fase="pausa", texto=f"Límite de uso alcanzado. Reintento en {espera // 60} min. ({error[:160]})")
                elif PATRON_AUTH.search(error):
                    self.fatal = error[:300]
                    db.evento(con, "error", nodo=nodo, texto=error[:600])
                    aviso = ("No puedo usar tu cuenta de Claude: la sesión de Claude Code ha caducado o no está iniciada. "
                             "Abre una terminal, escribe `claude` y entra con /login. Después escríbeme aquí y retomo el trabajo."
                             if not error.startswith("No encuentro") else
                             "No encuentro Claude Code en este equipo. Instálalo, abre `claude` una vez para iniciar sesión y vuelve a escribirme.")
                    cur = con.execute("INSERT INTO mensajes (de, para, contenido, ambito, ts, entregado) VALUES (?,?,?,?,?,1)",
                                      ("sistema", T.USUARIO, aviso, "sistema", time.time()))
                    db.evento(con, "mensaje", id=cur.lastrowid, de="sistema", para=T.USUARIO, ambito="sistema", contenido=aviso)
                else:
                    self.reintentos[nodo] = self.reintentos.get(nodo, 0) + 1
                    self.no_antes[nodo] = time.time() + 20 * self.reintentos[nodo]
                    if self.reintentos[nodo] > 3:
                        con.execute(f"UPDATE mensajes SET entregado=1 WHERE id IN ({','.join('?' * len(ids))})", ids)
                        db.evento(con, "sistema", texto=f"{nodo} falló 4 veces seguidas; se descartan esos mensajes.")
                    db.evento(con, "error", nodo=nodo, texto=error[:600])
            else:
                self.reintentos.pop(nodo, None)
                coste = float(resultado.get("total_cost_usd") or 0)
                con.execute("UPDATE nodos SET iniciado=1, turnos=turnos+1, coste=coste+? WHERE id=?", (coste, nodo))
                self.turnos_totales += 1
                db.evento(con, "turno", nodo=nodo, segundos=round(time.time() - t0, 1), coste=coste,
                          turnos_api=resultado.get("num_turns"), uso=resultado.get("usage"),
                          contexto=self.contexto.get(nodo, 0), tope=bool(resultado.get("tope")))
                if resultado.get("tope"):
                    cur = con.execute("INSERT INTO mensajes (de, para, contenido, ambito, ts) VALUES (?,?,?,?,?)", (
                        "sistema", nodo, "Agotaste el tope de pasos del turno anterior. Continúa donde lo dejaste; "
                        "si ya tienes algo útil, entrégalo antes de seguir.", "sistema", time.time()))
                    db.evento(con, "sistema", texto=f"{nodo} agotó los {self.cfg.get('max_pasos', 40)} pasos del turno; seguirá en otro.")
                if del_usuario and not all(f["respondido"] for f in del_usuario):
                    contesto = any(f["id"] not in self.ids_rapidos for f in con.execute(
                        "SELECT id FROM mensajes WHERE de=? AND para=? AND id>?", (T.ORQUESTADOR, T.USUARIO, tope_respuesta)))
                    texto = str(resultado.get("result") or "").strip()
                    if not contesto and texto:
                        # No usó enviar_mensaje: su texto final es la respuesta, para que nada quede sin contestar
                        self._responder_usuario(con, texto[:6000], [f["id"] for f in del_usuario])
        if (not error and self.cfg.get("ahorro")
                and self.contexto.get(nodo, 0) > int(self.cfg.get("relevo_tokens", 80000))):
            await self._relevo(con, nodo)
        self._estado(con, nodo, "error" if error and not PATRON_LIMITE.search(error or "") else "inactivo")

    async def _relevo(self, con, nodo):
        """El contexto del nodo es demasiado grande: deja una nota de relevo y sigue en una sesión limpia."""
        fila = con.execute("SELECT * FROM nodos WHERE id=?", (nodo,)).fetchone()
        archivo = self.dir_mcp / f"{nodo}.sistema.md"
        sistema = archivo.read_text(encoding="utf-8") if archivo.exists() else ""
        # Misma configuración que sus turnos (el historial necesita las mismas herramientas declaradas),
        # pero sin poder usarlas ni preguntar permisos: solo escribe la nota
        cmd = self._comando(nodo, fila, sistema)
        i = cmd.index("--permission-mode")
        cmd[i + 1] = "dontAsk"
        if "--permission-prompt-tool" in cmd:
            j = cmd.index("--permission-prompt-tool")
            del cmd[j:j + 2]
        i = cmd.index("--allowedTools")
        cmd[i + 1] = "mcp__colmena__mi_contexto"
        if "--max-turns" in cmd:
            cmd[cmd.index("--max-turns") + 1] = "3"
        else:
            cmd += ["--max-turns", "3"]
        texto = ""
        try:
            proc = await asyncio.create_subprocess_exec(
                *cmd, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
                cwd=self._cwd(fila), env=self._entorno(), limit=16 * 1024 * 1024)
            proc.stdin.write(prompts.RELEVO.encode())
            await proc.stdin.drain()
            proc.stdin.close()
            async def leer():
                nonlocal texto
                async for linea in proc.stdout:
                    try:
                        ev = json.loads(linea)
                    except json.JSONDecodeError:
                        continue
                    if ev.get("type") == "result" and not ev.get("is_error"):
                        texto = str(ev.get("result") or "").strip()
            await asyncio.wait_for(leer(), 300)
            await proc.wait()
        except (asyncio.TimeoutError, OSError):
            return
        if len(texto) < 40:
            return
        seccion = "global" if nodo == T.ORQUESTADOR else f"grupo-{fila['grupo']}"
        with db.transaccion(con):
            db.meta_set(con, f"relevo:{nodo}", texto[:8000])
            con.execute("UPDATE nodos SET iniciado=0, sesion=? WHERE id=?", (str(uuid.uuid4()), nodo))
            con.execute("INSERT INTO entradas (seccion, autor, contenido, ts) VALUES (?,?,?,?)", (seccion, nodo, texto[:20000], time.time()))
            db.evento(con, "pizarra", seccion=seccion, autor=nodo, contenido=texto[:20000], reemplazar=False)
            db.evento(con, "sistema", texto=f"{nodo} ha renovado su sesión para ahorrar tokens ({self.contexto.get(nodo, 0) // 1000}k de contexto). "
                                           "Su nota de relevo está en la pizarra.")
        self.contexto[nodo] = 0

    def _responder_usuario(self, con, texto, ids):
        cur = con.execute("INSERT INTO mensajes (de, para, contenido, ambito, ts, entregado) VALUES (?,?,?,?,?,1)",
                          (T.ORQUESTADOR, T.USUARIO, texto, "consejo", time.time()))
        db.evento(con, "mensaje", id=cur.lastrowid, de=T.ORQUESTADOR, para=T.USUARIO, ambito="consejo", contenido=texto[:4000])
        if ids:
            con.execute(f"UPDATE mensajes SET respondido=1 WHERE id IN ({','.join('?' * len(ids))})", ids)
        return cur.lastrowid

    async def _respuesta_rapida(self, ids):
        """El orquestador está a mitad de un turno: una copia de su sesión (--fork-session) contesta
        ya al usuario, con todo su contexto, sin interrumpir el turno en curso."""
        con = db.conectar(self.ruta_db)
        fila = con.execute("SELECT * FROM nodos WHERE id=?", (T.ORQUESTADOR,)).fetchone()
        filas = con.execute(f"SELECT id, contenido FROM mensajes WHERE id IN ({','.join('?' * len(ids))})", ids).fetchall()
        if not fila or not filas:
            return
        texto_usuario = "\n\n".join(f["contenido"] for f in filas)
        prompt = ("El usuario te acaba de escribir mientras estás en mitad de otro turno:\n\n"
                  f"{texto_usuario}\n\n"
                  "Contéstale AHORA, en primera persona y en pocas frases: qué has entendido, la respuesta a lo que pregunte "
                  "(con lo que ya sabes; puedes leer la pizarra) y qué vas a hacer. No hagas trabajo ni escribas a otros nodos: "
                  "tu turno principal recibirá este mensaje y actuará en cuanto termine. Escribe solo la respuesta para el usuario.")
        cmd = list(self.cfg["claude_cmd"]) + [
            "-p", "--output-format", "stream-json", "--verbose", "--model", self._modelo(fila),
            "--mcp-config", self._config_mcp(T.ORQUESTADOR), "--strict-mcp-config",
            "--tools", "Read,Glob,Grep",
            "--allowedTools", "mcp__colmena__leer_pizarra,mcp__colmena__mi_contexto,Read,Glob,Grep",
            "--permission-mode", "dontAsk", "--resume", fila["sesion"], "--fork-session",
        ]
        try:
            proc = await asyncio.create_subprocess_exec(
                *cmd, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
                cwd=self._cwd(fila), env=self._entorno(), limit=16 * 1024 * 1024)
            proc.stdin.write(prompt.encode())
            await proc.stdin.drain()
            proc.stdin.close()
            resultado = None
            async def leer():
                nonlocal resultado
                async for linea in proc.stdout:
                    try:
                        ev = json.loads(linea)
                    except json.JSONDecodeError:
                        continue
                    if ev.get("type") == "result":
                        resultado = ev
            await asyncio.wait_for(leer(), 240)
            await proc.wait()
        except (asyncio.TimeoutError, OSError):
            try:
                proc.kill()
            except Exception:
                pass
            return
        except asyncio.CancelledError:
            try:
                proc.kill()
            except Exception:
                pass
            raise
        texto = str((resultado or {}).get("result") or "").strip()
        if not resultado or resultado.get("is_error") or not texto:
            return
        with db.transaccion(con):
            # Puede que el turno principal ya haya contestado mientras tanto
            ya = con.execute(f"SELECT COUNT(*) c FROM mensajes WHERE id IN ({','.join('?' * len(ids))}) AND respondido=1", ids).fetchone()["c"]
            if ya == len(ids):
                return
            self.ids_rapidos.add(self._responder_usuario(con, texto[:6000], ids))
            coste = float(resultado.get("total_cost_usd") or 0)
            con.execute("UPDATE nodos SET coste=coste+? WHERE id=?", (coste, T.ORQUESTADOR))
            db.evento(con, "sistema", texto="El orquestador te ha contestado al momento; actuará sobre tu mensaje al terminar su turno actual.")

    async def _leer_stream(self, con, nodo, proc, log):
        resultado = None
        self.contexto[nodo] = 0
        async for linea in proc.stdout:
            log.write(linea.decode(errors="replace"))
            try:
                ev = json.loads(linea)
            except json.JSONDecodeError:
                continue
            if ev.get("type") == "assistant":
                uso = (ev.get("message") or {}).get("usage") or {}
                tam = sum(int(uso.get(k) or 0) for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"))
                if tam:
                    self.contexto[nodo] = tam
                for b in ev.get("message", {}).get("content", []):
                    if b.get("type") == "text" and b.get("text", "").strip():
                        with db.transaccion(con):
                            db.evento(con, "pensamiento", nodo=nodo, texto=b["text"][:3000])
                    elif b.get("type") == "tool_use":
                        nombre = b.get("name", "").replace("mcp__colmena__", "")
                        entrada = b.get("input") or {}
                        resumen = entrada.get("para") or entrada.get("seccion") or entrada.get("query") \
                            or entrada.get("file_path") or entrada.get("command") or entrada.get("url") or ""
                        with db.transaccion(con):
                            db.evento(con, "herramienta", nodo=nodo, nombre=nombre, resumen=str(resumen)[:160])
            elif ev.get("type") == "result":
                resultado = ev
        return resultado

    def _estado(self, con, nodo, estado):
        with db.transaccion(con):
            con.execute("UPDATE nodos SET estado=? WHERE id=?", (estado, nodo))
            db.evento(con, "nodo_estado", nodo=nodo, estado=estado)

    # ---------- bucle principal ----------

    def _pendientes(self):
        filas = self.con.execute("""
            SELECT m.para AS nodo, MIN(m.id) AS primero, MAX(m.ambito='grupo') AS intra
            FROM mensajes m JOIN nodos n ON n.id = m.para
            WHERE m.entregado=0 GROUP BY m.para""").fetchall()
        # Primero lo que se cuece dentro de los grupos (rápido), luego por antigüedad
        return [f["nodo"] for f in sorted(filas, key=lambda f: (-f["intra"], f["primero"]))]

    def detener(self):
        self.parar = True

    def finalizado(self):
        return bool(db.meta_get(self.con, "finalizado", False))

    def _escribir_resultado(self):
        resultado = db.meta_get(self.con, "resultado")
        if not resultado:
            return
        (self.dir / "RESULTADO.md").write_text(resultado, encoding="utf-8")
        if self.proyecto:
            (self.proyecto / "COLMENA.md").write_text(resultado, encoding="utf-8")

    def _descartar_pendientes(self):
        with db.transaccion(self.con):
            n = self.con.execute("UPDATE mensajes SET entregado=1 WHERE entregado=0 AND de<>? AND para<>?",
                                 (T.USUARIO, T.USUARIO)).rowcount
            if n:
                db.evento(self.con, "sistema", texto=f"Resultado entregado: se archivan {n} mensajes internos pendientes.")

    def _esperar(self, texto):
        if not self.esperando:
            self.esperando = True
            with db.transaccion(self.con):
                db.evento(self.con, "estado", fase="esperando", texto=texto)

    async def ejecutar(self):
        c = self.cfg
        motivo = None
        while True:
            for nodo, tarea in list(self.en_curso.items()):
                if tarea.done():
                    if tarea.exception():
                        with db.transaccion(self.con):
                            db.evento(self.con, "error", nodo=nodo, texto=repr(tarea.exception())[:600])
                    del self.en_curso[nodo]
            if self.fatal:
                motivo = f"error de Claude Code: {self.fatal}"
                break
            if self.parar:
                motivo = "parada a petición tuya"
                break
            if self.turnos_totales >= c["max_turnos"]:
                motivo = f"se alcanzó el máximo de {c['max_turnos']} turnos (súbelo con --max-turnos)"
                break
            if time.time() - self.inicio > c["tiempo_max"]:
                motivo = "se agotó el tiempo máximo"
                break

            for f in self.con.execute("SELECT * FROM permisos WHERE anunciado=0").fetchall():
                self.con.execute("UPDATE permisos SET anunciado=1 WHERE id=?", (f["id"],))
                print(f"\n🔐 Permiso #{f['id']}: {f['nodo']} quiere usar {f['herramienta']}: {f['resumen'][:160]}"
                      f"\n   Responde en la web (pestaña Chat) o con: python -m colmena --responder {self.dir} {f['id']} si|siempre|no")

            # ¿Instrucciones nuevas del usuario? Reabren el sistema
            ultimo = self._ultimo_usuario()
            if ultimo > self.ultimo_usuario:
                self.ultimo_usuario = ultimo
                self.avisos_inactividad = 0
                self.resultado_escrito = False
                self.esperando = False

            final = self.finalizado()
            if final and not self.resultado_escrito:
                self.resultado_escrito = True
                self._escribir_resultado()
                self._descartar_pendientes()
                if c.get("salir_al_terminar"):
                    motivo = "final"
                    break

            if final:
                # Tras entregar, lo que quede en vuelo se archiva: solo el usuario reactiva el sistema
                self._descartar_pendientes()
            pendientes = self._pendientes()
            urgentes = [f["id"] for f in self.con.execute(
                "SELECT id FROM mensajes WHERE para=? AND de=? AND entregado=0 AND respondido=0 ORDER BY id",
                (T.ORQUESTADOR, T.USUARIO))]
            if urgentes and T.ORQUESTADOR in pendientes:
                pendientes = [T.ORQUESTADOR] + [n for n in pendientes if n != T.ORQUESTADOR]
            # La sesión del orquestador existe en disco desde que arranca su turno; damos unos segundos de margen
            if (urgentes and c.get("respuesta_inmediata", True) and T.ORQUESTADOR in self.en_curso
                    and time.time() - self.inicio_turno.get(T.ORQUESTADOR, time.time()) > 4
                    and (self.rapida is None or self.rapida.done())):
                self.rapida = asyncio.create_task(self._respuesta_rapida(urgentes))
            if time.time() >= self.pausa_hasta:
                if self.pausa_hasta:
                    self.pausa_hasta = 0
                    with db.transaccion(self.con):
                        db.evento(self.con, "estado", fase="marcha", texto="Reanudado tras la pausa por límite.")
                for nodo in pendientes:
                    # Al usuario se le atiende siempre, aunque estén ocupadas todas las sesiones
                    if len(self.en_curso) >= c["max_paralelo"] and not (nodo == T.ORQUESTADOR and urgentes):
                        continue
                    if nodo not in self.en_curso and time.time() >= self.no_antes.get(nodo, 0):
                        if self.esperando:
                            self.esperando = False
                            with db.transaccion(self.con):
                                db.evento(self.con, "estado", fase="marcha", texto="En marcha.")
                        self.en_curso[nodo] = asyncio.create_task(self._turno(nodo))

            if not self.en_curso and not pendientes and time.time() >= self.pausa_hasta:
                if final:
                    self._esperar("Resultado entregado. Escribe al orquestador para darle nuevas metas.")
                elif not self.ultimo_usuario:
                    self._esperar("Escribe al orquestador para empezar.")
                elif self.avisos_inactividad >= 3:
                    self._esperar("El sistema está parado sin haber terminado. Escribe al orquestador para reconducirlo.")
                elif not self.esperando:
                    self.avisos_inactividad += 1
                    with db.transaccion(self.con):
                        self.con.execute("INSERT INTO mensajes (de, para, contenido, ambito, ts) VALUES (?,?,?,?,?)", (
                            "sistema", T.ORQUESTADOR,
                            "AVISO DEL SISTEMA: ningún nodo tiene trabajo pendiente y aún no has llamado a finalizar. "
                            "Revisa la pizarra: si el objetivo está cumplido, integra y llama a finalizar; si no, reactiva a quien corresponda.",
                            "sistema", time.time()))
                        db.evento(self.con, "sistema", texto="Sistema inactivo: se avisa al orquestador.")
            await asyncio.sleep(0.4)

        if self.en_curso:
            if self.parar:
                for t in self.en_curso.values():
                    t.cancel()
            await asyncio.wait(list(self.en_curso.values()), timeout=120)
        self._escribir_resultado()
        with db.transaccion(self.con):
            if motivo == "final":
                db.evento(self.con, "estado", fase="final", texto="Objetivo entregado.")
            else:
                db.evento(self.con, "estado", fase="detenido", texto=f"Detenido: {motivo}.")
        return motivo, db.meta_get(self.con, "resultado")
