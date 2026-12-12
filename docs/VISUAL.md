# Estudio IA

El módulo genera imágenes desde instrucciones y transforma imágenes PNG o JPEG propias o autorizadas. Usa una instancia dedicada de ComfyUI en `127.0.0.1:8188`. El editor PDF, OCR y restauración conservadora de Fase 3 se ejecutan por separado y siguen disponibles cuando ComfyUI está detenido.

La [Fase 7](PHASE7.md) amplía el registro a FLUX.2 Klein, Qwen-Image-Edit 2511 y LongCat-Image-Edit Turbo. La tabla de candidatos de esta página conserva el contexto de la selección inicial de Fase 4.

## Instalación en Windows

Se eligió **ComfyUI Portable NVIDIA v0.48.0**. El paquete fija una combinación oficial de Python, PyTorch y CUDA de usuario y se sustituye como una unidad al actualizar. La instalación manual con otro venv también aísla dependencias y permite elegir un wheel CUDA con más precisión, pero requiere mantener ese entorno y sus dependencias por separado. Portable se instala en `%USERPROFILE%\AI\tools\ComfyUI`, sin instalar el CUDA Toolkit ni reutilizar el Python de PaddleOCR o PyTorch de restauración. [Instalación oficial](https://docs.comfy.org/installation/comfyui_portable_windows) · [Release fijado](https://github.com/Comfy-Org/ComfyUI/releases/tag/v0.48.0) · [Instalación manual](https://docs.comfy.org/installation/manual_install)

```powershell
.\scripts\install-comfyui.ps1
.\scripts\start-comfyui.ps1
.\scripts\start.ps1
```

Abre el editor desde el launcher y entra en **Estudio IA**. Puedes iniciar ComfyUI desde esa pantalla o desde el panel de Windows. Al terminar, usa **Detener ComfyUI** en el launcher o detén el motor desde PowerShell.

```powershell
.\scripts\stop.ps1
.\scripts\stop-comfyui.ps1
```

El YAML de búsqueda de modelos y el PID registrado se guardan en `%USERPROFILE%\AI\work\local-document-studio-comfyui`, junto con directorios independientes de entrada, salida, temporales, perfil de ComfyUI y logs. ComfyUI se inicia manualmente y los scripts existentes de Studio se pueden usar por separado. ComfyUI se inicia en modo `--offline`, sin nodos de terceros ni nodos de servicios asociados, sin apertura automática del navegador y con metadatos de ComfyUI desactivados en el PNG intermedio. FastAPI usa HTTP directo y un WebSocket de progreso en loopback sin proxy, y el navegador de Studio habla con FastAPI mediante su origen local. El flujo de la aplicación usa exclusivamente nodos nativos.

## Selección del modelo

La elección inicial es **FLUX.2 [klein] 4B destilado**, con pesos FP8 publicados por BFL y codificador Qwen3 4B FP4 de Comfy-Org. Usa el mismo transformer para generar y editar, con cuatro pasos, Euler, scheduler FLUX.2 y CFG 1. Los pesos 4B y el codificador base Qwen3 4B se publican bajo Apache-2.0. El código de referencia FLUX.2 es Apache-2.0 y ComfyUI es GPL-3.0. El VAE empleado es el recomendado para Klein 4B por Comfy-Org. La cuantización del codificador reduce el espacio y deja margen frente a sus 8,04 GB en BF16. [Código de referencia](https://github.com/black-forest-labs/flux2) · [Pesos FP8 de BFL](https://huggingface.co/black-forest-labs/FLUX.2-klein-4b-fp8) · [Codificador y VAE de Comfy-Org](https://huggingface.co/Comfy-Org/Flux-2-Klein-4B) · [Workflows oficiales](https://docs.comfy.org/tutorials/flux/flux-2-klein)

| Candidato revisado | Soporte, requisitos esperados y decisión |
|---|---|
| FLUX.2 [klein] 9B destilado | ComfyUI nativo, BFL ofrece FP8 y NVFP4 con licencia no comercial para los pesos. El codificador 8B y las activaciones aumentan la presión de VRAM y RAM. Potencial para instrucciones visuales más complejas. Sin mediciones locales. [Pesos NVFP4 oficiales](https://huggingface.co/black-forest-labs/FLUX.2-klein-9b-nvfp4) |
| FLUX 3 Image Klein | Modelo 5,6B con soporte nativo, BF16, INT8 y NVFP4 para ComfyUI, generación y edición de múltiples referencias. BFL anuncia INT8 desde 8 GB de VRAM y tiempos de 4–9 s a 1 MP en otras GPU. El repositorio de ComfyUI requiere aceptar la licencia FLUX Kommunity de los pesos y los ejemplos incluyen un expansor de instrucciones adicional. Sin mediciones locales. [Publicación del fabricante](https://bfl.ai/blog/flux-3-image-klein/) · [Distribución ComfyUI](https://huggingface.co/black-forest-labs/flux-3-image-klein-comfy) |
| Qwen-Image-Edit 2511 | Apache-2.0, editor con énfasis en seguimiento de instrucciones, coherencia, texto y referencias. ComfyUI nativo con FP8 e INT8. El workflow INT8 documentado almacena unos 28,9 GB entre transformer, codificador, VAE y LoRA. En 16 GB de VRAM exige descarga a RAM. Sin mediciones locales. [Modelo y código](https://huggingface.co/Qwen/Qwen-Image-Edit-2511) · [Workflow INT8](https://github.com/Comfy-Org/workflow_templates/blob/main/templates/image_qwen_image_edit_2511_int8.json) |
| Qwen-Image-2.1 / Turbo | Modelo 7B más reciente para generación y edición, texto y RGBA. Los repositorios oficiales de código y pesos incluyen la **Qwen Research License** de uso no comercial. ComfyUI ofrece INT8, incluido transformer de 7,26 GB y codificador INT8 de 9,35 GB. La suma, antes de activaciones y VAE, apunta a offload en esta GPU. Sin mediciones locales. [Repositorio Qwen](https://github.com/QwenLM/Qwen-Image-2.1) · [Soporte ComfyUI](https://comfy.org/qwen-image-2.1/) |
| FLUX.1 Kontext [dev] | Editor 12B que maneja cambios dirigidos y texto en imágenes. Ruta local nativa en ComfyUI con BF16 y FP8 en los ejemplos oficiales, codificador T5 adicional, código de referencia Apache-2.0 y pesos con licencia no comercial. Presión de memoria mayor que el 4B inicial. Sin mediciones locales. [Pesos y términos](https://huggingface.co/black-forest-labs/FLUX.1-Kontext-dev) · [Guía ComfyUI](https://docs.comfy.org/tutorials/flux/flux-1-kontext-dev) |
| LongCat-Image-Edit Turbo | Alternativa de edición por instrucciones de ocho pasos. Código y pesos Apache-2.0. Comfy-Org publica el transformer BF16 de 12,54 GB para workflows nativos, aparte del codificador y del VAE. El modelo de generación es independiente. Sin mediciones locales. [Meituan](https://huggingface.co/meituan-longcat/LongCat-Image-Edit-Turbo) · [Archivos ComfyUI](https://huggingface.co/Comfy-Org/LongCat-Image) |

Los tamaños de archivos son cifras de almacenamiento y el gasto de memoria incluye activaciones, contexto CUDA y cachés. Los candidatos ajenos al benchmark se evaluaron a partir de documentación. El archivo [comfy-install.json](../studio/workflows/comfy-install.json) fija revisiones, tamaños en bytes, archivos y SHA-256 del Portable y de los tres pesos. Total de pesos **8.255.049.810 bytes (7,69 GiB)**. El instalador comprueba los hashes antes de publicar archivos y puede reanudar parciales.

## API y conservación

| Ruta | Función |
|---|---|
| `GET /api/visual/status` | Disponibilidad, versión, inventario de componentes, resoluciones y workflows compatibles. |
| `POST /api/visual/images` | Importa PNG, JPEG, WebP o TIFF estático hasta 50 MiB, 24 MP y 8192 px por lado. Archiva los bytes originales con UUID y SHA-256. |
| `GET /api/visual/images/{id}/preview` | PNG orientado de comparación sin EXIF ni transparencia. |
| `POST /api/visual/jobs` | Valida permiso, modelo, perfil, workflow, texto, semilla, dimensiones y referencias. `source_id` identifica la imagen principal y `reference_ids` admite hasta dos UUID adicionales en perfiles multirreferencia. |
| `GET /api/visual/jobs` y `GET /api/visual/jobs/{id}` | Historial paginado y estado persistentes bajo la raíz de Studio. |
| `DELETE /api/visual/jobs/{id}` | Solicita cancelación por UUID y espera confirmación terminal. |
| `GET /api/visual/jobs/{id}/result` | Previsualiza el PNG validado. |
| `POST /api/visual/jobs/{id}/export` | Descarga el PNG con los píxeles del resultado y un bloque de procedencia iTXt. |

Se aceptan ambas dimensiones en 512, 768, 1024, 1280 o 1536 px. Ambos [workflows JSON](../studio/workflows) se seleccionan por identificador. FastAPI fija los nodos a partir de las plantillas y solo sustituye campos tipados. Solo una tarea de Studio puede estar activa en este proceso. Tras un reinicio de FastAPI se consulta el UUID preexistente. Se conservan las instrucciones en el historial local, mientras que la descarga registra su hash, el de la plantilla, el del original y el de la previsualización, además de fecha, ID de tarea, versión de ComfyUI, pesos, workflow, resolución y semilla. El hash del original se comprueba al procesar y antes y después de exportar. Los archivos temporales de la tarea se limpian al finalizar. Los resultados son material gráfico generado o derivado y se mantienen fuera del circuito de integridad, OCR y exportación documental.

## Runtime instalado y límites

Python embebido 3.13.14, PyTorch 2.14.1+cu130, torchvision 0.29.1+cu130, torchaudio 2.11.0+cu130, comfy-aimdo 0.6.2, comfy-kitchen 0.2.43, ComfyUI Frontend 1.61.13 y templates 0.11.130. El paquete trae 87 distribuciones de Python, inventariadas en `dependencias-portable.txt` junto a las métricas. Studio añade `websockets` 16.1.1 en su lockfile para seguir el progreso. El Portable descomprimido y los pesos ocupan juntos **12.860.510.758 bytes (11,98 GiB)** de tamaño lógico. El archivo comprimido temporal se retira tras instalar. El primer arranque en esta máquina tardó varios minutos en importar extensiones de Python. El arranque posterior, verificado con el mismo script, tardó 13,86 s.

La configuración probada usa un modelo, una referencia y una tarea activa desde Studio. 1536 px es el límite de esta fase. El modelo puede reinterpretar colores, geometría, texto y detalle fino. El PNG exportado conserva las dimensiones del resultado. Su procedencia se guarda en metadatos y se comprueba por hashes. El pico histórico de 15.883 MiB fue global en WDDM y coincidió con un entorno en el que pudieron concurrir modelos de IA externos. El dato de RAM de la tabla corresponde al conjunto de trabajo de ComfyUI. La contención puede alterar tanto la disponibilidad de memoria como los tiempos observados. [Resultados y limitación metodológica](TESTING.md#estudio-ia-fase-4)


## Preparación de Fase 5

Quedan versionados el contrato HTTP de trabajos visuales, los workflows y el esquema de procedencia PNG. Para incorporar otro formato en Fase 5, quedan disponibles el almacenamiento por UUID con SHA-256, el raster orientado y los contratos independientes para la edición documental y la generación visual. La Fase 5 incorpora coordinación con SwinIR y acceso a los originales de imágenes desde el módulo Archivos. [Alcance actual](PHASE5.md)
