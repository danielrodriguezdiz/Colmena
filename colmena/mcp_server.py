"""Servidor MCP (stdio) que Claude Code arranca para cada nodo.
La identidad del nodo llega por variable de entorno, así un nodo no puede hacerse pasar por otro."""

import json
import os
from typing import Literal, Optional

from mcp.server.fastmcp import FastMCP
from pydantic import BaseModel, Field

from . import db, herramientas as H, topologia as T

RUTA_DB = os.environ["COLMENA_DB"]
NODO = os.environ["COLMENA_NODO"]
MAX_NODOS = int(os.environ.get("COLMENA_MAX_NODOS", "12"))
ESPERA_PERMISO = int(os.environ.get("COLMENA_ESPERA_PERMISO", "600"))

mcp = FastMCP("colmena")


def _con():
    return db.conectar(RUTA_DB)


@mcp.tool()
def mi_contexto() -> str:
    """Quién eres, con quién puedes hablar y a qué secciones de la pizarra tienes acceso."""
    return H.contexto(_con(), NODO)


@mcp.tool()
def enviar_mensaje(para: str, contenido: str) -> str:
    """Envía un mensaje a un nodo con el que tengas canal directo.
    Usa para="@grupo" para escribir a todos los miembros de tu grupo a la vez.
    Mensajes breves: el material largo va a la pizarra y aquí solo el aviso."""
    return H.enviar_mensaje(_con(), NODO, para, contenido)


@mcp.tool()
def revisar_bandeja() -> str:
    """Recoge los mensajes que te han llegado mientras trabajabas en este turno."""
    return H.revisar_bandeja(_con(), NODO)


@mcp.tool()
def leer_pizarra(seccion: Optional[str] = None, ultimas: int = 20) -> str:
    """Lee una sección de la pizarra común (sin sección: lista las que puedes leer)."""
    return H.leer_pizarra(_con(), NODO, seccion, ultimas)


@mcp.tool()
def escribir_pizarra(seccion: str, contenido: str, reemplazar: bool = False) -> str:
    """Añade una entrada a una sección de la pizarra (reemplazar=True borra antes lo que hubiera)."""
    return H.escribir_pizarra(_con(), NODO, seccion, contenido, reemplazar)


@mcp.tool()
def pedir_permiso(tool_name: str, input: dict, tool_use_id: Optional[str] = None) -> str:
    """Uso interno de Claude Code: consulta al usuario cuando una acción necesita permiso. No la llames tú."""
    return json.dumps(H.pedir_permiso(_con(), NODO, tool_name, input, ESPERA_PERMISO), ensure_ascii=False)


if NODO == T.ORQUESTADOR:

    class Miembro(BaseModel):
        id: str = Field(description="Identificador corto en minúsculas, p. ej. 'inv_datos'")
        rol: str = Field(description="Rol en pocas palabras")
        mision: str = Field(description="Misión concreta y verificable de este nodo")
        modelo: Literal["sonnet", "opus", "haiku"] = "sonnet"
        herramientas: list[str] = Field(default_factory=list, description=(
            "Herramientas de Claude Code que tendrá, además de las de comunicación: Read, Write, Edit, Glob, Grep, Bash, "
            "WebSearch, WebFetch, NotebookEdit, TodoWrite, Agent... También reglas finas como 'Bash(npm test:*)' "
            "o 'default' para darle todas. Lo que no tenga preaprobado se le pedirá al usuario."))

    class Grupo(BaseModel):
        id: str
        nombre: str
        mision: str
        padre: Optional[str] = Field(None, description="Id del grupo padre; null si cuelga directamente del orquestador")
        representante: str = Field(description="Id del miembro que habla en nombre del grupo")
        miembros: list[Miembro]
        zonas: list[str] = Field(default_factory=list, description=(
            "Solo en modo proyecto: rutas relativas al proyecto donde este grupo puede escribir "
            "(p. ej. 'src/api', 'tests'). Vacío = todo el proyecto."))

    class MiembroNuevo(Miembro):
        grupo: str = Field(description="Id del grupo existente al que se añade")

    class Seccion(BaseModel):
        id: str
        descripcion: str
        lectura: list[str] = Field(description="'*', ids de nodo, 'grupo:<id>' o 'representantes'")
        escritura: list[str] = Field(description="Mismo formato que lectura")

    @mcp.tool()
    def definir_topologia(grupos: list[Grupo], secciones_pizarra: list[Seccion] = [],
                          enlaces_directos: list[list[str]] = []) -> str:
        """Crea el sistema: grupos de nodos con su representante, subgrupos opcionales, secciones
        extra de la pizarra y enlaces directos excepcionales entre nodos de grupos distintos.
        Se crean automáticamente las secciones 'global', 'resultado' y 'grupo-<id>' de cada grupo."""
        topo = {
            "grupos": [g.model_dump() for g in grupos],
            "secciones_pizarra": [s.model_dump() for s in secciones_pizarra],
            "enlaces_directos": enlaces_directos,
        }
        return H.definir_topologia(_con(), NODO, topo, MAX_NODOS)

    @mcp.tool()
    def ampliar_topologia(grupos: list[Grupo] = [], miembros: list[MiembroNuevo] = [],
                          zonas: dict[str, list[str]] = {}, enlaces_directos: list[list[str]] = [],
                          secciones_pizarra: list[Seccion] = []) -> str:
        """Amplía la topología existente sin parar el trabajo: grupos nuevos (pueden colgar de uno existente),
        miembros nuevos en grupos existentes, cambio de zonas de escritura de un grupo, enlaces directos y
        secciones de pizarra. Útil cuando el usuario da metas nuevas."""
        nuevos = {
            "grupos": [g.model_dump() for g in grupos],
            "miembros": [m.model_dump() for m in miembros],
            "zonas": zonas,
            "enlaces_directos": enlaces_directos,
            "secciones_pizarra": [s.model_dump() for s in secciones_pizarra],
        }
        return H.ampliar_topologia(_con(), NODO, nuevos, MAX_NODOS)

    @mcp.tool()
    def poner_titulo(titulo: str) -> str:
        """Pon (o cambia) el título de la colmena que ve el usuario en su lista: 2 a 6 palabras que nombren
        el trabajo, como el título de un proyecto. Sin verbos de encargo ni comillas. Ej.: 'Guía de masa madre'."""
        return H.poner_titulo(_con(), NODO, titulo)

    @mcp.tool()
    def otorgar_herramientas(nodo: str, herramientas: list[str], reemplazar: bool = False) -> str:
        """Da (o con reemplazar=True, redefine) las herramientas de Claude Code de un nodo. Se aplica desde su próximo turno.
        Acepta nombres ('Bash'), reglas ('Bash(npm test:*)', 'Edit(src/**)') o 'default' para todas."""
        return H.otorgar_herramientas(_con(), NODO, nodo, herramientas, reemplazar)

    @mcp.tool()
    def crear_seccion_pizarra(id: str, descripcion: str, lectura: list[str], escritura: list[str]) -> str:
        """Crea o redefine una sección de la pizarra y sus permisos."""
        return H.crear_seccion(_con(), NODO, id, descripcion, lectura, escritura)

    @mcp.tool()
    def finalizar(resultado: str) -> str:
        """Entrega el resultado al usuario (pestaña Resultado y RESULTADO.md). Úsalo cuando el objetivo esté cumplido;
        puedes volver a llamarlo con una versión nueva si el usuario te pide más cambios."""
        return H.finalizar(_con(), NODO, resultado)


if __name__ == "__main__":
    mcp.run()
