"""Broker compartido: una base SQLite que leen y escriben el motor, los servidores MCP
de cada nodo (procesos distintos) y el servidor web."""

import json
import sqlite3
import time
from contextlib import contextmanager

ESQUEMA = """
CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT);
CREATE TABLE IF NOT EXISTS grupos (
    id TEXT PRIMARY KEY, nombre TEXT, mision TEXT, padre TEXT,
    representante TEXT, color TEXT, orden INTEGER, zonas TEXT DEFAULT '[]'
);
CREATE TABLE IF NOT EXISTS nodos (
    id TEXT PRIMARY KEY, grupo TEXT, rol TEXT, mision TEXT, modelo TEXT,
    herramientas TEXT, es_rep INTEGER DEFAULT 0, sesion TEXT,
    iniciado INTEGER DEFAULT 0, estado TEXT DEFAULT 'inactivo',
    turnos INTEGER DEFAULT 0, coste REAL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS enlaces (a TEXT, b TEXT, tipo TEXT, PRIMARY KEY (a, b));
CREATE TABLE IF NOT EXISTS mensajes (
    id INTEGER PRIMARY KEY AUTOINCREMENT, de TEXT, para TEXT, contenido TEXT,
    ambito TEXT, ts REAL, entregado INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS secciones (
    id TEXT PRIMARY KEY, descripcion TEXT, lectura TEXT, escritura TEXT
);
CREATE TABLE IF NOT EXISTS entradas (
    id INTEGER PRIMARY KEY AUTOINCREMENT, seccion TEXT, autor TEXT,
    contenido TEXT, ts REAL
);
CREATE TABLE IF NOT EXISTS eventos (
    id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, tipo TEXT, datos TEXT
);
CREATE INDEX IF NOT EXISTS idx_msg_pend ON mensajes (para, entregado);
CREATE TABLE IF NOT EXISTS permisos (
    id INTEGER PRIMARY KEY AUTOINCREMENT, nodo TEXT, herramienta TEXT, resumen TEXT,
    entrada TEXT, estado TEXT DEFAULT 'pendiente', ts REAL, anunciado INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS permisos_siempre (nodo TEXT, herramienta TEXT, PRIMARY KEY (nodo, herramienta));
"""


def conectar(ruta):
    con = sqlite3.connect(ruta, timeout=30, isolation_level=None)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("PRAGMA busy_timeout=30000")
    return con


@contextmanager
def transaccion(con):
    # BEGIN IMMEDIATE evita que dos procesos lean-y-escriban a la vez el mismo estado
    con.execute("BEGIN IMMEDIATE")
    try:
        yield con
        con.execute("COMMIT")
    except BaseException:
        con.execute("ROLLBACK")
        raise


def inicializar(ruta):
    con = conectar(ruta)
    con.executescript(ESQUEMA)
    for alter in ("ALTER TABLE grupos ADD COLUMN zonas TEXT DEFAULT '[]'",
                  "ALTER TABLE mensajes ADD COLUMN respondido INTEGER DEFAULT 0"):
        try:  # bases creadas con versiones anteriores
            con.execute(alter)
        except sqlite3.OperationalError:
            pass
    return con


def meta_get(con, k, defecto=None):
    fila = con.execute("SELECT v FROM meta WHERE k=?", (k,)).fetchone()
    return json.loads(fila["v"]) if fila else defecto


def meta_set(con, k, v):
    con.execute("INSERT OR REPLACE INTO meta (k, v) VALUES (?, ?)", (k, json.dumps(v, ensure_ascii=False)))


def evento(con, tipo, **datos):
    con.execute(
        "INSERT INTO eventos (ts, tipo, datos) VALUES (?, ?, ?)",
        (time.time(), tipo, json.dumps(datos, ensure_ascii=False)),
    )


def eventos_desde(con, desde, limite=500):
    filas = con.execute(
        "SELECT id, ts, tipo, datos FROM eventos WHERE id > ? ORDER BY id LIMIT ?", (desde, limite)
    ).fetchall()
    return [{"id": f["id"], "ts": f["ts"], "tipo": f["tipo"], "datos": json.loads(f["datos"])} for f in filas]
