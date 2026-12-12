# Verificación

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

Arranca ambos servicios según el README y abre el visor. Importa el ejemplo, cambia de página y de zoom, consulta **Página** y **Documento**, añade una anotación con nota, abre la previsualización y exporta. Comprueba en la copia la marca visible de cada página. La aplicación conserva el PDF importado byte por byte.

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
