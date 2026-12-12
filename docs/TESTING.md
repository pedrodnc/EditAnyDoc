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
