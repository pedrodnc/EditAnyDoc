# Arquitectura

El navegador usa React y PDF.js. Vite sirve los recursos locales del visor y reenvía `/api` a FastAPI en el puerto 8000. PyMuPDF trabaja detrás del módulo PDF. Los cambios del usuario se mantienen en el navegador hasta solicitar una exportación.

| Ruta HTTP | Función |
|---|---|
| `POST /api/documents` | Envía PDF binario y nombre de presentación, valida el archivo y registra su SHA-256. |
| `GET /api/documents/{id}` | Devuelve propiedades y clasificación de páginas. |
| `GET /api/documents/{id}/original` | Proporciona el PDF a PDF.js. |
| `GET /api/documents/{id}/pages/{n}` | Inspecciona texto, imágenes, fuentes y geometría. La numeración empieza en 1. |
| `GET /api/documents/{id}/pages/{n}/preview` | Produce PNG acotado y orientado como la página visible. |
| `POST /api/documents/{id}/exports` | Valida autorización y regiones, comprueba el hash y genera una copia PDF nueva. |
| `GET /api/documents/{id}/exports/{export_id}` | Descarga esa copia con un nombre identificable. |

Los identificadores aleatorios controlan las rutas. Cada importación contiene `original.pdf`, `document.json` y su carpeta `exports`. La importación se publica mediante un traslado dentro de la misma raíz. Cada copia se publica desde un archivo temporal tras finalizar correctamente. Los hosts admitidos son `localhost` y `127.0.0.1`. Las escrituras requieren una cabecera propia y la API carece de CORS abierto. Inicia los procesos mediante los comandos loopback del README.

## Puntos de integración

| Trabajo futuro | Contrato reutilizable |
|---|---|
| OCR | `PageRaster` entrega PNG y dimensiones. Una futura salida de OCR asociará texto y coordenadas a la página y mantendrá el original como evidencia. |
| Procesamiento de imagen y restauración | La misma imagen orientada y la geometría normalizada permiten procesar y comparar regiones. Una intervención producirá un derivado en el almacén, con referencia al hash del original. |
| ComfyUI y modelos visuales | El futuro adaptador consumirá el raster y, si aplica, la región normalizada, y devolverá un derivado con procedencia. ComfyUI correrá como servicio aislado. |
| DOCX | El manejo de bytes, UUID y artefactos es ajeno al formato. Cuando se incorpore DOCX, su adaptador tendrá operaciones propias de formato. El visor PDF podrá consumir una representación PDF generada localmente. |

La geometría de texto e imágenes de PyMuPDF se expresa en puntos de página sin rotar. Las anotaciones del cliente usan `[x0, y0, x1, y1]` en escala 0–1 sobre la **página visible**. El exportador transforma esas regiones a coordenadas PDF.
