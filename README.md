# Colmena

Sistema multiagente de **sesiones reales de Claude Code**. Funciona con tu suscripción Pro/Max, sin clave de API.

![Una colmena trabajando: el orquestador reparte el encargo, los grupos hablan entre sí, se aprueba un permiso y llega el resultado](docs/img/colmena-en-vivo.gif)

<sub>Vista en vivo de una colmena de 11 agentes que prepara un informe de viabilidad (es la demostración que trae la propia web, `index.html?demo`; el vídeo va a doble velocidad).</sub>

## Misión

Colmena sirve para coordinar grupos de agentes de IA a partir de un orquestador. Tú describes lo que quieres conseguir y el orquestador decide cómo organizar el trabajo: qué grupos hacen falta, quién representa a cada uno, cuántos agentes tiene cada grupo y con qué recursos trabaja cada agente (modelo, skills, herramientas y carpetas donde puede escribir).

El objetivo es poder abordar proyectos grandes, de esos que no caben en una sola conversación con un agente: una aplicación con backend, frontend, datos y tests, un informe que exige investigar varios frentes a la vez, o una ampliación sobre un repositorio que ya existe.

## Cómo lo consigue

Un solo agente se atasca en proyectos grandes por dos motivos. Su contexto se llena y empieza a olvidar o a gastar cada vez más releyendo, y todo lo hace en serie. Colmena reparte el trabajo como lo haría un equipo humano:

1. **Diseño de la organización.** El orquestador lee el plan y crea una topología con la herramienta `definir_topologia`: grupos y subgrupos con un objetivo común, un representante por grupo y una misión concreta para cada miembro. Elige el tamaño de cada grupo dentro del límite que fijes y asigna a cada agente su modelo (Haiku para lo mecánico, Sonnet para lo habitual), las skills que necesita y las herramientas que puede usar. Si el trabajo cambia, amplía la organización o da permisos nuevos sobre la marcha (`ampliar_topologia`, `otorgar_herramientas`).
2. **Contexto acotado.** Cada agente es una sesión independiente de Claude Code que solo carga lo suyo: su misión, su carpeta y los mensajes de su grupo. Nadie tiene que tener el proyecto entero en la cabeza.
3. **Comunicación jerárquica.** Dentro de un grupo se habla libremente; entre grupos solo hablan los representantes, que resumen y filtran. Así no hay ruido de todos con todos y las decisiones suben y bajan por canales claros. Cuando dos agentes de grupos distintos necesitan hablar directamente, el orquestador puede crear un enlace entre ellos.
4. **Memoria compartida.** Una pizarra común, dividida en secciones con permisos de lectura y escritura, guarda el plan, los contratos entre partes (por ejemplo, el formato de una API) y las decisiones. Los agentes la consultan en vez de preguntarse lo mismo una y otra vez.
5. **Trabajo en paralelo sin pisarse.** Varios agentes trabajan a la vez y cada grupo tiene sus zonas de escritura (`src/api`, `tests`…). Si alguien intenta salirse de la suya, Colmena te pide permiso.
6. **Integración y entrega.** El orquestador junta las piezas, las prueba y, si algo falla, lo devuelve al grupo responsable. Al terminar deja un resumen con lo hecho, cómo ejecutarlo y lo que queda pendiente.
7. **Sesiones largas sin perder el hilo.** Cuando el contexto de un agente crece demasiado, deja una nota de relevo y sigue en una sesión limpia. Todo queda guardado, así que una colmena se puede parar y retomar días después, y puedes darle nuevas metas por el chat.

Tú sigues al mando: hablas con el orquestador en cualquier momento, apruebas o deniegas lo que se sale de lo previsto y lo ves todo en directo.

## Qué hace

Le das un plan a un **orquestador** y él diseña la organización:

- **grupos** de nodos con un objetivo común, y opcionalmente **subgrupos**;
- un **representante** por grupo, que es la única voz del grupo hacia el resto del árbol;
- **enlaces directos** excepcionales entre nodos concretos de grupos distintos;
- una **pizarra común** dividida en secciones con permisos de lectura y escritura.

Todo se ve en directo en una visualización web: burbujas por grupo, mensajes viajando por los canales, nodos que laten mientras piensan y una pizarra que se va llenando.

<img src="docs/img/vista-en-vivo.png" alt="Vista en vivo: cuatro grupos en hexágonos alrededor del orquestador, con el chat a la derecha" width="720">

```
                         Usuario
                            │ plan
                      ┌─────▼──────┐
          ┌───────────┤ORQUESTADOR ├────────────┐      ← círculo raíz (consejo)
          │           └─────┬──────┘            │
   ┌──────▼──────┐   ┌──────▼──────┐     ┌──────▼──────┐
   │ ★rep  A     │   │ ★rep  B     │     │ ★rep  C     │
   │  a1 ─ a2    │   │  b1 ─ b2    │     │  c1         │  ← dentro del grupo: todos con todos
   └──────┬──────┘   └─────────────┘     └─────────────┘
   ┌──────▼──────┐
   │ ★rep  A.1   │  ← subgrupo: su representante habla con el grupo A
   │  x1 ─ x2    │
   └─────────────┘
                Pizarra común (secciones con permisos)
```

## Instalación (una vez)

1. **Python 3.10+** (en Windows, marca «Add python.exe to PATH» al instalarlo).
2. **Claude Code** con tu cuenta iniciada:
   ```bash
   npm install -g @anthropic-ai/claude-code
   claude            # la primera vez, inicia sesión con tu cuenta de Claude (Pro/Max)
   ```
3. **Acceso directo** (Windows): clic derecho en `crear_acceso_directo.ps1` → «Ejecutar con PowerShell». Aparece **Colmena** en el escritorio y en el menú Inicio. La primera vez que lo abras preparará el entorno solo.

   En macOS/Linux, o si prefieres un comando: `pip install -e .` dentro de esta carpeta y luego `colmena`.

## Uso

Abre **Colmena** (doble clic en el acceso directo o en `Colmena.bat`). Se abre el navegador con la página de inicio:

- Escribe qué quieres que haga la colmena.
- Opcional: elige la **carpeta del proyecto** si quieres que cree o modifique archivos.
- En **Ajustes**: tamaño máximo, sesiones a la vez, modelo del orquestador, qué hacer con los permisos y el modo **Ensayo** (Claude simulado, sin gastar cuota).
- **Lanzar colmena** (o Ctrl + Enter) te lleva a la vista en vivo.

<img src="docs/img/inicio.png" alt="Página de inicio con el objetivo escrito y los ajustes desplegados" width="720">

Así queda una ejecución completa en modo Ensayo, desde que se escribe el objetivo hasta que el orquestador entrega:

![Escribir el objetivo, activar Ensayo, lanzar la colmena y aprobar un permiso](docs/img/lanzar-colmena.gif)

En la vista en vivo:

- **Chat**: hablas con el orquestador y respondes a las solicitudes de permiso.
- **Actividad**, **Pizarra**, **Nodo** y **Resultado**: qué pasa, qué se ha escrito, el detalle de cada nodo y el entregable.
- Cada colmena tiene un **título** breve que pone el orquestador al empezar; haz doble clic sobre él para cambiarlo.
- **Detener / Retomar** arriba a la derecha. Si escribes a una colmena parada, se retoma sola para atenderte.
- El logotipo te devuelve al inicio, donde están **tus colmenas** anteriores para abrirlas o retomarlas.

| Pizarra | Nodo |
|---|---|
| ![Pestaña Pizarra con las secciones Global y Datos y sus permisos](docs/img/pizarra.png) | ![Ficha del nodo inv_tecnico: misión, modelo, herramientas y con quién puede hablar](docs/img/nodo.png) |
| **Actividad** | **Consumo** |
| ![Pestaña Actividad con mensajes entre grupos, enlaces directos y escrituras en la pizarra](docs/img/actividad.png) | ![Pestaña Consumo con tokens por agente y por equipo y el porcentaje de relecturas](docs/img/consumo.png) |

Cuando el orquestador termina, el entregable aparece en **Resultado**:

<img src="docs/img/resultado.png" alt="Pestaña Resultado con el informe final" width="720">

Deja abierta la ventanita de Colmena (se abre minimizada) mientras trabajes; si vuelves a hacer doble clic con Colmena ya abierta, solo se abre el navegador. Las colmenas se guardan en `ejecuciones/` junto a Colmena.

### Desde la terminal (opcional)

```bash
python -m colmena "Tu plan..." --proyecto C:\ruta\proyecto     # lanza y abre la vista
python -m colmena --continuar ejecuciones\<fecha>               # retoma
python -m colmena --decir ejecuciones\<fecha> "Añade tests"     # habla con el orquestador
python -m colmena --responder ejecuciones\<fecha> 3 si          # responde a un permiso
```

## Más detalles

### Ahorro de tokens (activado por defecto)

Casi todo el gasto de una colmena son **relecturas**: en cada paso, Claude vuelve a leer todo el contexto acumulado del nodo. El modo ahorro ataca eso, a cambio de ir más lento:

- **Tope de pasos por turno** (40): un nodo no puede encadenar cientos de pasos seguidos; al llegar al tope, sigue en otro turno.
- **Relevo de sesión**: cuando el contexto de un nodo supera unos 80.000 tokens, deja una **nota de relevo** en la pizarra (hecho, pendiente, decisiones, archivos clave) y continúa en una sesión limpia que arranca con esa nota.
- **Nodos ligeros**: los nodos sin skills asignadas arrancan sin tus plugins, sus hooks ni la lista de skills.
- **Lectura por fragmentos**: se pide a los agentes que localicen con Grep y lean por partes, y que se apoyen en la pizarra en vez de releer.

**Modelos:** el orquestador elige el modelo de cada agente (Haiku para lo mecánico, Sonnet para lo normal). Opus en los agentes está desactivado por defecto: si el orquestador lo pide, ese agente trabaja en Sonnet. Puedes permitirlo en Ajustes.

La pestaña **Consumo** muestra en tiempo real qué agentes y equipos gastan más, el ritmo por minuto, qué parte son relecturas y los turnos más caros con su última acción. En la cabecera ves los **tokens** totales y, en la pestaña Nodo, los de cada nodo, sus pasos y el tamaño de su contexto. Si en un trabajo prefieres que los agentes tengan vía libre, desactívalo en Ajustes. Para gastar aún menos: orquestador en Sonnet y pocos nodos.

### Respuesta inmediata

Cuando escribes al orquestador, tu mensaje pasa delante de todo, aunque estén ocupadas todas las sesiones. Si el orquestador está a mitad de un turno, una copia de su sesión (con todo su contexto) te contesta al momento, y él actúa sobre tu mensaje en cuanto termina. Si alguna vez acaba un turno sin escribirte, su texto final te llega como respuesta: ningún mensaje se queda sin contestar. Se puede desactivar en Ajustes (o con `--sin-respuesta-inmediata`).

### Skills

La colmena usa **las mismas skills que tu Claude Code**: las tuyas (`~/.claude/skills`), las de tus plugins y las sincronizadas desde claude.ai. Colmena lee la lista real al arrancar Claude Code, sin gastar cuota.

- En la página de inicio, sección **Skills**: «Todas» (por defecto) o «Elegir» para limitar cuáles puede usar la colmena.
- **Añadir skill…** acepta una carpeta comprimida (`.zip` o `.skill`, como las que descargas de claude.ai) o un `SKILL.md` suelto. Se guardan en `biblioteca/` y aparecen como `colmena:<nombre>`.
- El orquestador recibe la lista con sus descripciones y **decide él** si algún nodo necesita alguna y a quién dársela (`Skill(<nombre>)` en sus herramientas). Él también puede usarlas.
- Si un nodo intenta usar una skill que no se le asignó, te llega como solicitud de permiso.

### Herramientas y permisos

- El **orquestador tiene todas las herramientas** de una sesión normal de Claude Code: archivos, terminal, web, notebooks, subagentes…
- Puede **dar a cada nodo las que quiera**: nombres (`Bash`, `WebFetch`…), reglas finas (`Bash(npm test:*)`, `Edit(src/**)`) o `default` para todas. También puede cambiarlas sobre la marcha (`otorgar_herramientas`).
- Lo asignado va **preaprobado**. Cuando un nodo intenta algo que no lo está —escribir fuera de su zona, un comando no cubierto por su regla, archivos fuera del proyecto— **Colmena te lo pregunta**: aparece en el Chat como solicitud del orquestador con botones **Permitir / Siempre / Denegar**, y también en la terminal. El nodo espera tu respuesta (10 min por defecto, `--espera-permiso`); sin respuesta, se deniega.
  <img src="docs/img/permiso.png" alt="Solicitud de permiso en el chat: dat_calc quiere ejecutar pip install pandas matplotlib" width="340">
- «Siempre» deja ese tipo de herramienta aprobada para ese nodo el resto de la ejecución.
- Desde la terminal: `python -m colmena --responder ejecuciones\<fecha> <número> si|siempre|no`
- Si prefieres que nunca pregunte y se deniegue directamente: `--permisos denegar`.

### Modo proyecto

Para que la colmena construya o modifique un proyecto real (código, documentación, datos…):

Desde la página de inicio, elige la carpeta del proyecto. O por terminal:

```bash
python -m colmena --proyecto C:\ruta\mi_app "Crea una API REST de tareas en FastAPI con tests y un README"
python -m colmena --proyecto C:\ruta\repo_existente "Añade exportación a CSV y sus tests"
```

- Todos los nodos trabajan **sobre esa carpeta** (nueva o existente) y pueden leerla entera.
- El orquestador asigna a cada grupo sus **zonas de escritura** (p. ej. Backend → `src/api`, QA → `tests`). Se aplican con las reglas de permisos de Claude Code: fuera de su zona, `Write`/`Edit` se deniegan. Ojo: un nodo con `Bash` puede escribir en cualquier sitio, así que el orquestador solo debe dárselo a quien lo necesite.
- El orquestador tiene `Read`, `Write`, `Edit`, `Bash`, `Glob` y `Grep` sobre todo el proyecto para **integrar y probar** antes de entregar.
- Si la carpeta es un **repositorio git**, se trabaja en una rama nueva `colmena/<fecha>` para que revises los cambios (`git diff main...colmena/<fecha>`) y los fusiones o descartes. Desactívalo con `--sin-rama`.
- El resumen final (qué se hizo, cómo ejecutarlo, pendientes) queda en `COLMENA.md` en la raíz del proyecto, además de en `RESULTADO.md`.

Un proyecto de código consume bastante más cuota que un informe: con Pro, empieza con 4–6 nodos.

### Opciones de la terminal

| Opción | Por defecto | Qué controla |
|---|---|---|
| `--max-nodos` | 8 | Tamaño máximo de la colmena que puede diseñar el orquestador |
| `--max-paralelo` | 2 | Sesiones de Claude trabajando a la vez |
| `--max-turnos` | 120 | Turnos totales antes de parar |
| `--modelo-orquestador` | sonnet | `sonnet`, `opus` o `haiku` (cada nodo lo elige el orquestador) |
| `--espera-limite` | 900 | Segundos de pausa al tocar el límite de uso; luego reanuda solo |
| `--timeout-turno` | 900 | Máximo por turno de un nodo |
| `--simulado` | — | Ensayo sin Claude real |
| `--proyecto DIR` | — | Modo proyecto sobre esa carpeta |
| `--sin-rama` | — | En modo proyecto, no crear rama git |
| `--salir-al-terminar` | — | Parar al entregar en vez de esperar instrucciones |
| `--decir DIR "texto"` | — | Enviar un mensaje al orquestador de una ejecución en marcha |
| `--permisos` | preguntar | `preguntar` (te consulta) o `denegar` |
| `--espera-permiso` | 600 | Segundos que espera tu respuesta a un permiso |
| `--responder DIR ID DEC` | — | Responder a una solicitud de permiso (`si`, `siempre`, `no`) |

## Cómo funciona

- **Cada nodo es una sesión de Claude Code** (`claude -p`) con su propio contexto. El primer turno se lanza con `--session-id` y los siguientes con `--resume`, así que el nodo recuerda todo lo que ha hecho.
- **Los nodos se despiertan por mensajes.** El motor mira qué nodos tienen mensajes sin leer y los lanza, con un máximo de `--max-paralelo` a la vez. Da prioridad a los mensajes internos de grupo, que son los rápidos.
- **La comunicación pasa por un servidor MCP local** (`colmena`) que Claude Code arranca para cada nodo. Herramientas disponibles: `enviar_mensaje`, `revisar_bandeja`, `leer_pizarra`, `escribir_pizarra` y `mi_contexto`. El orquestador tiene además `definir_topologia`, `crear_seccion_pizarra` y `finalizar`.
- **La identidad la fija el motor**, no el modelo. Un nodo no puede hacerse pasar por otro ni escribir a quien no tiene enlace: el servidor lo rechaza y le recuerda que lo pida a su representante.
- **Reglas de canal.** Dos nodos pueden hablar si comparten círculo:
  - el círculo raíz lo forman el orquestador y los representantes de primer nivel;
  - el círculo de un grupo lo forman sus miembros y los representantes de sus subgrupos;
  - los enlaces directos son excepciones que declara el orquestador.
- **Pizarra.** Se crean solas las secciones `global`, `resultado` y `grupo-<id>` (privada de cada grupo). Los permisos aceptan `*`, ids de nodo, `grupo:<id>` y `representantes`. El orquestador puede leerlo todo.
- **Aislamiento por grupo.** Cada grupo trabaja en su carpeta `trabajo/<grupo>/` (o en sus zonas, en modo proyecto), con las herramientas que el orquestador le asignó. Lo que se salga de eso pasa por tu aprobación (ver «Herramientas y permisos»).
- **Todo queda en `colmena.db` (SQLite):** mensajes, pizarra y eventos. La web lee de ahí por SSE. Los registros completos de cada sesión están en `logs/<nodo>.jsonl`.

## Sobre el uso de tu plan Pro

- Colmena solo invoca el **CLI oficial de Claude Code** en tu propio ordenador. Elimina `ANTHROPIC_API_KEY` del entorno de los nodos para que se use la sesión de tu plan; si prefieres pagar por API, usa `--permitir-api-key`. Según la documentación de Anthropic (actualización del 7 de octubre de 2026), `claude -p` con la sesión iniciada consume los límites de tu suscripción. Es para uso personal: no lo ofrezcas como servicio a terceros con tu cuenta.
- **Un plan Pro se agota rápido con varios agentes**, porque cada turno de cada nodo cuenta. Empieza con colmenas pequeñas (4–6 nodos y `--max-paralelo 2`) y modelos `sonnet` o `haiku`. Cuando se toca el límite, el sistema se pausa y reintenta solo. Para colmenas grandes, Max es bastante más cómodo.
- El "≈ coste API" de la cabecera es la estimación que da Claude Code de lo que costaría por API. Con tu plan no se cobra aparte.

## Archivos

```
colmena/
  __main__.py     CLI
  motor.py        planificador: despierta nodos y lanza claude -p
  mcp_server.py   herramientas MCP de cada nodo
  herramientas.py lógica de mensajes, pizarra y topología
  topologia.py    validación, círculos de comunicación y permisos
  prompts.py      instrucciones de orquestador, representantes y miembros
  servidor.py     app web: inicio, vista en vivo, gestor de colmenas
  arranque.py     configuración por defecto y localización de Claude Code
  skills.py       descubre tus skills de Claude Code y gestiona la biblioteca de Colmena
  simulador.py    Claude falso para ensayos
  web/            página de inicio, vista en vivo e icono (index.html?demo muestra una simulación)
```
