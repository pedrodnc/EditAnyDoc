# EditAnyDoc · Local Document Studio

> **En desarrollo.** Todavía no hay una versión descargable ni un instalador. Para probarlo hay que preparar el entorno desde el código, tal como se describe en [Arranque en Windows](#arranque-en-windows).
>
> *Local-first editor for scanned and native PDFs: select text on the page, retype it and export an independent copy, with CPU OCR and no cloud services. Work in progress; no standalone download yet.*

EditAnyDoc permite **editar el texto visible de un PDF escaneado como si fuera un documento de texto**. El usuario reconoce la página, selecciona un fragmento sobre la propia imagen, lo reescribe, lo borra o inserta texto nuevo. El editor reconstruye el fondo, imita la tipografía y la maquetación de la zona y exporta una copia PDF independiente. También trabaja con PDF nativos y mixtos, transcripciones OCR, imágenes y fragmentos sencillos de DOCX.

Todo se procesa en el equipo. El servicio escucha solo en `127.0.0.1`, el OCR corre en CPU y los documentos no salen de la máquina. El original no se modifica: cada exportación es un archivo nuevo y se comprueba que el SHA-256 del original no cambia.

El código se ofrece bajo GNU AGPL v3.0 (`AGPL-3.0-only`). Las dependencias y los recursos de terceros conservan sus propias licencias. [Licencia](LICENSE)

## Cómo funciona la edición local

1. **Abrir.** El PDF se importa en una carpeta de trabajo local identificada por UUID. El original queda intacto.
2. **Reconocer.** PaddleOCR en CPU detecta líneas, palabras y su geometría. El resultado se guarda con el documento.
3. **Seleccionar y editar.** Se selecciona el texto sobre la página, o una zona libre, y se escribe la versión nueva. Hay deshacer, rehacer y ajuste manual de fuente, tamaño, interlineado y posición.
4. **Previsualizar.** El servicio compone la página con PyMuPDF: retira el texto antiguo, recupera el fondo y dibuja el nuevo con un estilo estimado a partir de la propia página o de una muestra elegida.
5. **Aplicar y exportar.** Los cambios se acumulan en un borrador que se recupera al volver a abrir el editor. La exportación verifica la copia completa, incluido que el texto fuera de las zonas editadas no cambie, antes de entregarla.

La arquitectura es un servicio FastAPI con PyMuPDF y un worker OCR aislado, y una interfaz React con PDF.js. [Arquitectura](docs/ARCHITECTURE.md) · [Decisiones](docs/DECISIONS.md)

## Estado

| Área | Estado |
|---|---|
| Selección, sustitución, borrado e inserción sobre escaneos (fases 9A–9C) | Implementado y verificado con escaneos sintéticos, en las dos rutas de composición, con giro, recorte y copias reabiertas |
| Integración final y matriz de aceptación (9D) | En curso. El recorrido guiado está verificado; la matriz general sigue pendiente |
| Consolidación de pruebas y CI (9.4) | Pendiente |
| Ventana de escritorio para Windows | Prototipo probado localmente: abre el editor en una ventana propia y arranca el servicio en loopback. Aún depende de Python, del OCR y del código fuente instalados en el equipo, así que **no hay descarga autónoma** |
| DOCX avanzado, rendimiento y versión estable (fases 10–12) | Pendiente |

**Qué se prueba.** Una suite de pytest en CPU con PDF sintéticos generados en memoria; regresiones en Chrome real con Playwright, que exportan, descargan y reabren la copia y comparan píxeles, líneas base y SHA-256 del original; y pruebas separadas con los motores OCR reales. Las pruebas no usan documentos reales ni GPU. [Pruebas](docs/TESTING.md) · [Seguimiento de la fase 9](docs/PHASE9_PROGRESS.md) · [Hoja de ruta](ROADMAP.md)

**Límites conocidos.** La fidelidad depende de la calidad del escaneo y de que exista una fuente local parecida a la original. Las pérdidas detectadas se documentan en el seguimiento de la fase 9. Los módulos de restauración visual y Estudio IA son opcionales y requieren motores y modelos que se instalan aparte.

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

En **Documentos**, abre **Cómo editar** para consultar los recorridos de edición de un escaneo. Empieza con **Reconocer texto**, selecciona el párrafo sobre la página o usa **Buscar texto** y **Marcar zona**. **Aplicar cambio** lo guarda en el borrador y **Exportar copia** genera el PDF independiente tras revisar las páginas editadas.

1. Importa o arrastra un PDF de hasta 50 MiB y 250 páginas. El inspector muestra sus metadatos y los elementos detectados en la página seleccionada.
2. Activa **Seleccionar región** y arrastra sobre la página. Elige contorno o resaltado y añade una nota opcional. Puedes quitar anotaciones antes de exportar.
3. Para componer texto, elige un bloque o una línea visible en **Página → Bloques de texto**, o delimita una región. En el inspector **Editar texto**, ajusta familia, variante, tamaño, color, alineación, sangría y espaciado. **Vista en directo** comprueba el ajuste mientras escribes. Si desborda, ajusta los límites del bloque o reduce el tamaño. Usa **Ctrl+Intro** para guardar. **Ctrl+Z** y **Ctrl+Y** controlan el historial desde el visor.
4. En **OCR**, elige español o inglés y reconoce una página o un intervalo. Navega entre bloques, líneas y palabras, contrasta la confianza con la imagen y guarda las revisiones en el borrador. Puedes copiar el texto o descargar un TXT. Revisar una transcripción conserva intactos la imagen visible y el texto PDF original. Para imágenes independientes, abre **Archivos → Imágenes**.
5. Usa **Previsualizar** para comparar la página original con la copia de trabajo. **Exportar copia** comprueba el PDF completo, mantiene un archivo independiente y ofrece un diagnóstico si hay desbordamiento o cambios inesperados. Guarda los bloques pendientes antes de exportar. Los PDF escaneados también pueden exportarse directamente. El panel OCR admite como fuente la última copia exportada.
6. **Borradores locales** recupera los documentos guardados en el perfil y origen actuales de Chrome. El editor conserva las operaciones y el bloque pendiente aunque cambies de página o recargues. Desde el visor, **Alt+Re Pág** y **Alt+Av Pág** cambian de página.

[Auditoría, capacidades y pruebas de Fase 8](docs/PHASE8.md) · [Vía de desarrollo](ROADMAP.md) · [Arquitectura](docs/ARCHITECTURE.md) · [Decisiones](docs/DECISIONS.md) · [Pruebas](docs/TESTING.md)

## Restauración visual

Instala el entorno opcional con `.\scripts\install-restoration.ps1` y conserva el OCR local de Fase 2 para verificar resultados. Abre **Restauración visual** en la barra superior y usa la página seleccionada del PDF o selecciona un PNG, JPEG, WebP o TIFF estático. Prueba los ajustes, compara ambas imágenes y revisa las diferencias OCR. Cuando coincidan las transcripciones y confirmes la revisión visual, descarga el PNG restaurado con sus dimensiones y procedencia.

[Instalación, modelos, límites y resultados de restauración](docs/RESTORATION.md)


## Estudio IA

Para generar diseños o editar imágenes propias y plantillas gráficas autorizadas, usa **Iniciar ComfyUI** en el launcher o en **Estudio IA**. En un equipo nuevo, `.\scripts\install-comfyui.ps1` prepara el motor y FLUX. El instalador de modelos visuales añade Qwen-Image-Edit 2511 o LongCat-Image-Edit Turbo al almacén de Studio. Después de arrancar, selecciona el modelo, su perfil y el workflow. Configura la instrucción, las imágenes de referencia, las dimensiones y la semilla. El historial permite comparar el resultado con el original o con otra inferencia y exportar un PNG con procedencia. Puedes detener el motor desde el launcher o con `.\scripts\stop-comfyui.ps1`. [Compatibilidad, instalación y mediciones](docs/PHASE7.md)

[Instalación, arquitectura, modelo y límites de Estudio IA](docs/VISUAL.md) · [Mediciones históricas](docs/TESTING.md#estudio-ia-fase-4)

## Exportación de material propio

Studio trabaja con archivos propios. Conserva la procedencia en metadatos y en el catálogo local. La apariencia, el texto OCR, los logotipos y los metadatos de origen carecen de efectos sobre la autorización de las operaciones. Las copias nuevas mantienen los píxeles o el contenido previstos por la operación y el original conserva su SHA-256. [Política técnica y compatibilidad](docs/EXPORTS.md)

## DOCX, imágenes y composición PDF

Abre **Archivos** para inspeccionar y editar fragmentos de texto en una copia DOCX, ajustar imágenes o componer un PDF a partir de páginas locales. **Exportaciones** reúne las copias descargables de los módulos. En la barra inferior, **Servicios IA** muestra el estado de cada motor y la memoria global disponible, además del desglose por proceso que pueda proporcionar el controlador.

[Formatos, uso, arquitectura y límites de Fase 5](docs/PHASE5.md)
