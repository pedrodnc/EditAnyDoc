# Local Document Studio

Aplicación web local para inspeccionar y anotar PDF, reconocer texto en escaneados, editar bloques de plantillas propias y restaurar páginas e imágenes. Studio preserva el original y valida la copia antes de exportarla.

## Arranque en Windows

Prepara el entorno y la compilación desde la raíz del repositorio. Usa uv, el Python 3.12 del proyecto y Node.js con npm.

```powershell
uv sync --locked
npm.cmd --prefix frontend ci
npm.cmd --prefix frontend run build
.\scripts\install-shortcut.ps1
```

Abre **Local Document Studio** desde el escritorio y pulsa **Iniciar Studio**. El navegador predeterminado abre el editor en el puerto 8000. El panel permite abrirlo de nuevo, iniciar ComfyUI bajo demanda, consultar el diagnóstico y detener los servicios. Usa `.\scripts\remove-shortcut.ps1` para retirar el acceso directo.

Puedes abrir el panel directamente con `.\scripts\launcher.ps1`. Desde terminal, ejecuta `.\scripts\start.ps1 -Production` para producción o `.\scripts\start.ps1` para desarrollo con Vite. El acceso de desarrollo predeterminado es el puerto 5173. Ambos modos usan `.\scripts\stop.ps1` para parar los servicios registrados. [Configuración y mantenimiento de Windows](docs/PHASE6.md)

Instala el OCR opcionalmente con `.\scripts\install-ocr.ps1`. Usa `-Uv <ruta-absoluta-a-uv.exe>` si uv está instalado fuera del PATH. El instalador solo descarga las dependencias CPU y tres pesos de inferencia. Las rutas predeterminadas están bajo `%USERPROFILE%\AI\tools\local-document-studio-ocr` y `%USERPROFILE%\AI\models\local-document-studio-ocr`.

### Arranque en terminal para diagnóstico

**Terminal 1 · API**

```powershell
Set-Location '<ruta-del-repositorio>'
uv run --locked uvicorn studio.app:app --host 127.0.0.1 --port 8000 --no-access-log
```

**Terminal 2 · interfaz**

```powershell
Set-Location '<ruta-del-repositorio>\frontend'
npm.cmd run dev
```

Abre [127.0.0.1:5173](http://127.0.0.1:5173). Para detener los servicios, pulsa `Ctrl+C` en la terminal de Vite y en la terminal de Uvicorn. Para servir la compilación localmente usa `npm.cmd run build` seguido de `npm.cmd run preview`; su URL es [127.0.0.1:4173](http://127.0.0.1:4173) y usa la misma API local.

La raíz de datos predeterminada es `%USERPROFILE%\AI\work\local-document-studio`. Usa **Configuración** en el launcher para cambiarla o asignar una carpeta de exportaciones. Studio admite las rutas históricas de `.env`. Mantén los datos fuera del repositorio.

## Uso

1. Importa o arrastra un PDF de hasta 50 MiB y 250 páginas. El inspector muestra sus metadatos y los elementos detectados en la página seleccionada.
2. Activa **Seleccionar región** y arrastra sobre la página. Elige contorno o resaltado y añade una nota opcional. Puedes quitar anotaciones antes de exportar.
3. Revisa la página con **Previsualizar**. La vista usa el renderizado del servidor y superpone las anotaciones del borrador.
4. En **OCR**, elige español o inglés y selecciona **Reconocer página**. Las regiones se resaltan en el visor. Puedes guardar una revisión de la transcripción sin alterar el PDF y comprobar la coincidencia con el texto extraíble cuando existe.
5. Para editar una plantilla propia, elige un bloque en **Página → Bloques de texto** o delimita una región. Introduce el texto y ajusta la tipografía, la alineación, la sangría y el espaciado. Guarda el bloque. Usa **Deshacer** y **Rehacer** en el historial.
6. Abre **Previsualizar** para comparar la página original con la copia de trabajo validada. Si detecta desbordamiento o cambios inesperados, Studio muestra el error. **Exportar copia** guarda un PDF independiente sin marcas añadidas. Puedes exportar el escaneo tal como se importó, incluso sin operaciones de edición. En el panel OCR puedes reconocer y contrastar el texto visible de la última copia exportada.
7. El selector **Borradores locales** vuelve a abrir documentos guardados en el perfil y origen actuales del navegador. La recarga recupera el último borrador y pide volver a confirmar los permisos.

[Vía de desarrollo](ROADMAP.md) · [Arquitectura](docs/ARCHITECTURE.md) · [Decisiones](docs/DECISIONS.md) · [Pruebas](docs/TESTING.md)

## Restauración visual

Instala el entorno opcional con `.\scripts\install-restoration.ps1` y conserva el OCR local de Fase 2 para verificar resultados. En **Restauración visual**, usa la página visible del PDF o selecciona un PNG, JPEG, WebP o TIFF estático. Prueba los ajustes, compara ambas imágenes y revisa las diferencias OCR. Cuando coincidan las transcripciones y confirmes la revisión visual, descarga el PNG restaurado con sus dimensiones y procedencia.

[Instalación, modelos, límites y resultados de restauración](docs/RESTORATION.md)


## Estudio IA

Para generar diseños o editar imágenes propias y plantillas gráficas autorizadas, usa **Iniciar ComfyUI** en el launcher o en **Estudio IA**. En un equipo nuevo, `.\scripts\install-comfyui.ps1` prepara el motor y FLUX. El instalador de modelos visuales añade Qwen-Image-Edit 2511 o LongCat-Image-Edit Turbo al almacén de Studio. Después de arrancar, selecciona el modelo, su perfil y el workflow. Configura la instrucción, las imágenes de referencia, las dimensiones y la semilla. El historial permite comparar el resultado con el original o con otra inferencia y exportar un PNG con procedencia. Puedes detener el motor desde el launcher o con `.\scripts\stop-comfyui.ps1`. [Compatibilidad, instalación y mediciones](docs/PHASE7.md)

[Instalación, arquitectura, modelo y límites de Estudio IA](docs/VISUAL.md) · [Mediciones históricas](docs/TESTING.md#estudio-ia-fase-4)

## Exportación de material propio

Studio trabaja con archivos propios. Conserva la procedencia en metadatos y en el catálogo local. La apariencia, el texto OCR, los logotipos y los metadatos de origen carecen de efectos sobre la autorización de las operaciones. Las copias nuevas mantienen los píxeles o el contenido previstos por la operación y el original conserva su SHA-256. [Política técnica y compatibilidad](docs/EXPORTS.md)

## DOCX, imágenes y composición PDF

Abre **Archivos** para inspeccionar y editar fragmentos de texto en una copia DOCX, ajustar imágenes o componer un PDF a partir de páginas locales. **Exportaciones** reúne las copias descargables de los módulos. En la barra inferior, **Servicios IA** muestra el estado de cada motor y la memoria global disponible, además del desglose por proceso que pueda proporcionar el controlador.

[Formatos, uso, arquitectura y límites de Fase 5](docs/PHASE5.md)
