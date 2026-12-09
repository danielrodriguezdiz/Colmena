"""Validación e instalación de la topología que diseña el orquestador.

Modelo de comunicación ("círculos"):
  - Círculo raíz: orquestador + representantes de los grupos sin padre.
  - Círculo de un grupo G: miembros de G + representantes de los subgrupos de G.
  Dos nodos pueden hablar si comparten círculo o si el orquestador los unió con
  un enlace directo explícito. Así, entre grupos solo hablan los representantes.
"""

import json
import re
import uuid

from . import db

ORQUESTADOR = "orquestador"
USUARIO = "usuario"
RESERVADOS = {ORQUESTADOR, USUARIO}
ID_VALIDO = re.compile(r"^[a-z0-9][a-z0-9_\-]{0,39}$")

PALETA = ["#4cc9f0", "#f72585", "#7bf1a8", "#ffb703", "#b388ff", "#ff6b6b",
          "#2ec4b6", "#f4a261", "#90e0ef", "#e9ff70", "#ff99c8", "#a0c4ff"]

# Cualquier herramienta de Claude Code ("Bash"), una regla fina ("Bash(npm test:*)") o "default" (todas)
HERRAMIENTA_VALIDA = re.compile(r"^(default|[A-Za-z][A-Za-z0-9_]*(\(.+\))?)$")
# Lo que se preaprueba cuando un nodo tiene "default"
HERRAMIENTAS_COMPLETAS = ["Read", "Write", "Edit", "Glob", "Grep", "Bash", "PowerShell", "WebSearch", "WebFetch",
                          "NotebookEdit", "TodoWrite", "Agent", "Task", "Monitor"]


def nombre_base(h):
    return h.split("(", 1)[0]
MODELOS = {"sonnet", "opus", "haiku"}


class ErrorTopologia(ValueError):
    pass


def validar(topo, max_nodos):
    grupos = topo.get("grupos") or []
    if not grupos:
        raise ErrorTopologia("La topología necesita al menos un grupo.")
    ids_grupo, ids_nodo = set(), set()
    for g in grupos:
        gid = g.get("id", "")
        if not ID_VALIDO.match(gid) or gid in ids_grupo:
            raise ErrorTopologia(f"Id de grupo inválido o repetido: {gid!r} (usa minúsculas, números, _ o -).")
        ids_grupo.add(gid)
        miembros = g.get("miembros") or []
        if not miembros:
            raise ErrorTopologia(f"El grupo {gid} no tiene miembros.")
        for m in miembros:
            mid = m.get("id", "")
            if not ID_VALIDO.match(mid) or mid in ids_nodo or mid in RESERVADOS:
                raise ErrorTopologia(f"Id de nodo inválido, reservado o repetido: {mid!r}.")
            ids_nodo.add(mid)
            if not m.get("mision"):
                raise ErrorTopologia(f"El nodo {mid} necesita una misión.")
            if m.get("modelo", "sonnet") not in MODELOS:
                raise ErrorTopologia(f"Modelo no válido en {mid}: usa {sorted(MODELOS)}.")
            raras = [h for h in m.get("herramientas") or [] if not HERRAMIENTA_VALIDA.match(str(h))]
            if raras:
                raise ErrorTopologia(f"Herramientas mal escritas en {mid}: {raras}. Usa nombres de Claude Code "
                                     "(Read, Bash...), reglas como 'Bash(npm test:*)' o 'default' para todas.")
        for z in g.get("zonas") or []:
            z2 = str(z).replace("\\", "/")
            if not z2 or z2.startswith("/") or ":" in z2 or ".." in z2.split("/"):
                raise ErrorTopologia(f"Zona inválida en {gid}: {z!r}. Usa rutas relativas al proyecto, sin '..'.")
        if g.get("representante") not in {m["id"] for m in miembros}:
            raise ErrorTopologia(f"El representante de {gid} debe ser uno de sus miembros.")
    if len(ids_nodo) > max_nodos:
        raise ErrorTopologia(f"Demasiados nodos ({len(ids_nodo)}); el máximo configurado es {max_nodos}.")
    for g in grupos:
        padre = g.get("padre")
        if padre is not None and padre not in ids_grupo:
            raise ErrorTopologia(f"El grupo {g['id']} tiene un padre inexistente: {padre}.")
    padres = {g["id"]: g.get("padre") for g in grupos}
    for gid in padres:
        visto, actual = set(), gid
        while actual is not None:
            if actual in visto:
                raise ErrorTopologia(f"Hay un ciclo en la jerarquía de grupos que pasa por {gid}.")
            visto.add(actual)
            actual = padres[actual]
    todos = ids_nodo | RESERVADOS
    for par in topo.get("enlaces_directos") or []:
        if len(par) != 2 or par[0] not in todos or par[1] not in todos or par[0] == par[1]:
            raise ErrorTopologia(f"Enlace directo inválido: {par}.")
    for s in topo.get("secciones_pizarra") or []:
        if not ID_VALIDO.match(s.get("id", "")):
            raise ErrorTopologia(f"Id de sección de pizarra inválido: {s.get('id')!r}.")


def calcular_enlaces(topo):
    grupos = topo["grupos"]
    reps_hijos = {g["id"]: [] for g in grupos}
    circulos = [([ORQUESTADOR], [])]
    for g in grupos:
        if g.get("padre"):
            reps_hijos[g["padre"]].append(g["representante"])
        else:
            circulos[0][0].append(g["representante"])
    for g in grupos:
        circulos.append(([m["id"] for m in g["miembros"]], reps_hijos[g["id"]]))

    enlaces = {}

    def poner(a, b, tipo):
        clave = tuple(sorted((a, b)))
        # 'grupo' gana a 'consejo' si un par cae en los dos círculos
        if clave not in enlaces or tipo == "grupo":
            enlaces[clave] = tipo

    for i, (internos, externos) in enumerate(circulos):
        es_raiz = i == 0
        todos = internos + externos
        for x in range(len(todos)):
            for y in range(x + 1, len(todos)):
                a, b = todos[x], todos[y]
                interno = not es_raiz and a in internos and b in internos
                poner(a, b, "grupo" if interno else "consejo")
    for a, b in topo.get("enlaces_directos") or []:
        clave = tuple(sorted((a, b)))
        if clave not in enlaces:
            enlaces[clave] = "directo"
    return [(a, b, t) for (a, b), t in enlaces.items()]


def secciones_por_defecto(topo):
    secciones = [{
        "id": "global", "descripcion": "Plan, decisiones y acuerdos que afectan a todo el sistema.",
        "lectura": ["*"], "escritura": [ORQUESTADOR, "representantes"],
    }, {
        "id": "resultado", "descripcion": "Entregable final que se devuelve al usuario.",
        "lectura": ["*"], "escritura": [ORQUESTADOR],
    }]
    for g in topo["grupos"]:
        secciones.append({
            "id": f"grupo-{g['id']}", "descripcion": f"Espacio de trabajo privado del grupo {g.get('nombre', g['id'])}.",
            "lectura": [f"grupo:{g['id']}", ORQUESTADOR], "escritura": [f"grupo:{g['id']}"],
        })
    return secciones


def instalar(con, topo):
    """Guarda (o amplía) la topología en la base y emite el evento que la describe.
    Es idempotente: crea lo que falte y recalcula los canales."""
    with db.transaccion(con):
        existentes = {f["id"] for f in con.execute("SELECT id FROM grupos")}
        orden = len(existentes)
        for g in topo["grupos"]:
            zonas = json.dumps([str(z).replace("\\", "/").strip("/") for z in g.get("zonas") or []])
            if g["id"] in existentes:
                con.execute("UPDATE grupos SET zonas=? WHERE id=?", (zonas, g["id"]))
            else:
                con.execute(
                    "INSERT INTO grupos (id, nombre, mision, padre, representante, color, orden, zonas) VALUES (?,?,?,?,?,?,?,?)",
                    (g["id"], g.get("nombre") or g["id"], g.get("mision", ""), g.get("padre"),
                     g["representante"], PALETA[orden % len(PALETA)], orden, zonas),
                )
                orden += 1
            for m in g["miembros"]:
                con.execute(
                    "INSERT OR IGNORE INTO nodos (id, grupo, rol, mision, modelo, herramientas, es_rep, sesion) VALUES (?,?,?,?,?,?,?,?)",
                    (m["id"], g["id"], m.get("rol", ""), m["mision"], m.get("modelo", "sonnet"),
                     json.dumps(m.get("herramientas") or []), int(m["id"] == g["representante"]), str(uuid.uuid4())),
                )
        con.execute("DELETE FROM enlaces")
        for a, b, t in calcular_enlaces(topo):
            con.execute("INSERT INTO enlaces (a, b, tipo) VALUES (?,?,?)", (a, b, t))
        for s in secciones_por_defecto(topo):
            con.execute("INSERT OR IGNORE INTO secciones (id, descripcion, lectura, escritura) VALUES (?,?,?,?)",
                        (s["id"], s["descripcion"], json.dumps(s["lectura"]), json.dumps(s["escritura"])))
        for s in topo.get("secciones_pizarra") or []:
            con.execute(
                "INSERT OR REPLACE INTO secciones (id, descripcion, lectura, escritura) VALUES (?,?,?,?)",
                (s["id"], s.get("descripcion", ""), json.dumps(s.get("lectura") or ["*"]),
                 json.dumps(s.get("escritura") or [ORQUESTADOR])),
            )
        db.meta_set(con, "topologia", topo)
        db.evento(con, "topologia", **snapshot_topologia(con))


def zonas_de(con, nodo):
    fila = con.execute("SELECT g.zonas FROM nodos n JOIN grupos g ON g.id = n.grupo WHERE n.id=?", (nodo,)).fetchone()
    return json.loads(fila["zonas"] or "[]") if fila else []


def snapshot_topologia(con):
    if not con.execute("SELECT 1 FROM grupos LIMIT 1").fetchone():
        return {"grupos": [], "nodos": [], "enlaces": [], "secciones": []}
    grupos = [dict(f) for f in con.execute("SELECT * FROM grupos ORDER BY orden")]
    for g in grupos:
        g["zonas"] = json.loads(g.get("zonas") or "[]")
    nodos = [dict(f) for f in con.execute("SELECT id, grupo, rol, mision, modelo, herramientas, es_rep, estado, turnos, coste FROM nodos")]
    for n in nodos:
        n["herramientas"] = json.loads(n["herramientas"])
    enlaces = [[f["a"], f["b"], f["tipo"]] for f in con.execute("SELECT * FROM enlaces")]
    secciones = [{"id": f["id"], "descripcion": f["descripcion"], "lectura": json.loads(f["lectura"]),
                  "escritura": json.loads(f["escritura"])} for f in con.execute("SELECT * FROM secciones")]
    return {"grupos": grupos, "nodos": nodos, "enlaces": enlaces, "secciones": secciones}


# ---------- consultas de permisos ----------

def ambito_enlace(con, a, b):
    if USUARIO in (a, b):
        return "consejo" if ORQUESTADOR in (a, b) else None
    x, y = sorted((a, b))
    fila = con.execute("SELECT tipo FROM enlaces WHERE a=? AND b=?", (x, y)).fetchone()
    return fila["tipo"] if fila else None


def contactos(con, nodo):
    filas = con.execute("SELECT a, b, tipo FROM enlaces WHERE a=? OR b=?", (nodo, nodo)).fetchall()
    return [(f["b"] if f["a"] == nodo else f["a"], f["tipo"]) for f in filas]


def _encaja(con, nodo, principales):
    if "*" in principales or nodo in principales:
        return True
    fila = con.execute("SELECT grupo, es_rep FROM nodos WHERE id=?", (nodo,)).fetchone()
    if fila is None:
        return False
    if "representantes" in principales and fila["es_rep"]:
        return True
    return f"grupo:{fila['grupo']}" in principales


def puede(con, nodo, seccion, accion):
    fila = con.execute("SELECT lectura, escritura FROM secciones WHERE id=?", (seccion,)).fetchone()
    if fila is None:
        return None
    if accion == "leer" and nodo == ORQUESTADOR:
        return True  # el orquestador supervisa: lo lee todo
    lista = json.loads(fila["lectura"] if accion == "leer" else fila["escritura"])
    if accion == "leer" and _encaja(con, nodo, json.loads(fila["escritura"])):
        return True  # quien puede escribir, puede leer
    return _encaja(con, nodo, lista)
