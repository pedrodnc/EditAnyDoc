# Arquitectura

El navegador usa React y PDF.js. FastAPI sirve la aplicación compilada y la API en loopback en producción. En desarrollo, Vite sirve los recursos locales del visor y reenvía `/api` a FastAPI. El launcher Windows y los comandos de terminal comparten el controlador de servicios. PyMuPDF trabaja detrás del módulo PDF. El perfil local del navegador guarda borradores por UUID, página, selección, zoom, propiedades de edición e historial reversible. La raíz de trabajo guarda originales, OCR y copias. [Arquitectura de arranque](PHASE6.md)

| Ruta HTTP | Función |
|---|---|
| `POST /api/documents` | Envía PDF binario y nombre de presentación, valida el archivo y registra su SHA-256. |
| `GET /api/documents/{id}` | Devuelve propiedades y clasificación de páginas. |
| `GET /api/documents/{id}/original` | Proporciona el PDF a PDF.js. |
| `GET /api/documents/{id}/pages/{n}` | Inspecciona texto, imágenes, fuentes y geometría. La numeración empieza en 1. |
| `GET /api/documents/{id}/pages/{n}/preview` | Produce PNG acotado y orientado como la página visible. |
| `GET /api/documents/{id}/pages/{n}/ocr?language=es` | Lee el resultado OCR persistido o devuelve `null`. |
| `POST /api/documents/{id}/pages/{n}/ocr?language=en` | Reconoce la página en CPU o devuelve el resultado en caché. Ambas rutas admiten `export_id` para reconocer una copia. |
| `POST /api/documents/{id}/pages/{n}/working-preview` | Devuelve PNG y verifica el documento completo por defecto. Con `?scope=page` verifica solo la página activa para la vista directa. |
| `GET /api/document-fonts` | Enumera familias y variantes PDF y Windows compatibles, sin servir archivos de fuente. |
| `GET /api/artifacts/image/{id}` | Recupera la ficha de la última imagen local tras verificar el hash del original. |
| `GET/POST /api/artifacts/image/{id}/ocr?language=es` | Consulta caché o reconoce una imagen original registrada en Archivos. |
| `POST /api/documents/{id}/exports` | Valida SHA-256, maquetación, texto, procedencia y regiones. Publica el PDF con un UUID nuevo. |
| `GET /api/documents/{id}/exports/{export_id}` | Descarga esa copia con un nombre identificable. |

Los identificadores aleatorios controlan las rutas. Cada importación contiene `original.pdf`, `document.json` y su carpeta `exports`. La importación se publica mediante un traslado dentro de la misma raíz. Cada copia se publica desde un archivo temporal tras finalizar correctamente. Los hosts admitidos son `localhost` y `127.0.0.1`. Las escrituras requieren una cabecera propia y la API carece de CORS abierto. Inicia los procesos mediante los comandos loopback del README.

## OCR y verificación

FastAPI invoca el intérprete Python OCR por separado. El intercambio usa PNG por entrada estándar y JSON por salida estándar. El proceso carga únicamente rutas de pesos locales, utiliza cuatro hilos CPU y tiene un tiempo máximo de 75 s. Solo una inferencia puede iniciarse a la vez. La caché JSON se escribe mediante reemplazo atómico y su clave incluye versión del motor, artefacto, hash, página e idioma. Cada línea detectada lleva polígono, rectángulo normalizado y confianza. El resultado añade palabras cuando hay cajas del motor compatibles con el texto, y bloques geométricos de índices de línea. La caché anterior sigue consultable y el reconocimiento explícito la completa en un archivo versionado nuevo. El cliente procesa intervalos de páginas secuencialmente y forma los TXT con correcciones del borrador. Cuando hay texto PDF bajo la región, se compara con el OCR conservando acentos, signos y mayúsculas.

Las regiones de edición se definen en la página visible. PyMuPDF elimina el texto anterior dentro del área autorizada y recompone el nuevo con las métricas de fuente. La previsualización y la exportación usan el mismo código. Se reabre el PDF generado, se comprueba el texto extraído de cada bloque y se comparan los píxeles de todas las páginas fuera de los bloques y las anotaciones solicitados. La procedencia se guarda en los metadatos PDF. Un fallo impide la publicación de la copia. La vista directa valida la página activa y el flujo de exportación conserva la comprobación de todas las páginas. El borrador local conserva además las propiedades y los cuadros de texto pendientes entre páginas.

## Puntos de integración

| Trabajo futuro | Contrato reutilizable |
|---|---|
| DOCX | El adaptador de Fase 5 comparte el almacenamiento por UUID y SHA-256. Su vista estructural y sus operaciones sobre fragmentos tienen un contrato específico. [Arquitectura de Fase 5](PHASE5.md) |

La geometría de texto e imágenes de PyMuPDF se expresa en puntos de página sin rotar. Las anotaciones del cliente usan `[x0, y0, x1, y1]` en escala 0–1 sobre la **página visible**. El exportador transforma esas regiones a coordenadas PDF.

## Restauración visual

`RestorationService` coordina trabajos de una página o una imagen. `restoration_worker.py` recibe un PNG orientado y los parámetros validados, ejecuta OpenCV o SwinIR en un proceso aislado y devuelve PNG y métricas. La API reusa el worker OCR local sobre ambos rasterizados. Solo publica una descarga tras la doble verificación del hash, la coincidencia del texto detectado, la revisión visual y el permiso de copia.

| Ruta HTTP | Función |
|---|---|
| `GET /api/restoration/engines` | Enumera motores y disponibilidad de archivos locales. |
| `POST /api/restoration/images` | Conserva los bytes originales de un PNG, JPEG, WebP o TIFF estático, con UUID y hash. |
| `POST /api/restoration/jobs` | Inicia una tarea para imagen o página y devuelve el UUID del trabajo. |
| `GET /api/restoration/jobs/{id}` | Devuelve progreso, estado, métricas y diferencias OCR. |
| `DELETE /api/restoration/jobs/{id}` | Solicita cancelación y termina la inferencia activa. |
| `GET /api/restoration/jobs/{id}/preview/{source\|result}` | Lee el raster de comparación. |
| `POST /api/restoration/jobs/{id}/export` | Descarga el PNG con sus dimensiones originales de salida si pasa las verificaciones y se confirma la revisión visual. |

Los checkpoints están fuera del repositorio y se comprueban antes de cargar. El contrato de raster y resultado deja el worker sustituible por otro adaptador local en una fase futura. [Detalle de restauración](RESTORATION.md)


## Estudio IA

`VisualService` gestiona imágenes PNG/JPEG, historial y resultados en `visual/` bajo la raíz de trabajo. `ComfyClient` conecta con la instancia independiente en `127.0.0.1:8188`. Envía workflows de nodos nativos versionados, escucha eventos de progreso por WebSocket y consulta estado, historial y resultado por HTTP. FastAPI valida los UUID, permite la cancelación dirigida y publica un PNG diferenciado de los derivados documentales. React accede a estos contratos desde el módulo Estudio IA. El editor PDF, OCR y restauración mantienen sus controles propios. [Instalación, endpoints y procedencia](VISUAL.md)

El registro `visual_models.py` asocia cada modelo con workflows, perfiles de muestreo, archivos requeridos y límite de referencias. La API calcula disponibilidad por perfil y admite referencias adicionales por UUID. Conserva el contrato de la fuente principal y los registros de trabajos de FLUX anteriores. Cada grafo usa un PNG temporal por referencia y un único resultado, con limpieza al completar, cancelar o fallar. El servicio solicita liberar modelos de ComfyUI al terminar; la reserva GPU abarca esa solicitud y se comparte con SwinIR. [Modelos y benchmark](PHASE7.md)
