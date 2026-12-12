# Arquitectura

El navegador usa React y PDF.js. Vite sirve los recursos locales del visor y reenvía `/api` a FastAPI en el puerto 8000. PyMuPDF trabaja detrás del módulo PDF. El perfil local del navegador guarda borradores por UUID, página, selección, zoom, propiedades de edición e historial reversible. La raíz de trabajo guarda originales, OCR y copias.

| Ruta HTTP | Función |
|---|---|
| `POST /api/documents` | Envía PDF binario y nombre de presentación, valida el archivo y registra su SHA-256. |
| `GET /api/documents/{id}` | Devuelve propiedades y clasificación de páginas. |
| `GET /api/documents/{id}/original` | Proporciona el PDF a PDF.js. |
| `GET /api/documents/{id}/pages/{n}` | Inspecciona texto, imágenes, fuentes y geometría. La numeración empieza en 1. |
| `GET /api/documents/{id}/pages/{n}/preview` | Produce PNG acotado y orientado como la página visible. |
| `GET /api/documents/{id}/pages/{n}/ocr?language=es` | Lee el resultado OCR persistido o devuelve `null`. |
| `POST /api/documents/{id}/pages/{n}/ocr?language=en` | Reconoce la página en CPU o devuelve el resultado en caché. Ambas rutas admiten `export_id` para reconocer una copia. |
| `POST /api/documents/{id}/pages/{n}/working-preview` | Valida las operaciones y devuelve el PNG de la copia de trabajo, sin publicarla. |
| `POST /api/documents/{id}/exports` | Valida permisos, SHA-256, maquetación, texto, procedencia y regiones. Publica el PDF con un UUID nuevo. |
| `GET /api/documents/{id}/exports/{export_id}` | Descarga esa copia con un nombre identificable. |

Los identificadores aleatorios controlan las rutas. Cada importación contiene `original.pdf`, `document.json` y su carpeta `exports`. La importación se publica mediante un traslado dentro de la misma raíz. Cada copia se publica desde un archivo temporal tras finalizar correctamente. Los hosts admitidos son `localhost` y `127.0.0.1`. Las escrituras requieren una cabecera propia y la API carece de CORS abierto. Inicia los procesos mediante los comandos loopback del README.

## OCR y verificación

FastAPI invoca el intérprete Python OCR por separado. El intercambio usa PNG por entrada estándar y JSON por salida estándar. El proceso carga únicamente rutas de pesos locales, utiliza cuatro hilos CPU y tiene un tiempo máximo de 75 s. Solo una inferencia puede iniciarse a la vez. La caché JSON se escribe mediante reemplazo atómico y su clave incluye versión del motor, artefacto, hash, página e idioma. Cada línea detectada lleva polígono, rectángulo normalizado y confianza. Cuando hay texto PDF bajo la región, se compara con el OCR conservando acentos, signos y mayúsculas.

Las regiones de edición se definen en la página visible. PyMuPDF elimina el texto anterior dentro del área autorizada y recompone el nuevo con las métricas de fuente. La previsualización y la exportación usan el mismo código. Se reabre el PDF generado, se comprueba el texto extraído de cada bloque y se comparan los píxeles de todas las páginas fuera de bloques, anotaciones y marca de procedencia. La marca y el asunto del PDF se verifican por separado. Un fallo impide la publicación de la copia.

## Puntos de integración

| Trabajo futuro | Contrato reutilizable |
|---|---|
| OCR | `PageRaster` entrega PNG y dimensiones. El JSON de OCR ya asocia las líneas y sus coordenadas al raster y al hash de origen. Se puede volver a medir con las mismas referencias sobre un futuro derivado. |
| Procesamiento de imagen y restauración | La misma imagen orientada y la geometría normalizada permiten procesar y comparar regiones. Una intervención producirá un derivado en el almacén, con referencia al hash del original. |
| ComfyUI y modelos visuales | El futuro adaptador consumirá el raster y, si aplica, la región normalizada, y devolverá un derivado con procedencia. ComfyUI correrá como servicio aislado. |
| DOCX | El manejo de bytes, UUID y artefactos es ajeno al formato. Cuando se incorpore DOCX, su adaptador tendrá operaciones propias de formato. El visor PDF podrá consumir una representación PDF generada localmente. |

La geometría de texto e imágenes de PyMuPDF se expresa en puntos de página sin rotar. Las anotaciones del cliente usan `[x0, y0, x1, y1]` en escala 0–1 sobre la **página visible**. El exportador transforma esas regiones a coordenadas PDF.
