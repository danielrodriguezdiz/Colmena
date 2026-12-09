"""Colmena: sistema multiagente de sesiones de Claude Code organizado en grupos con representantes.

Lo normal es abrir la app y hacerlo todo desde el navegador:
    python -m colmena                  (o doble clic en Colmena.bat / el acceso directo)

También desde la terminal:
    python -m colmena "Tu plan..." [--proyecto CARPETA] [--simulado]
    python -m colmena --continuar ejecuciones/2026-11-23_170000
    python -m colmena --decir ejecuciones/2026-11-23_170000 "Añade autenticación"
    python -m colmena --responder ejecuciones/2026-11-23_170000 3 si
"""

import argparse
import asyncio
import os
import socket
import sys
import webbrowser
from pathlib import Path

import uvicorn

from . import arranque


def argumentos():
    d = arranque.POR_DEFECTO
    p = argparse.ArgumentParser(prog="colmena", description="Colmena de sesiones de Claude Code")
    p.add_argument("plan", nargs="?", help="Plan u objetivo. Sin él, se abre la página de inicio.")
    p.add_argument("--plan-file", help="Archivo con el plan")
    p.add_argument("--proyecto", metavar="DIR", help="Trabajar sobre esta carpeta (nueva o existente)")
    p.add_argument("--max-nodos", type=int, default=d["max_nodos"])
    p.add_argument("--max-paralelo", type=int, default=d["max_paralelo"])
    p.add_argument("--max-turnos", type=int, default=d["max_turnos"])
    p.add_argument("--max-turnos-nodo", type=int, default=d["max_turnos_nodo"])
    p.add_argument("--tiempo-max", type=int, default=d["tiempo_max"])
    p.add_argument("--timeout-turno", type=int, default=d["timeout_turno"])
    p.add_argument("--espera-limite", type=int, default=d["espera_limite"])
    p.add_argument("--modelo-orquestador", default=d["modelo_orquestador"], choices=["sonnet", "opus", "haiku"])
    p.add_argument("--permisos", choices=["preguntar", "denegar"], default=d["permisos"])
    p.add_argument("--espera-permiso", type=int, default=d["espera_permiso"])
    p.add_argument("--permitir-api-key", action="store_true")
    p.add_argument("--sin-rama", action="store_true")
    p.add_argument("--salir-al-terminar", action="store_true")
    p.add_argument("--simulado", action="store_true", help="Ensayo con un Claude simulado (no gasta cuota)")
    p.add_argument("--sin-respuesta-inmediata", action="store_true",
                   help="No contestar al momento con una copia del orquestador cuando está ocupado")
    p.add_argument("--skills", help="Skills disponibles, separadas por comas (por defecto, todas las de tu Claude Code)")
    p.add_argument("--dir", default=None, help="Carpeta donde se guardan las colmenas (por defecto, ejecuciones/ junto a Colmena)")
    p.add_argument("--continuar", metavar="DIR", help="Retoma una colmena")
    p.add_argument("--ver", metavar="DIR", help="Abre una colmena en el navegador sin retomarla")
    p.add_argument("--decir", metavar="DIR", help='Envía un mensaje al orquestador: --decir DIR "texto"')
    p.add_argument("--responder", nargs=3, metavar=("DIR", "ID", "DECISION"), help="Responde a un permiso: si, siempre o no")
    p.add_argument("--puerto", type=int, default=8765)
    p.add_argument("--sin-navegador", action="store_true")
    return p.parse_args()


def puerto_ocupado(puerto):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.3)
        return s.connect_ex(("127.0.0.1", puerto)) == 0


async def principal(a):
    from . import db, herramientas as H
    from .servidor import Gestor, crear_app

    if a.responder:
        d, pid, decision = a.responder
        con = db.inicializar(str(Path(d).resolve() / "colmena.db"))
        print("· Respuesta registrada." if H.resolver_permiso(con, int(pid), decision.lower())
              else "· No hay ninguna solicitud pendiente con ese número.")
        return
    if a.decir:
        if not a.plan:
            sys.exit('Falta el mensaje: python -m colmena --decir DIR "texto"')
        H.mensaje_usuario(db.inicializar(str(Path(a.decir).resolve() / "colmena.db")), a.plan)
        print("· Mensaje enviado al orquestador.")
        return

    junto = Path(__file__).resolve().parent.parent / "ejecuciones"
    if "site-packages" in str(junto):  # instalado sin -e: no guardamos nada dentro de Python
        junto = Path.home() / "Colmena" / "ejecuciones"
    base = Path(a.dir or os.environ.get("COLMENA_DIR") or junto)
    destino = None
    for opcion in (a.continuar, a.ver):
        if opcion:
            d = Path(opcion).resolve()
            base, destino = d.parent, d.name
    url = f"http://127.0.0.1:{a.puerto}/"

    plan = Path(a.plan_file).read_text(encoding="utf-8") if a.plan_file else a.plan
    if puerto_ocupado(a.puerto):
        if plan or a.continuar:
            sys.exit(f"Colmena ya está abierta en {url}. Lanza o retoma la colmena desde ahí, o usa --puerto.")
        print(f"· Colmena ya está abierta: {url}")
        webbrowser.open(url + (f"e/{destino}/" if destino else ""))
        return

    gestor = Gestor(base)
    servidor = uvicorn.Server(uvicorn.Config(crear_app(gestor), host="127.0.0.1", port=a.puerto, log_level="warning"))
    tarea_web = asyncio.create_task(servidor.serve())

    if plan:
        try:
            destino = gestor.lanzar({
                "plan": plan, "proyecto": a.proyecto, "max_nodos": a.max_nodos, "max_paralelo": a.max_paralelo,
                "max_turnos": a.max_turnos, "max_turnos_nodo": a.max_turnos_nodo, "tiempo_max": a.tiempo_max,
                "timeout_turno": a.timeout_turno, "espera_limite": a.espera_limite,
                "modelo_orquestador": a.modelo_orquestador, "permisos": a.permisos, "espera_permiso": a.espera_permiso,
                "permitir_api_key": a.permitir_api_key, "sin_rama": a.sin_rama,
                "salir_al_terminar": a.salir_al_terminar, "simulado": a.simulado,
                "respuesta_inmediata": not a.sin_respuesta_inmediata,
                "skills": [x.strip() for x in a.skills.split(",") if x.strip()] if a.skills else None,
            })
        except RuntimeError as e:
            sys.exit(str(e))
    elif a.continuar:
        gestor.retomar(destino)

    destino_url = url + (f"e/{destino}/" if destino else "")
    print(f"· Colmena abierta en {destino_url}")
    print(f"· Las colmenas se guardan en {gestor.base}")
    print("· Deja esta ventana abierta mientras trabajes. Ctrl+C para cerrar.")
    if not a.sin_navegador:
        webbrowser.open(destino_url)
    await tarea_web


def main():
    try:
        asyncio.run(principal(argumentos()))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
