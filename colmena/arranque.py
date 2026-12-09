"""Configuración por defecto y localización de Claude Code, compartidas por la CLI y la app web."""

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

POR_DEFECTO = {
    "max_nodos": 8, "max_paralelo": 2, "max_turnos": 120, "max_turnos_nodo": 25, "tiempo_max": 4 * 3600,
    "timeout_turno": 900, "espera_limite": 900, "modelo_orquestador": "sonnet", "permitir_api_key": False,
    "proyecto": None, "sin_rama": False, "salir_al_terminar": False, "permisos": "preguntar", "espera_permiso": 600,
    "simulado": False, "respuesta_inmediata": True,
    "skills": None,       # None = todas las de tu Claude Code; o una lista de nombres
    "plugin_dirs": [],
    # Ahorro de tokens: más lento, mucho más barato
    "ahorro": True,
    "opus_agentes": False,     # si es False, los agentes que pidan Opus trabajan en Sonnet (el orquestador no se ve afectado)
    "max_pasos": 40,           # pasos (llamadas al modelo) por turno antes de cortar y seguir en otro
    "relevo_tokens": 80000,    # contexto a partir del cual el nodo deja nota y sigue en una sesión limpia
}


def resolver_claude(nombre="claude"):
    """En Windows, npm instala `claude.cmd`, que Python no puede lanzar por su nombre y que
    además rompe los argumentos con saltos de línea. Buscamos el ejecutable real."""
    ruta = shutil.which(nombre)
    if not ruta:
        return None
    if os.name == "nt" and ruta.lower().endswith((".cmd", ".bat", ".ps1")):
        base = Path(ruta).parent
        candidato = base / "node_modules" / "@anthropic-ai" / "claude-code" / "bin" / "claude.exe"
        if candidato.exists():
            return [str(candidato)]
        texto = Path(ruta).read_text(encoding="utf-8", errors="ignore")
        m = re.search(r'%~?dp0%?\\?([^"\r\n]+?\.(exe|js|cjs))', texto)
        if m:
            destino = base / m.group(1)
            if destino.exists():
                return [str(destino)] if m.group(2) == "exe" else [shutil.which("node") or "node", str(destino)]
    return [ruta]


def version_claude(cmd):
    try:
        r = subprocess.run(cmd + ["--version"], capture_output=True, text=True, timeout=20)
        return r.stdout.strip().split(" ")[0] or None
    except Exception:
        return None


def comando_claude(simulado, nombre="claude"):
    if simulado:
        return [sys.executable, "-m", "colmena.simulador"]
    return resolver_claude(nombre)


def configuracion(**cambios):
    cfg = dict(POR_DEFECTO)
    cfg.update({k: v for k, v in cambios.items() if v is not None})
    cfg["plan"] = (cfg.get("plan") or "").strip()
    return cfg
