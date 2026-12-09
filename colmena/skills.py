"""Skills: las mismas que tiene tu Claude Code (tuyas, de plugins y sincronizadas desde claude.ai)
más una biblioteca propia de Colmena que se carga como plugin con --plugin-dir."""

import io
import json
import os
import re
import shutil
import subprocess
import zipfile
from pathlib import Path

PREFIJO = "colmena"  # las skills de la biblioteca se llaman colmena:<nombre>
ID_SKILL = re.compile(r"^[a-z0-9][a-z0-9_\-]{0,63}$")


def biblioteca():
    raiz = Path(__file__).resolve().parent.parent
    if "site-packages" in str(raiz):
        raiz = Path.home() / "Colmena"
    d = raiz / "biblioteca"
    (d / "skills").mkdir(parents=True, exist_ok=True)
    manifiesto = d / ".claude-plugin" / "plugin.json"
    if not manifiesto.exists():
        manifiesto.parent.mkdir(parents=True, exist_ok=True)
        manifiesto.write_text(json.dumps({"name": PREFIJO, "version": "1.0.0",
                                          "description": "Skills añadidas desde Colmena"}, indent=2), encoding="utf-8")
    return d


def plugin_dirs():
    d = biblioteca()
    return [str(d)] if any((d / "skills").glob("*/SKILL.md")) else []


def _frontmatter(texto):
    m = re.match(r"^﻿?---\s*\n(.*?)\n---", texto, re.S)
    datos = {}
    if m:
        for linea in m.group(1).splitlines():
            k, _, v = linea.partition(":")
            if v and k.strip() in ("name", "description"):
                datos[k.strip()] = v.strip().strip('"').strip("'").replace('\\"', '"')
    return datos


def _descripciones():
    """nombre corto -> descripción, leyendo los SKILL.md que hay en disco."""
    salida = {}
    raices = [Path.home() / ".claude" / "skills", Path.home() / ".claude" / "plugins", biblioteca() / "skills"]
    for raiz in raices:
        if not raiz.exists():
            continue
        for f in raiz.rglob("SKILL.md"):
            try:
                fm = _frontmatter(f.read_text(encoding="utf-8", errors="ignore")[:6000])
            except OSError:
                continue
            nombre = fm.get("name") or f.parent.name
            if fm.get("description"):
                salida.setdefault(nombre, fm["description"])
                salida.setdefault(f.parent.name, fm["description"])
    return salida


def _origen(nombre):
    if ":" not in nombre:
        return "Claude Code"
    prefijo = nombre.split(":", 1)[0]
    if prefijo == PREFIJO:
        return "Biblioteca de Colmena"
    if prefijo == "anthropic-skills":
        return "claude.ai"
    return f"Plugin {prefijo}"


def descubrir(claude_cmd, cwd=None, espera=40):
    """Pregunta a Claude Code qué skills tiene: lanza una sesión, lee el evento de inicio
    (se emite antes de llamar al modelo) y la corta. No consume cuota."""
    nombres = []
    if claude_cmd:
        cmd = list(claude_cmd) + ["-p", "--output-format", "stream-json", "--verbose", "--tools", "Read",
                                  "--permission-mode", "dontAsk", "--no-session-persistence"]
        for d in plugin_dirs():
            cmd += ["--plugin-dir", d]
        env = dict(os.environ)
        env.pop("ANTHROPIC_API_KEY", None)
        try:
            proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                    cwd=cwd or str(Path.home()), env=env, text=True, encoding="utf-8", errors="replace")
            proc.stdin.write("hola")
            proc.stdin.close()
            import threading
            temporizador = threading.Timer(espera, proc.kill)
            temporizador.start()
            for linea in proc.stdout:
                try:
                    ev = json.loads(linea)
                except json.JSONDecodeError:
                    continue
                if ev.get("type") == "system" and ev.get("subtype") == "init":
                    nombres = list(ev.get("skills") or [])
                    break
            proc.kill()
            temporizador.cancel()
        except (OSError, ValueError):
            nombres = []
    descr = _descripciones()
    if not nombres:  # sin Claude Code (p. ej. en ensayo): lo que haya en disco
        nombres = sorted(descr.keys())
    salida = []
    for n in dict.fromkeys(nombres):
        corto = n.split(":", 1)[-1]
        salida.append({"nombre": n, "descripcion": descr.get(corto) or descr.get(n) or "", "origen": _origen(n)})
    return salida


def importar(nombre_archivo, datos):
    """Añade una skill a la biblioteca desde un .zip/.skill (carpeta con SKILL.md) o un SKILL.md suelto."""
    destino_base = biblioteca() / "skills"
    if nombre_archivo.lower().endswith(".md"):
        texto = datos.decode("utf-8", errors="replace")
        nombre = _frontmatter(texto).get("name") or Path(nombre_archivo).stem
        archivos = {"SKILL.md": datos}
    else:
        try:
            z = zipfile.ZipFile(io.BytesIO(datos))
        except zipfile.BadZipFile:
            raise ValueError("El archivo no es un .zip ni un SKILL.md.")
        skill_md = [n for n in z.namelist() if n.endswith("SKILL.md") and "__MACOSX" not in n]
        if not skill_md:
            raise ValueError("No encuentro ningún SKILL.md dentro del archivo.")
        principal = min(skill_md, key=lambda n: n.count("/"))
        prefijo = principal[: -len("SKILL.md")]
        nombre = _frontmatter(z.read(principal).decode("utf-8", errors="replace")).get("name") \
            or Path(prefijo.rstrip("/")).name or Path(nombre_archivo).stem
        archivos = {}
        for n in z.namelist():
            if n.startswith(prefijo) and not n.endswith("/") and "__MACOSX" not in n:
                relativo = n[len(prefijo):]
                if ".." in Path(relativo).parts or Path(relativo).is_absolute():
                    continue
                archivos[relativo] = z.read(n)
    nombre = re.sub(r"[^a-z0-9_\-]", "-", nombre.lower()).strip("-")[:64]
    if not ID_SKILL.match(nombre or ""):
        raise ValueError("No puedo deducir un nombre válido para la skill.")
    destino = destino_base / nombre
    if destino.exists():
        shutil.rmtree(destino)
    for rel, contenido in archivos.items():
        ruta = destino / rel
        ruta.parent.mkdir(parents=True, exist_ok=True)
        ruta.write_bytes(contenido)
    return f"{PREFIJO}:{nombre}"


def quitar(nombre):
    corto = nombre.split(":", 1)[-1]
    if not nombre.startswith(PREFIJO + ":") or not ID_SKILL.match(corto):
        return False
    d = biblioteca() / "skills" / corto
    if d.is_dir():
        shutil.rmtree(d)
        return True
    return False
