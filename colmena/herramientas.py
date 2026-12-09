"""Lógica de las herramientas que ve cada nodo. El servidor MCP solo las envuelve;
el simulador las llama directamente."""

import json
import os
import time

from . import db, topologia as T

MAX_MENSAJE = 6000
MAX_ENTRADA = 20000


def _nodo_existe(con, nid):
    return nid in T.RESERVADOS or con.execute("SELECT 1 FROM nodos WHERE id=?", (nid,)).fetchone() is not None


def _mi_grupo(con, nodo):
    fila = con.execute("SELECT grupo FROM nodos WHERE id=?", (nodo,)).fetchone()
    return fila["grupo"] if fila else None


def contexto(con, nodo):
    """Texto con la identidad del nodo, sus contactos y su acceso a la pizarra."""
    objetivo = db.meta_get(con, "objetivo", "")
    proyecto = (db.meta_get(con, "config", {}) or {}).get("proyecto")
    lineas = [f"Objetivo global: {objetivo}"]
    if proyecto:
        lineas.append(f"MODO PROYECTO: todos trabajáis sobre la carpeta {proyecto} (es tu directorio de trabajo).")
    if nodo == T.ORQUESTADOR:
        lineas.append("Eres el ORQUESTADOR (raíz del árbol).")
    else:
        n = con.execute("SELECT * FROM nodos WHERE id=?", (nodo,)).fetchone()
        g = con.execute("SELECT * FROM grupos WHERE id=?", (n["grupo"],)).fetchone()
        lineas += [
            f"Tu id: {nodo} · rol: {n['rol']}",
            f"Tu misión: {n['mision']}",
            f"Tu grupo: {g['nombre']} ({g['id']}) — misión del grupo: {g['mision']}",
            f"Representante del grupo: {g['representante']}" + (" (TÚ)" if n["es_rep"] else ""),
        ]
        if proyecto:
            zonas = T.zonas_de(con, nodo)
            herr = set(json.loads(n["herramientas"] or "[]"))
            if not herr & {"Write", "Edit"}:
                lineas.append("Puedes leer todo el proyecto, pero no tienes herramientas para escribir archivos.")
            elif zonas:
                lineas.append("Puedes leer todo el proyecto y escribir SOLO dentro de: " + ", ".join(zonas)
                              + ". Fuera de ahí tus escrituras se deniegan; si hace falta cambiar algo fuera, pídelo.")
            else:
                lineas.append("Puedes leer y escribir en todo el proyecto. Coordínate para no pisar el trabajo de otros.")
        asignadas = [h[6:-1] for h in json.loads(n["herramientas"] or "[]") if h.startswith("Skill(") and h.endswith(")")]
        if asignadas:
            info = {sk["nombre"]: sk.get("descripcion", "") for sk in db.meta_get(con, "skills", []) or []}
            lineas.append("\nTienes estas skills (úsalas con la herramienta Skill cuando tu trabajo encaje con ellas):")
            for nombre_sk in asignadas:
                d = " ".join((info.get(nombre_sk) or "").split())
                lineas.append(f"  - {nombre_sk}" + (f": {d[:200]}" if d else ""))
        if os.name == "nt" and "Bash" in json.loads(n["herramientas"] or "[]"):
            lineas.append("Estás en Windows: tu terminal puede llamarse PowerShell en vez de Bash. Usa la que tengas disponible.")
        if n["es_rep"]:
            arriba = g["padre"] and con.execute("SELECT representante FROM grupos WHERE id=?", (g["padre"],)).fetchone()
            lineas.append("Rindes cuentas a: " + (f"el grupo {g['padre']} (su representante es {arriba['representante']})" if arriba else "el orquestador"))
    lineas.append("\nPuedes hablar directamente con:")
    for otro, tipo in sorted(contactos_con_info(con, nodo)):
        lineas.append(f"  - {otro} [{tipo}]")
    lineas.append("\nPizarra común (secciones a las que tienes acceso):")
    for s in con.execute("SELECT id, descripcion FROM secciones ORDER BY id"):
        lee = T.puede(con, nodo, s["id"], "leer")
        escribe = T.puede(con, nodo, s["id"], "escribir")
        if lee or escribe:
            permisos = "lectura y escritura" if escribe else "solo lectura"
            lineas.append(f"  - {s['id']} ({permisos}): {s['descripcion']}")
    return "\n".join(lineas)


def contactos_con_info(con, nodo):
    salida = []
    for otro, tipo in T.contactos(con, nodo):
        if otro == T.ORQUESTADOR:
            salida.append((otro, f"{tipo} · orquestador"))
            continue
        fila = con.execute("SELECT rol, grupo, es_rep FROM nodos WHERE id=?", (otro,)).fetchone()
        extra = f"{fila['rol']}, grupo {fila['grupo']}" + (", representante" if fila["es_rep"] else "")
        salida.append((otro, f"{tipo} · {extra}"))
    return salida


def enviar_mensaje(con, nodo, para, contenido):
    contenido = (contenido or "").strip()
    if not contenido:
        return "Error: el mensaje está vacío."
    if len(contenido) > MAX_MENSAJE:
        return f"Error: mensaje demasiado largo ({len(contenido)} caracteres). Pon el detalle en la pizarra y envía un resumen."
    if para == "@grupo":
        grupo = _mi_grupo(con, nodo)
        if not grupo:
            return "Error: no perteneces a ningún grupo."
        destinos = [f["id"] for f in con.execute("SELECT id FROM nodos WHERE grupo=? AND id<>?", (grupo, nodo))]
    else:
        destinos = [para]
    enviados = []
    with db.transaccion(con):
        for d in destinos:
            if not _nodo_existe(con, d):
                return f"Error: el nodo {d!r} no existe."
            ambito = T.ambito_enlace(con, nodo, d)
            if ambito is None:
                return (f"Error: no tienes canal directo con {d!r}. Tus contactos son: "
                        + ", ".join(o for o, _ in T.contactos(con, nodo))
                        + ". Si necesitas algo de otro grupo, pídeselo a tu representante.")
            cur = con.execute(
                "INSERT INTO mensajes (de, para, contenido, ambito, ts) VALUES (?,?,?,?,?)",
                (nodo, d, contenido, ambito, time.time()),
            )
            db.evento(con, "mensaje", id=cur.lastrowid, de=nodo, para=d, ambito=ambito, contenido=contenido[:8000])
            enviados.append(d)
    return f"Mensaje entregado a: {', '.join(enviados)}."


def revisar_bandeja(con, nodo):
    with db.transaccion(con):
        filas = con.execute(
            "SELECT id, de, contenido, ambito FROM mensajes WHERE para=? AND entregado=0 ORDER BY id", (nodo,)
        ).fetchall()
        con.execute("UPDATE mensajes SET entregado=1 WHERE para=? AND entregado=0", (nodo,))
    if not filas:
        return "No hay mensajes nuevos."
    return formatear_mensajes(filas)


def formatear_mensajes(filas):
    return "\n\n".join(f"── de {f['de']} [{f['ambito']}] ──\n{f['contenido']}" for f in filas)


def leer_pizarra(con, nodo, seccion=None, ultimas=20):
    if not seccion:
        partes = []
        for s in con.execute("SELECT id, descripcion FROM secciones ORDER BY id"):
            if T.puede(con, nodo, s["id"], "leer"):
                n = con.execute("SELECT COUNT(*) c FROM entradas WHERE seccion=?", (s["id"],)).fetchone()["c"]
                partes.append(f"- {s['id']} ({n} entradas): {s['descripcion']}")
        return "Secciones legibles:\n" + "\n".join(partes) if partes else "No tienes acceso a ninguna sección."
    permiso = T.puede(con, nodo, seccion, "leer")
    if permiso is None:
        return f"Error: la sección {seccion!r} no existe."
    if not permiso:
        return f"Error: no tienes permiso de lectura en {seccion!r}."
    filas = con.execute(
        "SELECT autor, contenido, ts FROM entradas WHERE seccion=? ORDER BY id DESC LIMIT ?", (seccion, ultimas)
    ).fetchall()
    if not filas:
        return f"La sección {seccion} está vacía."
    return "\n\n".join(
        f"── {f['autor']} · {time.strftime('%H:%M:%S', time.localtime(f['ts']))} ──\n{f['contenido']}"
        for f in reversed(filas)
    )


def escribir_pizarra(con, nodo, seccion, contenido, reemplazar=False):
    contenido = (contenido or "").strip()
    if not contenido:
        return "Error: contenido vacío."
    if len(contenido) > MAX_ENTRADA:
        return f"Error: entrada demasiado larga ({len(contenido)} caracteres, máximo {MAX_ENTRADA}). Divídela."
    permiso = T.puede(con, nodo, seccion, "escribir")
    if permiso is None:
        return f"Error: la sección {seccion!r} no existe."
    if not permiso:
        return f"Error: no tienes permiso de escritura en {seccion!r}."
    with db.transaccion(con):
        if reemplazar:
            con.execute("DELETE FROM entradas WHERE seccion=?", (seccion,))
        con.execute("INSERT INTO entradas (seccion, autor, contenido, ts) VALUES (?,?,?,?)",
                    (seccion, nodo, contenido, time.time()))
        db.evento(con, "pizarra", seccion=seccion, autor=nodo, contenido=contenido[:20000], reemplazar=bool(reemplazar))
    return f"Escrito en {seccion}."


# ---------- solo orquestador ----------

def definir_topologia(con, nodo, topo, max_nodos):
    if nodo != T.ORQUESTADOR:
        return "Error: solo el orquestador puede definir la topología."
    if db.meta_get(con, "topologia"):
        return "Error: la topología ya está definida. Para añadir grupos, miembros o zonas usa ampliar_topologia."
    try:
        T.validar(topo, max_nodos)
    except T.ErrorTopologia as e:
        return f"Topología rechazada: {e} Corrígela y vuelve a llamar."
    T.instalar(con, topo)
    with db.transaccion(con):
        db.evento(con, "estado", fase="marcha", texto="Topología creada. El orquestador reparte el trabajo.")
    reps = [g["representante"] for g in topo["grupos"] if not g.get("padre")]
    return ("Topología instalada. Ahora envía a cada representante de primer nivel su encargo "
            f"({', '.join(reps)}) con enviar_mensaje y escribe el plan en la sección 'global'.")


def ampliar_topologia(con, nodo, nuevos, max_nodos):
    if nodo != T.ORQUESTADOR:
        return "Error: solo el orquestador puede ampliar la topología."
    actual = db.meta_get(con, "topologia")
    if not actual:
        return "Error: aún no hay topología; usa definir_topologia."
    import copy
    unida = copy.deepcopy(actual)
    por_id = {g["id"]: g for g in unida["grupos"]}
    for g in nuevos.get("grupos") or []:
        unida["grupos"].append(g)
        por_id[g["id"]] = g
    for m in nuevos.get("miembros") or []:
        m = dict(m)
        gid = m.pop("grupo", None)
        if gid not in por_id:
            return f"Error: el grupo {gid!r} no existe."
        por_id[gid]["miembros"].append(m)
    for gid, zonas in (nuevos.get("zonas") or {}).items():
        if gid not in por_id:
            return f"Error: el grupo {gid!r} no existe."
        por_id[gid]["zonas"] = zonas
    unida["enlaces_directos"] = (unida.get("enlaces_directos") or []) + (nuevos.get("enlaces_directos") or [])
    unida["secciones_pizarra"] = (unida.get("secciones_pizarra") or []) + (nuevos.get("secciones_pizarra") or [])
    try:
        T.validar(unida, max_nodos)
    except T.ErrorTopologia as e:
        return f"Ampliación rechazada: {e}"
    T.instalar(con, unida)
    total = con.execute("SELECT COUNT(*) c FROM nodos WHERE grupo IS NOT NULL").fetchone()["c"]
    return f"Topología ampliada ({total} nodos). Avisa a los nuevos nodos o a sus representantes de su encargo."


def otorgar_herramientas(con, nodo, destino, herramientas, reemplazar=False):
    if nodo != T.ORQUESTADOR:
        return "Error: solo el orquestador puede otorgar herramientas."
    fila = con.execute("SELECT herramientas FROM nodos WHERE id=?", (destino,)).fetchone()
    if fila is None or destino == T.ORQUESTADOR:
        return f"Error: el nodo {destino!r} no existe."
    malas = [h for h in herramientas if not T.HERRAMIENTA_VALIDA.match(str(h))]
    if malas:
        return f"Error: herramientas mal escritas: {malas}."
    actuales = [] if reemplazar else json.loads(fila["herramientas"] or "[]")
    nuevas = actuales + [h for h in herramientas if h not in actuales]
    with db.transaccion(con):
        con.execute("UPDATE nodos SET herramientas=? WHERE id=?", (json.dumps(nuevas), destino))
        db.evento(con, "herramientas", nodo=destino, herramientas=nuevas)
    return f"{destino} tendrá desde su próximo turno: {', '.join(nuevas) or 'solo comunicación'}."


def _resumen_permiso(herramienta, entrada):
    e = entrada or {}
    for k in ("command", "file_path", "notebook_path", "url", "query", "pattern", "path", "description"):
        if e.get(k):
            return str(e[k])[:400]
    return json.dumps(e, ensure_ascii=False)[:400]


def pedir_permiso(con, nodo, herramienta, entrada, timeout):
    """Lo llama Claude Code (--permission-prompt-tool) cuando una acción necesita permiso.
    Deja la solicitud para el usuario y espera su respuesta."""
    base = T.nombre_base(herramienta)
    if con.execute("SELECT 1 FROM permisos_siempre WHERE nodo IN (?, '*') AND herramienta IN (?, ?)",
                   (nodo, herramienta, base)).fetchone():
        return {"behavior": "allow", "updatedInput": entrada}
    resumen = _resumen_permiso(herramienta, entrada)
    with db.transaccion(con):
        cur = con.execute("INSERT INTO permisos (nodo, herramienta, resumen, entrada, ts) VALUES (?,?,?,?,?)",
                          (nodo, herramienta, resumen, json.dumps(entrada, ensure_ascii=False)[:4000], time.time()))
        pid = cur.lastrowid
        db.evento(con, "permiso", id=pid, nodo=nodo, herramienta=herramienta, resumen=resumen)
        db.evento(con, "nodo_estado", nodo=nodo, estado="esperando_permiso")
    limite = time.time() + timeout
    estado = "pendiente"
    while time.time() < limite:
        estado = con.execute("SELECT estado FROM permisos WHERE id=?", (pid,)).fetchone()["estado"]
        if estado != "pendiente":
            break
        time.sleep(1)
    with db.transaccion(con):
        if estado == "pendiente":
            estado = "caducado"
            con.execute("UPDATE permisos SET estado='caducado' WHERE id=?", (pid,))
            db.evento(con, "permiso_resuelto", id=pid, decision="caducado")
        db.evento(con, "nodo_estado", nodo=nodo, estado="pensando")
    if estado in ("si", "siempre"):
        return {"behavior": "allow", "updatedInput": entrada}
    motivo = ("El usuario no respondió a tiempo" if estado == "caducado" else "El usuario ha denegado el permiso")
    return {"behavior": "deny",
            "message": f"{motivo} para {herramienta} ({resumen[:120]}). Busca otra vía o pide ayuda a tu representante."}


def resolver_permiso(con, pid, decision):
    if decision not in ("si", "siempre", "no"):
        return False
    with db.transaccion(con):
        fila = con.execute("SELECT nodo, herramienta, estado FROM permisos WHERE id=?", (pid,)).fetchone()
        if fila is None or fila["estado"] != "pendiente":
            return False
        con.execute("UPDATE permisos SET estado=? WHERE id=?", (decision, pid))
        if decision == "siempre":
            con.execute("INSERT OR IGNORE INTO permisos_siempre (nodo, herramienta) VALUES (?, ?)",
                        (fila["nodo"], T.nombre_base(fila["herramienta"])))
        db.evento(con, "permiso_resuelto", id=pid, decision=decision)
    return True


def crear_seccion(con, nodo, id, descripcion, lectura, escritura):
    if nodo != T.ORQUESTADOR:
        return "Error: solo el orquestador puede crear secciones."
    if not T.ID_VALIDO.match(id or ""):
        return "Error: id de sección inválido."
    with db.transaccion(con):
        con.execute("INSERT OR REPLACE INTO secciones (id, descripcion, lectura, escritura) VALUES (?,?,?,?)",
                    (id, descripcion, json.dumps(lectura or ["*"]), json.dumps(escritura or [T.ORQUESTADOR])))
        db.evento(con, "seccion", id=id, descripcion=descripcion, lectura=lectura, escritura=escritura)
    return f"Sección {id} creada."


def finalizar(con, nodo, resultado):
    if nodo != T.ORQUESTADOR:
        return "Error: solo el orquestador puede finalizar."
    with db.transaccion(con):
        db.meta_set(con, "resultado", resultado)
        db.meta_set(con, "finalizado", True)
        con.execute("INSERT INTO entradas (seccion, autor, contenido, ts) VALUES ('resultado', ?, ?, ?)",
                    (nodo, resultado, time.time()))
        db.evento(con, "final", resultado=resultado[:20000])
        db.evento(con, "estado", fase="final", texto="Resultado entregado. Puedes darle nuevas instrucciones al orquestador.")
    return ("Resultado entregado al usuario. El sistema queda a la espera: si el usuario te da nuevas instrucciones, "
            "te llegarán como mensajes y podrás volver a llamar a finalizar con la nueva versión.")


def titulo_provisional(texto):
    """Mientras el orquestador no pone nombre: la primera frase del plan, recortada con criterio."""
    import re
    t = re.sub(r"^\s*PLAN DEL USUARIO:\s*", "", texto or "").strip()
    t = re.sub(r"^[#>*_\-\s]+", "", t).replace("**", "")
    # «Prepara una guía de…» → «Guía de…»: un título nombra el trabajo, no el encargo
    t = re.sub(r"^(?:por favor,?\s+)?(?:quiero que\s+)?(?:prepara|preparar|crea|crear|haz|hacer|escribe|escribir|construye|construir|"
               r"diseña|diseñar|desarrolla|desarrollar|genera|generar|redacta|redactar|elabora|elaborar|monta|montar|"
               r"programa|programar|implementa|implementar|investiga|analiza|organiza|planifica|escr[ií]be|"
               r"prepares|crees|hagas|escribas|diseñes|desarrolles|redactes|elabores|investigues|analices|organices|planifiques)(?:me|nos)?\s+"
               r"(?:(?:un|una|unos|unas|el|la|los|las|mi|un pequeño|una pequeña)\s+)?", "", t, flags=re.I)
    t = re.split(r"(?<=[.!?:])\s|\n", t, maxsplit=1)[0].strip().rstrip(".:")
    if len(t) > 60:
        t = t[:60].rsplit(" ", 1)[0].rstrip(",;") + "…"
    return t[:1].upper() + t[1:] if t else "Colmena sin título"


def titulo(con):
    return db.meta_get(con, "titulo") or titulo_provisional(db.meta_get(con, "plan", "") or db.meta_get(con, "objetivo", ""))


def poner_titulo(con, nodo, texto, autor=None):
    if nodo != T.ORQUESTADOR and autor != T.USUARIO:
        return "Error: solo el orquestador puede poner el título."
    texto = " ".join((texto or "").split())[:70].strip(" .")
    if not texto:
        return "Error: título vacío."
    with db.transaccion(con):
        db.meta_set(con, "titulo", texto)
        db.evento(con, "titulo", titulo=texto)
    return f"Título: {texto}"


def mensaje_usuario(con, texto):
    """Instrucciones del usuario al orquestador. Reabre el sistema si estaba finalizado."""
    texto = (texto or "").strip()
    if not texto:
        return False
    with db.transaccion(con):
        if not db.meta_get(con, "objetivo"):
            db.meta_set(con, "objetivo", texto[:400])
            db.meta_set(con, "plan", texto)
        cur = con.execute("INSERT INTO mensajes (de, para, contenido, ambito, ts) VALUES (?,?,?,?,?)",
                          (T.USUARIO, T.ORQUESTADOR, texto, "consejo", time.time()))
        db.evento(con, "mensaje", id=cur.lastrowid, de=T.USUARIO, para=T.ORQUESTADOR, ambito="consejo", contenido=texto[:1200])
        if db.meta_get(con, "finalizado", False):
            db.meta_set(con, "finalizado", False)
            db.evento(con, "estado", fase="marcha", texto="Nuevas instrucciones del usuario.")
    return True
