# Guion de la demostración: Observatorio de calidad del aire

Este archivo es para ti, no para la colmena. Explica qué lanzar, qué mirar y qué decirle al orquestador en cada fase.

## 1. Lanzarlo

```powershell
# desde la carpeta de Colmena
mkdir ..\observatorio
cd ..\observatorio
git init
cd ..\colmena
.venv\Scripts\activate
python -m colmena --proyecto ..\observatorio --plan-file ejemplos\plan_observatorio.md --modelo-orquestador opus --max-nodos 8 --max-paralelo 2
```

`git init` es opcional, pero así Colmena trabaja en una rama propia y al final puedes revisar todos los cambios con `git diff`.

## 2. Qué deberías ver

| Momento | Qué observar | Qué demuestra |
|---|---|---|
| Primeros minutos | El orquestador crea 3–4 grupos (Datos, Backend, Frontend, quizá Integración/QA) con zonas como `datos/`, `api/`, `web/`, `tests/` | Diseño de topología y aislamiento por zonas |
| Pizarra «global» | El plan y, sobre todo, el **contrato de la API** antes de que el frontend empiece | Coordinación por pizarra común |
| Burbujas | Mucho tráfico verde (rápido) dentro de cada grupo y poco dorado entre representantes | Colaboración rápida en el grupo, comunicación entre grupos solo vía representantes |
| Datos → Backend | El representante de Datos pasa el esquema de la base al de Backend | Dependencias entre grupos |
| Chat | Solicitudes 🔐 como `pip install fastapi uvicorn pytest`, o `WebFetch` a la web de datos abiertos | Permisos que te pide el orquestador |
| Final | Alguien ejecuta `pytest` y arranca la app; si algo falla, el fallo vuelve al grupo responsable | Integración y bucle de corrección |
| Resultado | `COLMENA.md` en el proyecto con cómo arrancarlo | Entrega de un proyecto completo |

## 3. Metas nuevas por el chat (después de la primera entrega)

Envíalas de una en una y espera a cada entrega. Cada una pone a prueba algo distinto.

**a) Ampliación del producto.** Obliga a ampliar la topología o reasignar zonas:
> Añade un sistema de alertas: si alguna estación supera el umbral de NO2, que aparezca un aviso destacado en el dashboard y que la API tenga una ruta /alertas. Con sus tests.

**b) Cambio que cruza grupos.** Obliga a coordinar Datos, Backend y Frontend a la vez:
> Quiero comparar dos estaciones en el mismo gráfico. Añade lo necesario en datos, API y dashboard.

**c) Trabajo de otro tipo.** Obliga a crear un grupo nuevo de análisis y redacción:
> Con los datos que tenemos, escribe un informe breve para el ayuntamiento (informe.md): qué zonas están peor, en qué horas y qué recomendarías. Con gráficos generados en Python.

**d) Corrección a mitad de trabajo.** Mándalo mientras están con la (c):
> Cambio de planes: el informe que sea para vecinos, no para el ayuntamiento. Lenguaje sencillo.

## 4. Consejos con el plan Pro

- Es un proyecto exigente: puede tocar el límite de uso. Si pasa, la colmena se pausa y sigue sola; también puedes pararla y retomarla con `--continuar`.
- `--modelo-orquestador opus` mejora mucho el diseño de la organización. Los nodos usarán sobre todo sonnet.
- Si va justo de cuota, quita `opus` y baja a `--max-nodos 6`.
