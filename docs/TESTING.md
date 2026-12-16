# Verificación

La [verificación documental de Fase 8](PHASE8.md#verificación-reproducible) incluye fixtures sintéticos nuevos, una prueba de Chrome y mediciones reproducibles para edición, OCR y exportación. Los informes y capturas se guardan fuera del repositorio.

Desde la raíz, ejecuta:

```powershell
uv sync --locked
uv run --locked pytest -q
uv run --locked ruff check .
uv run --locked ruff format --check .
npm.cmd --prefix frontend ci
npm.cmd --prefix frontend run typecheck
npm.cmd --prefix frontend run build
```

Las pruebas generan en memoria los PDFs de «Archivo Boreal», «Estación Linar» y otras entidades ficticias. Usan directorios temporales para originales y copias. Cubren importación y rechazo, clasificación, texto, fuentes, imágenes, PNG, páginas rotadas, integridad, exportaciones independientes, autorización y validación de rutas.

Para repetir la comprobación en navegador, genera un ejemplo en la raíz de trabajo aprobada:

```powershell
uv run --locked python -c "from pathlib import Path; from tests.synthetic import sample_pdf; (Path.home() / 'AI' / 'work' / 'local-document-studio' / 'atlas-sintetico.pdf').write_bytes(sample_pdf('native', 'scanned', 'rotated'))"
```

Arranca ambos servicios según el README y abre el visor. Importa el ejemplo, cambia de página y de zoom, consulta **Página** y **Documento**, añade una anotación con nota, abre la previsualización y exporta. Comprueba que la copia solo presenta los cambios solicitados y que las páginas sin operaciones mantienen sus píxeles. La aplicación conserva el PDF importado byte por byte.

## Verificación de Fase 2 · 2026-12-12

33 pruebas pytest, incluidas las 21 originales. Los casos nuevos ejercitan los permisos de plantilla, el texto de reemplazo, la rotación, el ajuste, los desbordamientos, la caché OCR y su recuperación tras reiniciar, los errores, las máscaras de píxeles y el rechazo de cambios fuera del área editable. Pasaron Ruff, comprobación de tipos y compilación Vite.

La prueba en Chrome 159 usa FastAPI y Vite reales y un perfil temporal. Importa un PDF sintético, reconoce español e inglés, recupera el OCR y una transcripción tras recargar, comprueba los permisos, ensaya un desbordamiento, edita y revierte cambios, conserva una anotación al cambiar de borrador, compara y descarga la copia, valida la región editada con OCR y confirma el SHA-256 del original. Se vigilan las solicitudes externas y los errores de página. Para repetirla, instala `playwright-core` fuera del repositorio, apunta `LDS_PLAYWRIGHT_MODULE` al módulo y ejecuta `node tests/browser_phase2.cjs` con los servicios activos. Si defines `LDS_BROWSER_EVIDENCE`, esa carpeta recibe las capturas.

## Rendimiento del OCR en Windows

```powershell
uv run --locked python -m tests.measure_ocr
```

Ryzen 7 5800X, cuatro hilos CPU del motor, raster de hasta 1600 × 2200 px. Tres lanzamientos nuevos del proceso por idioma con dos hojas sintéticas de muestra. El tiempo total incluye rasterizado, arranque del intérprete, carga de pesos, inferencia y contraste del resultado. El pico es el conjunto de trabajo del proceso OCR que informa Windows.

| Idioma | Total mín.–máx. | Mediana total | Inferencia mín.–máx. | Pico máx. | Lectura en caché |
|---|---:|---:|---:|---:|---:|
| Español | 7,03–7,51 s | 7,22 s | 3,15–3,66 s | 1290,0 MiB | 8,48 ms |
| Inglés | 6,54–6,87 s | 6,55 s | 3,02–3,11 s | 1290,2 MiB | 9,54 ms |

Una primera ejecución durante la instalación agotó los 75 s. El lote posterior terminó completo y ambas rutas funcionaron en la prueba de Chrome. Las mediciones corresponden a páginas sencillas y a un único PC.

## Restauración visual Fase 3

```powershell
uv run --locked python -m tests.measure_restoration "$env:USERPROFILE/AI/work/local-document-studio-phase3-benchmark" --stability
```

Tres imágenes propias generadas con semilla fija. Comparten siete líneas de referencia con tamaños de 12 a 35 px, números, tildes, signos y un gráfico ficticio. Varían tamaño, JPEG, ruido, desenfoque e iluminación. La salida de cada motor y el original se leen con el mismo OCR español. CER y WER son distancias de edición respecto a la transcripción conocida, divididas por sus caracteres y palabras respectivos. Se conserva puntuación y acentuación y se normaliza el espaciado. La prueba genera PNG y JSON en la carpeta de evidencias, fuera de Git.

| Muestra | Resolución | CER / WER original | CER / WER OpenCV | CER / WER SwinIR | Tiempo OpenCV / SwinIR |
|---|---:|---:|---:|---:|---:|
| JPEG fuerte, calidad 23 | 820 × 610 | 2,54 % / 10,53 % | 3,55 % / 13,16 % | 3,05 % / 10,53 % | 0,115 s / 23,029 s |
| Sombra y ruido, JPEG 43 | 1480 × 1030 | 2,03 % / 7,90 % | 7,61 % / 26,32 % | 2,03 % / 10,53 % | 0,205 s / 24,716 s |
| Desenfoque (σ 1,7), JPEG 55 | 2180 × 1620 | 19,29 % / 50,00 % | 18,27 % / 52,63 % | 17,77 % / 47,37 % | 0,256 s / 43,903 s |

Los tiempos de motor incluyen carga de modelo e inferencia cuando corresponda, y guardado PNG. Excluyen el arranque del intérprete y el OCR. La duración del subproceso fue 0,443–0,823 s para OpenCV y 23,739–44,551 s para SwinIR en la tanda comparativa. Se activó mediana en las dos muestras con ruido, se aplicaron luz/contraste a OpenCV y se mezcló SwinIR al 60 %. Todo a escala 1×. Se ejecutaron 3/3 casos por motor. Las seis restauraciones cambiaron algún texto OCR frente a su propio original, por lo que la política aplicada en el panel bloquearía cada exportación con esos parámetros.

| Medición | Pico RAM del proceso | VRAM asignada por PyTorch | VRAM reservada por PyTorch |
|---|---:|---:|---:|
| OpenCV, lote CER/WER | 96,82 MiB | 0 | 0 |
| SwinIR, lote CER/WER | 1423,89 MiB | 2054,65 MiB | 4072 MiB |
| SwinIR, estrés 4096 × 3072 | 1542,80 MiB | 2054,85 MiB | 4070 MiB |
| OCR de la tanda | 845,10 MiB | 0 | 0 |

RAM representa el máximo conjunto de trabajo individual informado por Windows. La VRAM mide el asignador de PyTorch y excluye la memoria de contexto, escritorio y otros procesos. El estrés SwinIR procesó 12,58 MP en 156,488 s y mantuvo los bloques de 378 px. Las dos repeticiones JPEG dieron el mismo SHA-256 de salida y 8,729 / 8,648 s. El pico es por proceso y las ejecuciones dependen de la resolución y la carga del equipo.

En los recortes comparados, SwinIR redujo el granulado de los bordes JPEG sin mejorar CER en esa muestra. OpenCV suavizó ruido e igualó parte de la iluminación, pero la mediana desdibujó trazos finos en la muestra con sombra. El gráfico siguió reconocible en los recortes. En el caso desenfocado, SwinIR mejoró ambos indicadores y quedaron errores importantes en el texto más pequeño. El conjunto es diagnóstico y no permite inferir el rendimiento sobre todos los escaneos.

### Automatización y Chrome

42 pruebas pytest en total, incluidas las 33 de Fase 2. Se prueban procesamiento OpenCV real, límites de dimensiones, normalización, detección de diferencias con tildes y signos, motores ausentes, cancelación de subproceso y GPU no disponible/OOM simulados, además de permisos y procedencia de la descarga. El escenario de Chrome 159 usa FastAPI y Vite reales y un perfil aislado. Verifica una página escaneada, cancelación de SwinIR, comparación, PNG con SHA de procedencia, original idéntico y bloqueo de exportación con una imagen propia cuyo OCR difiere. El escenario de Fase 2 se ejecuta por separado contra los mismos servicios.

Con el servidor en loopback y `LDS_PLAYWRIGHT_MODULE` apuntando a playwright-core externo al repo:

```powershell
node tests/browser_phase3.cjs
node tests/browser_phase2.cjs
```

## Estudio IA Fase 4

Con ComfyUI Portable y Studio en marcha, ejecuta desde la raíz:

```powershell
uv run --locked python -m tests.measure_visual
node tests/browser_phase4.cjs
# Con ComfyUI detenido y Studio activo
node tests/browser_phase4.cjs --offline
```

Para Chrome, usa `LDS_PLAYWRIGHT_MODULE` y `LDS_BROWSER_EVIDENCE` como en Fase 3. El benchmark escribe `metrics.json`, logs por trabajo, PNG y `comparativas.png` en `%USERPROFILE%\AI\work\local-document-studio-phase4-benchmark`. `--smoke` limita la ejecución a una generación y una edición de 512 px. Solo usa figuras creadas con Pillow y una fotografía sintética que el propio lote genera antes de degradarla. El lote inicial, con el proceso recién iniciado, se conserva en `local-document-studio-phase4-benchmark-first`.

### Resultados reales en RTX 5060 Ti

RTX 5060 Ti de 16 GB, driver 621.47, CUDA del wheel 13.0 y capacidad 12.0. ComfyUI ejecutó el transformer FP8, el codificador FP4 y el VAE en la ruta CUDA. Semilla de referencia 41027, Euler, cuatro pasos y CFG 1. Los picos muestreados son memoria global de la GPU por `nvidia-smi` en WDDM y conjunto de trabajo del proceso ComfyUI en RAM. La columna de ComfyUI incluye las cargas y decodificación ejecutadas en ese trabajo. El tiempo total añade comunicación, cola, escritura y sondeo.

| Caso | ComfyUI (s) | Total (s) | VRAM pico (MiB) | RAM pico (MiB) |
|---|---:|---:|---:|---:|
| Cartel 512 × 512, primera carga | 27,26 | 27,83 | 15.624 | 6.617,4 |
| Cartel 512 × 512, lote final | 5,90 | 6,67 | 15.680 | 6.277,5 |
| Cartel 1024 × 1024 | 5,58 | 6,30 | 15.654 | 6.455,7 |
| Cartel 1536 × 1536 | 8,06 | 8,84 | 15.771 | 6.454,5 |
| Cambio de color 512 × 512 | 4,53 | 5,09 | 15.661 | 6.400,1 |
| Cambio de estilo 1024 × 1024 | 8,87 | 9,66 | 15.733 | 6.344,1 |
| Cambio de color 1536 × 1536 | 14,41 | 14,98 | 15.790 | 6.007,3 |
| Paisaje sintético 1024 × 1024 | 5,58 | 6,27 | 15.565 | 5.725,1 |
| Restauración creativa 1024 × 1024 | 12,15 | 12,75 | 15.857 | 6.095,7 |
| Cancelación de un trabajo de 1536 × 1536 | 0,31 | 0,69 | 14.765 | 5.102,8 |
| Nueva generación a 512 × 512 tras cancelar | 4,31 | 4,81 | 15.604 | 5.379,9 |

El máximo de ambos lotes fue de **15.883 MiB de VRAM global** y **6.632,1 MiB de RAM del proceso**. En el lote final, los picos fueron de 15.857 MiB y 6.455,7 MiB. El valor de VRAM mide el dispositivo completo en WDDM y no permite identificar la VRAM de ComfyUI.

El primer paso de muestreo llegó a los **25,45 s** en frío, incluyendo validación, carga y codificación de texto y primera iteración. El registro del sampler muestra unos 3 s para su propia inicialización y primer paso en esa ejecución. La prueba confirmó la cancelación en **0,44 s desde la solicitud**. La descarga de modelos vía `/free` dejó la GPU en 13.333 MiB frente a 15.121 MiB y el proceso en 2.671,3 MiB frente a 5.379,9 MiB. Para liberar el contexto completo, usa el script de parada. El lote final completó nueve trabajos y canceló uno, sin errores de memoria. Las pruebas automatizadas simulan un OOM y comprueban que se puede enviar otro trabajo. En el primer lote falló una edición al no encontrarse su entrada temporal. Se serializaron las lecturas y escrituras concurrentes del historial en Windows y el lote final repitió esa edición con éxito.

Inspección de imágenes:

- El cartel reprodujo «ATLAS LUNAR» y un único creciente en las tres resoluciones. La prueba usa un título breve.
- El círculo pasó de turquesa a carmesí y se conservaron los tres cuadrados, el marco y la composición. El error medio absoluto RGB fuera de la zona del círculo fue de 6,403/255 a 512 px y 5,410/255 a 1536 px.
- La tarea de estilo conservó la disposición del marco, círculo y tres cuadrados y los reinterpretó con textura de linograbado.
- La edición fotográfica suavizó bloques JPEG visibles y conservó el encuadre general, pero reconstruyó detalles y empeoró el PSNR frente a la referencia sintética de 24,139 dB a 22,510 dB. Su uso queda en la edición creativa, separado del control de fidelidad de escaneados.


### Verificación de la aplicación

62 pruebas pytest, incluidas las 42 de Fase 3. Pasaron Ruff, la comprobación de formato, la instalación de ambos lockfiles, TypeScript y la compilación Vite. Chrome 159.0.8154.59 verificó generación y edición reales, comparación, PNG identificado, historial después de recargar, cancelación y lectura del PDF original con el mismo SHA-256. Con ComfyUI detenido, Chrome comprobó que Studio muestra su indisponibilidad y procesa PDFs. La regresión de Fase 3 repitió cancelación SwinIR, OCR, anotaciones, comparación y exportación conservadora. Los recorridos no registraron solicitudes HTTP externas de la página ni errores de JavaScript. Captura y ejemplo de descarga en `%USERPROFILE%\AI\work\local-document-studio-phase4-browser`.

## Limitación metodológica de las mediciones de Fases 2 a 4

El usuario ejecutaba otros modelos de IA locales durante parte del trabajo. Las series anteriores conservan valor como comprobaciones funcionales de aquel entorno. No reconstruyen la carga ajena de cada muestra ni constituyen un benchmark aislado. RAM del sistema, VRAM global y latencias pueden reflejar congestión y concurrencia. Los picos de RAM documentados como conjunto de trabajo corresponden al proceso muestreado. La VRAM asignada y reservada por PyTorch de Fase 3 corresponde al asignador del worker SwinIR. Los 15.883 MiB de Fase 4 son del dispositivo completo. No se repitieron lotes de rendimiento en Fase 5. La Fase 5 consulta el estado de las cargas ajenas y supedita los nuevos ensayos controlados a una fase posterior.

## Verificación de Fase 5 · 2026-12-12

Se conservaron las 62 pruebas existentes y se añadieron 23 para llegar a **85 pruebas**. Se validaron paquetes DOCX inválidos y funciones no editables, texto y estilos, integridad byte por byte de las partes no editadas, PNG/JPEG/WebP/TIFF, EXIF, transparencia, máscara opaca, autorización, procedencia, extracción, composición y estados de GPU. Los casos de GPU prueban exclusión, cancelación, recuperación, presión de memoria simulada, descarga solicitada únicamente en la instancia dedicada e inventario ajeno sin atribución de VRAM cuando el driver la omite.

En Chrome **159.0.8154.59** con Vite y FastAPI reales en loopback se verificó la ruta de Fase 5, la regresión del editor PDF y OCR en español e inglés, OpenCV y exportación con OCR concordante, y la disponibilidad del editor con Estudio IA apagado. El recorrido usó documentos sintéticos, bloqueó solicitudes HTTP de la página a otros orígenes y terminó sin errores de JavaScript. Evidencias fuera de Git en `%USERPROFILE%/AI/work/local-document-studio-phase5-20261212120423`.

Durante una lectura de `GET /api/resources` se observaron 13.906 MiB en uso global, 2.145 MiB libres y cómputo externo, con ComfyUI apagado. WDDM dejó el consumo por PID sin desglose. La lectura describe disponibilidad puntual y se mantuvo el trabajo ajeno. Las inferencias CUDA reales de SwinIR y FLUX.2 quedan pendientes de revalidación con margen suficiente. La coordinación y la gestión de errores se comprobaron con adaptadores y procesos controlados por pruebas.

Con Studio en loopback y `LDS_PLAYWRIGHT_MODULE` configurado:

```powershell
node tests/browser_phase5.cjs
node tests/browser_phase2.cjs
node tests/browser_phase3.cjs --cpu-only
node tests/browser_phase4.cjs --offline
```

## Revisión de la política de exportación · 2026-12-12

La suite de partida superó 85 pruebas. Tras adaptar las comprobaciones a la nueva política y añadir dos casos, la suite superó 87. Los casos nuevos cubren un PDF escaneado que se exporta sin operaciones con todos los píxeles intactos y una plantilla sintética que edita la antigua zona reservada al sello. Las pruebas adaptadas comprueban texto y partes del DOCX, dimensiones de imágenes, rasterizados de restauración y Estudio IA, hashes y metadatos de procedencia. Ruff, TypeScript y la compilación Vite pasaron con los lockfiles existentes.

Chrome 159.0.8154.59 verificó con FastAPI y Vite reales los recorridos de PDF escaneado, plantilla PDF, DOCX, WebP a TIFF, composición PDF, OCR ES/EN y restauración OpenCV. Se reimportó la descarga PDF y se comprobó la igualdad exacta de los píxeles de las páginas sin operaciones. La prueba de Estudio IA se ejecutó en modo offline en Chrome. La ruta de exportación PNG se probó con un resultado sintético y se comprobó su igualdad exacta de píxeles con la vista previa. Evidencias en `%USERPROFILE%/AI/work/local-document-studio-exportaciones-20261212`.


## Launcher de Windows (Fase 6)

La referencia local de Fases 5 y 5.1 es `57a2796`. Pasaron las 87 pruebas de referencia antes de crearla. En Fase 6 pasaron 98 pruebas, con 11 nuevas para el ciclo de vida, inicio concurrente, identidad de procesos, puerto externo, recuperación de un registro obsoleto, cancelación, dependencias, configuración, presión GPU, frontend de producción y copias antiguas. También pasaron Ruff, su comprobación de formato, TypeScript y la compilación Vite.

Se instaló y retiró el acceso directo, se volvió a instalar con su icono y se abrió el panel desde él. La comprobación de la ventana real ejercitó inicio, reinicio con cambio de PID, parada y diagnóstico. Con la apertura automática habilitada se observó el editor abierto en una ventana de Chrome. Chrome 159.0.8154.59 verificó en producción PDF nativo y escaneado, OCR ES/EN, edición de bloques, anotación, restauración CPU, DOCX, imágenes, composición, exportaciones e integridad del original. En desarrollo se repitieron los recorridos de PDF, Archivos y Estudio IA sin ComfyUI. La prueba de producción solicitó además un recurso de cada familia PDF.js y arrancó ComfyUI desde **Estudio IA**, comprobando el estado de disponibilidad. Los recorridos usaron documentos sintéticos y vigilaron errores de página y solicitudes fuera del origen.

| Operación medida | Tiempo |
| --- | ---: |
| Editor de producción desde detenido | 1,016 s hasta respuesta de salud |
| Reinicio desde el launcher | 0,391 s de parada y 1,000 s hasta salud del nuevo PID |
| Parada del editor | 0,297 s con ComfyUI detenido |
| ComfyUI Portable desde terminal | 31,641 s hasta salud en el primer arranque medido |
| ComfyUI bajo demanda desde Chrome | 13,984 s hasta salud |
| Parada de ComfyUI | 1,703–1,704 s, confirmada con parada ordenada |
| Parada del editor con ComfyUI iniciado desde Chrome | 2,125 s en total, con ambos servicios cerrados |
| Servidor Vite en desarrollo | 1,140 s de arranque y 0,203 s de parada, además de FastAPI |

En reposo tras reiniciar, los tres procesos del entorno de la API sumaban 94,4 MiB de RAM residente y midieron 0 % de CPU en esa muestra corta. El launcher rondó los 124 MiB de RAM residente. Con ComfyUI listo y sin inferencia, los servicios sumaron alrededor de 1.100 MiB. En la lectura del editor había 16.823 de 32.690 MiB de RAM global disponibles, 14.712 de 16.311 MiB de VRAM global libres, GPU al 6 %, CPU global al 26,9 % y unos 179 GiB de disco libres. Se detectó cómputo externo y WDDM omitió la VRAM por PID. Los valores corresponden a muestras puntuales. Esta fase verificó disponibilidad y cierre de ComfyUI y dejó las inferencias y benchmarks de SwinIR y FLUX para una validación controlada posterior.

Para repetir la verificación de producción, inicia el launcher o ejecuta `.\scripts\start.ps1 -Production`, apunta `LDS_PLAYWRIGHT_MODULE` al módulo existente y ejecuta estos comandos. La opción `--comfy` comprueba el arranque real cuando el Portable y sus pesos están disponibles.

```powershell
$env:LDS_URL = 'http://127.0.0.1:8000'
node tests/browser_launcher.cjs
node tests/browser_phase5.cjs
node tests/browser_phase2.cjs
node tests/browser_phase3.cjs --cpu-only
node tests/browser_phase4.cjs --offline
```

La evidencia local está en `%USERPROFILE%\AI\work\lds-phase6-verification`. Los ajustes de verificación aíslan los documentos, registros, exportaciones y temporales de los datos de uso diario.

## Comparación de modelos visuales (Fase 7)

La [evaluación de la Fase 7](PHASE7.md) reúne las mediciones, los componentes exactos y el método de prueba. `tests/measure_visual_models.py` requiere una instancia ComfyUI gestionada por Studio con un perfil de verificación separado del uso habitual. La prueba usa directamente el motor durante la tanda para distinguir el estado frío del caliente. Chrome verifica por separado el ciclo habitual de la aplicación, que libera pesos tras cada trabajo.
