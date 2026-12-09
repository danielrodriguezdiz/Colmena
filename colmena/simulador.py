"""Sustituto de `claude -p` para ensayar la colmena sin gastar cuota.
Imita la salida stream-json y actúa con un guion sencillo usando las mismas herramientas."""

import json
import random
import sys
import time
from pathlib import Path

from . import db, herramientas as H, topologia as T


def emitir(obj):
    print(json.dumps(obj, ensure_ascii=False), flush=True)


def pensar(texto):
    emitir({"type": "assistant", "message": {"content": [{"type": "text", "text": texto}]}})
    time.sleep(random.uniform(0.4, 1.2))


def usar(nombre, **entrada):
    emitir({"type": "assistant", "message": {"content": [
        {"type": "tool_use", "id": f"t{random.randint(0, 10**9)}", "name": f"mcp__colmena__{nombre}", "input": entrada}]}})
    time.sleep(random.uniform(0.2, 0.6))


TOPO = {
    "grupos": [
        {"id": "investigacion", "nombre": "Investigación", "mision": "Reunir y contrastar información", "padre": None, "zonas": ["docs/investigacion"],
         "representante": "inv_lider", "miembros": [
             {"id": "inv_lider", "rol": "Coordinadora de investigación", "mision": "Repartir y consolidar la investigación"},
             {"id": "inv_web", "rol": "Buscador", "mision": "Buscar fuentes en la web", "herramientas": ["WebSearch"]},
             {"id": "inv_analisis", "rol": "Analista", "mision": "Contrastar y resumir fuentes"}]},
        {"id": "datos", "nombre": "Datos", "mision": "Cifras y gráficos", "padre": "investigacion", "zonas": ["datos"],
         "representante": "dat_lider", "miembros": [
             {"id": "dat_lider", "rol": "Jefe de datos", "mision": "Coordinar el análisis cuantitativo"},
             {"id": "dat_calc", "rol": "Calculista", "mision": "Calcular indicadores", "modelo": "haiku"}]},
        {"id": "redaccion", "nombre": "Redacción", "mision": "Escribir el entregable", "padre": None, "zonas": ["docs"],
         "representante": "red_editora", "miembros": [
             {"id": "red_editora", "rol": "Editora", "mision": "Coordinar la redacción y unificar estilo"},
             {"id": "red_autor", "rol": "Autor", "mision": "Escribir el borrador", "herramientas": ["Write", "Skill(anthropic-skills:docx)"]},
             {"id": "red_revisor", "rol": "Revisor", "mision": "Revisar el borrador", "modelo": "opus"}]},
    ],
    "secciones_pizarra": [{"id": "fuentes", "descripcion": "Fuentes verificadas", "lectura": ["*"],
                           "escritura": ["grupo:investigacion"]}],
    "enlaces_directos": [["inv_analisis", "red_autor"]],
}


def esperados(con, rep):
    g = con.execute("SELECT * FROM grupos WHERE representante=?", (rep,)).fetchone()
    miembros = con.execute("SELECT COUNT(*) c FROM nodos WHERE grupo=?", (g["id"],)).fetchone()["c"] - 1
    hijos = con.execute("SELECT COUNT(*) c FROM grupos WHERE padre=?", (g["id"],)).fetchone()["c"]
    return g, miembros + hijos


def main():
    # El motor lee y escribe UTF-8; en Windows la consola usa cp1252 y rompe los acentos.
    sys.stdin.reconfigure(encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8")
    args = sys.argv[1:]
    cfg = json.load(open(args[args.index("--mcp-config") + 1]))
    env = cfg["mcpServers"]["colmena"]["env"]
    nodo, con = env["COLMENA_NODO"], db.conectar(env["COLMENA_DB"])
    prompt = sys.stdin.read()
    respuesta = "ok"
    if "NOTA DE RELEVO" in prompt:
        emitir({"type": "system", "subtype": "init", "session_id": "relevo"})
        time.sleep(1)
        emitir({"type": "result", "subtype": "success", "is_error": False, "num_turns": 1, "total_cost_usd": 0.01,
                "result": f"## Relevo de sesión\n\n- **Hecho:** búsqueda de fuentes y primer resumen.\n- **Pendiente:** confirmar cifras con el representante.\n- **Clave:** sección grupo de la pizarra."})
        return
    if "--fork-session" in args:
        # Copia del orquestador que contesta al momento
        emitir({"type": "system", "subtype": "init", "session_id": "bifurcada"})
        time.sleep(1.5)
        emitir({"type": "result", "subtype": "success", "is_error": False, "num_turns": 1, "total_cost_usd": 0.004,
                "result": "Recibido. Estoy terminando de repartir el trabajo; en cuanto acabe incorporo lo que me pides."})
        return
    emitir({"type": "system", "subtype": "init", "session_id": "simulada"})

    if nodo == T.ORQUESTADOR:
        if not db.meta_get(con, "topologia"):
            time.sleep(6)  # turno largo: da tiempo a probar la respuesta inmediata
            pensar("Analizo el plan: hace falta investigar, cuantificar y redactar. Tres bloques con un subgrupo de datos.")
            usar("poner_titulo", titulo="Guía de masa madre")
            H.poner_titulo(con, nodo, "Guía de masa madre")
            usar("definir_topologia")
            H.definir_topologia(con, nodo, TOPO, 20)
            usar("escribir_pizarra", seccion="global")
            H.escribir_pizarra(con, nodo, "global", "Plan: 1) investigar 2) cuantificar 3) redactar y revisar.")
            respuesta = "He organizado la colmena en tres grupos y les he repartido el trabajo. Te aviso al terminar."
            for rep in ("inv_lider", "red_editora"):
                usar("enviar_mensaje", para=rep)
                H.enviar_mensaje(con, nodo, rep, f"ENCARGO para {rep}: ocupaos de vuestra parte y avisad con TERMINADO.")
        elif "── de usuario" in prompt:
            n = con.execute("SELECT COUNT(*) c FROM mensajes WHERE de='usuario'").fetchone()["c"]
            pensar("El usuario me da nuevas instrucciones; las incorporo.")
            # No usa enviar_mensaje: Colmena debe convertir su texto final en la respuesta
            respuesta = "Hecho: he incorporado tus instrucciones en una versión nueva del resultado."
            usar("finalizar")
            H.finalizar(con, nodo, f"# Resultado (simulado) · versión {n}\n\nIncluye tus últimas instrucciones.")
        else:
            hechos = con.execute("SELECT COUNT(DISTINCT de) c FROM mensajes WHERE para=? AND contenido LIKE 'TERMINADO%'",
                                 (nodo,)).fetchone()["c"]
            if hechos >= 2:
                pensar("Todos los grupos han terminado. Integro y entrego.")
                usar("finalizar")
                H.finalizar(con, nodo, "# Resultado (simulado)\n\nInvestigación, datos y texto integrados.")
            else:
                pensar(f"Recibido. Faltan {2 - hechos} grupos por terminar.")
    else:
        fila = con.execute("SELECT * FROM nodos WHERE id=?", (nodo,)).fetchone()
        if fila["es_rep"]:
            g, total = esperados(con, nodo)
            if "ENCARGO" in prompt:
                pensar("Reparto el encargo en mi grupo.")
                usar("enviar_mensaje", para="@grupo")
                H.enviar_mensaje(con, nodo, "@grupo", "ENCARGO: haced vuestra parte y avisadme con HECHO.")
                for hijo in con.execute("SELECT representante FROM grupos WHERE padre=?", (g["id"],)).fetchall():
                    usar("enviar_mensaje", para=hijo["representante"])
                    H.enviar_mensaje(con, nodo, hijo["representante"], "ENCARGO para el subgrupo.")
            n = con.execute("SELECT COUNT(DISTINCT de) c FROM mensajes WHERE para=? AND contenido LIKE 'HECHO%'",
                            (nodo,)).fetchone()["c"]
            ya = con.execute("SELECT 1 FROM mensajes WHERE de=? AND (contenido LIKE 'TERMINADO%' OR contenido LIKE 'HECHO%')",
                             (nodo,)).fetchone()
            if n >= total and not ya:
                pensar("Mi grupo ha terminado; consolido y aviso hacia arriba.")
                usar("escribir_pizarra", seccion=f"grupo-{g['id']}")
                H.escribir_pizarra(con, nodo, f"grupo-{g['id']}", f"Consolidado del grupo {g['nombre']}.")
                if g["padre"]:
                    arriba = con.execute("SELECT representante FROM grupos WHERE id=?", (g["padre"],)).fetchone()[0]
                    H.enviar_mensaje(con, nodo, arriba, "HECHO: subgrupo terminado.")
                else:
                    H.enviar_mensaje(con, nodo, T.ORQUESTADOR, f"TERMINADO: el grupo {g['nombre']} ha completado su encargo.")
            elif "ENCARGO" not in prompt:
                pensar(f"Llevo {n}/{total} confirmaciones.")
        else:
            if "ENCARGO" in prompt and nodo == "inv_web":
                # Simula un contexto grande para ensayar el relevo de sesión
                emitir({"type": "assistant", "message": {"usage": {"input_tokens": 12, "cache_read_input_tokens": 91000,
                        "cache_creation_input_tokens": 4000}, "content": [{"type": "text", "text": "He leído un documento largo."}]}})
            if "ENCARGO" in prompt and nodo == "inv_web" and (db.meta_get(con, "config", {}) or {}).get("permisos") == "preguntar":
                pensar("Necesito instalar una dependencia; pido permiso.")
                usar("Bash", command="npm install")
                r = H.pedir_permiso(con, nodo, "Bash", {"command": "npm install"}, 120)
                pensar("Permiso concedido, sigo." if r["behavior"] == "allow" else "Me lo han denegado; busco otra vía.")
            if "ENCARGO" in prompt:
                pensar("Trabajo en mi parte y lo comento con un compañero.")
                companeros = [f["id"] for f in con.execute("SELECT id FROM nodos WHERE grupo=? AND id<>? AND es_rep=0",
                                                           (fila["grupo"], nodo))]
                if companeros:
                    otro = random.choice(companeros)
                    usar("enviar_mensaje", para=otro)
                    H.enviar_mensaje(con, nodo, otro, "IDEA: ¿cuadra esto con lo tuyo?")
                if nodo == "inv_analisis":
                    H.enviar_mensaje(con, nodo, "red_autor", "IDEA: te adelanto los hallazgos clave por el enlace directo.")
                time.sleep(random.uniform(1, 3))
                proyecto = (db.meta_get(con, "config", {}) or {}).get("proyecto")
                zonas = T.zonas_de(con, nodo)
                if proyecto and zonas:
                    destino = Path(proyecto) / zonas[0] / f"{nodo}.md"
                    destino.parent.mkdir(parents=True, exist_ok=True)
                    destino.write_text(f"# Aportación de {nodo}\n", encoding="utf-8")
                    usar("Write", file_path=str(destino))
                usar("escribir_pizarra", seccion=f"grupo-{fila['grupo']}")
                H.escribir_pizarra(con, nodo, f"grupo-{fila['grupo']}", (
                    f"## Aportación de {nodo}\n\nResumen de lo que he hecho en esta parte:\n\n"
                    "- Revisadas **3 fuentes** principales y descartada una por estar desactualizada.\n"
                    "- Los datos coinciden salvo en el coste de instalación.\n\n"
                    "| Concepto | Valor | Fuente |\n|---|---|---|\n| Inversión | 180–240 k€ | IDAE |\n| Retorno | 9–12 años | cálculo propio |\n\n"
                    "Pendiente:\n\n- [x] Contrastar cifras\n- [ ] Confirmar con el representante\n\n"
                    "```bash\npython calcular.py --escenario base\n```"))
                rep = con.execute("SELECT representante FROM grupos WHERE id=?", (fila["grupo"],)).fetchone()[0]
                usar("enviar_mensaje", para=rep)
                H.enviar_mensaje(con, nodo, rep, f"HECHO: {nodo} ha terminado.")
            else:
                pensar("Tomo nota del comentario.")

    emitir({"type": "result", "subtype": "success", "is_error": False, "result": respuesta,
            "total_cost_usd": round(random.uniform(0.01, 0.05), 4), "num_turns": 3,
            "usage": {"input_tokens": random.randint(20, 200), "output_tokens": random.randint(300, 2500),
                      "cache_creation_input_tokens": random.randint(2000, 9000),
                      "cache_read_input_tokens": random.randint(20000, 90000)}})


if __name__ == "__main__":
    main()
