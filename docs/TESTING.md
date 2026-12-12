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
