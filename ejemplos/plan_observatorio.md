# Observatorio de calidad del aire de Madrid

Construye en esta carpeta una aplicación completa y funcionando que muestre la calidad del aire de Madrid.

## Qué debe tener

1. **Datos**
   - Localiza una fuente pública de datos de calidad del aire de Madrid (estaciones, contaminantes NO2, PM10, PM2.5 y O3, mediciones horarias o diarias). Documenta la fuente y su licencia.
   - Escribe un proceso en Python que descargue o lea esos datos, los limpie y los guarde en una base SQLite (`datos/aire.db`) con un esquema documentado.
   - Si no hay acceso a datos reales, genera un conjunto sintético realista y márcalo claramente como sintético en la app y en el README.

2. **API (backend)**
   - Una API en Python (FastAPI) con al menos: lista de estaciones, mediciones de una estación por rango de fechas, último valor de cada estación y ranking de estaciones por contaminante.
   - El contrato de la API (rutas, parámetros y JSON de respuesta) debe acordarse y escribirse en la pizarra ANTES de que el frontend lo consuma.
   - Tests con pytest que cubran todas las rutas.

3. **Dashboard (frontend)**
   - Una web estática (HTML, CSS y JS, sin framework, con Chart.js desde CDN) servida por la propia API.
   - Mapa o lista de estaciones con su estado (bueno / regular / malo según umbrales oficiales que documentes), gráfico de evolución de una estación y ranking.
   - Que se vea bien y sea claro para un ciudadano, no solo para un técnico.

4. **Integración y entrega**
   - Un único comando para arrancar todo, documentado en el README.
   - Antes de terminar, alguien debe instalar las dependencias, cargar los datos, ejecutar los tests y arrancar la app para comprobar que responde.
   - README con arquitectura, cómo ejecutarlo, fuentes de datos y limitaciones conocidas.

## Restricciones

- Python 3.10+ y nada que requiera instalar servicios aparte (sin Docker, sin bases de datos de servidor).
- Estamos en Windows: los comandos de ejemplo del README deben funcionar en PowerShell.
- Presupuesto: plan Pro. Organízate con pocos nodos y bien aprovechados.

## Criterio de terminado

`pytest` pasa, la app arranca con el comando del README y el dashboard muestra datos en el navegador.
