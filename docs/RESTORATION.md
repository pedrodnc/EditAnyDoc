# Restauración visual local

El panel **Restauración visual** procesa la página seleccionada del PDF importado o un PNG/JPEG independiente. Ajusta el motor, los filtros o la intensidad, la escala y el idioma del OCR. Puedes cancelar desde el panel, comparar el original y el resultado al tamaño de la ventana o a escala de píxel, y consultar los cambios de transcripción. La descarga es un PNG de una sola página o imagen, con un pie visible «COPIA RESTAURADA - DERIVADA» fuera del área restaurada.

## Instalación reproducible

Desde PowerShell 7, con las dependencias base y el OCR de Fase 2 instalados:

```powershell
.\scripts\install-restoration.ps1
.\scripts\start.ps1
```

Entorno de inferencia en `%USERPROFILE%\AI\tools\pytorch`. Python 3.12.16, PyTorch **2.12.0+cu132**, OpenCV Python headless **4.13.0.92** (runtime **4.13.0**), NumPy **2.5.5**, psutil **7.2.2**. El resto de versiones exactas figura en [restoration-constraints.txt](../scripts/restoration-constraints.txt). Pillow **13.0.0** queda en el entorno de la API. Se reutiliza el OCR de Fase 2 con PaddlePaddle CPU **3.3.1**, PaddleOCR **3.3.2**, PaddleX **3.3.12** y PP-OCRv5 Mobile local. Las ubicaciones se pueden configurar con `LDS_RESTORATION_PYTHON` y `LDS_SWINIR_MODELS`.

Se usó el wheel oficial Windows x64 para CPython 3.12. El driver NVIDIA **621.47** soporta CUDA 13.5 y el wheel usa CUDA **13.2** y cuDNN **9.20.0**. La RTX 5060 Ti respondió con compute capability **12.0** y el wheel enumera **sm_120**. `scripts/check-gpu.py` coteja una multiplicación matricial CPU/GPU y ejecuta 30 pasadas de una red convolucional con salida idéntica en cada repetición. En la repetición final tras instalación, 13,32 ms por pasada en promedio, 275,01 MiB asignados y 478 MiB reservados por PyTorch. El contexto CUDA informó 15.172 MiB libres de 16.283 MiB visibles. `nvidia-smi` informó 15.108 MiB libres de 16.311 MiB, dada su forma de contabilizar WDDM y el momento de la captura. La instalación no requiere CUDA Toolkit. [Ruedas oficiales](https://download.pytorch.org/whl/cu132/torch/) · [PyTorch 2.12 y Blackwell](https://pytorch.org/blog/pytorch-2-12-release-blog/)

## Selección de motores

| Motor y referencia oficial | Dependencias, licencia y mantenimiento | Compatibilidad y riesgos documentales |
|---|---|---|
| **OpenCV 4.13.0**, seleccionado. En upstream ya figuran 4.14.0 y 5.1.0. | Wheel headless Windows y NumPy. Apache-2.0 para OpenCV, sin pesos. Hay releases recientes. | CPU medida en este equipo. Mediana 3 × 3, corrección de fondo acotada y CLAHE suave. La mediana difuminó trazos finos en la muestra con ruido. |
| **SwinIR v0.0**, seleccionado. Código fijado en `6545850fbf8df298df73d81f3e8cba638787c8bd`, rama sin actividad reciente (último commit público de 2022). | PyTorch, OpenCV, NumPy. Código Apache-2.0. Los autores publican el checkpoint en su release, sin una licencia separada de pesos localizada. Adaptación local de utilidades de inferencia para prescindir de timm. | Windows y Blackwell medidos. Se eligió reducción de artefactos JPEG en color a escala 1× con mezcla ajustable. Limpió los bordes JPEG. Aún puede suavizar puntos, tildes o trazos. |
| **Real-ESRGAN v0.3.0**, rama consultada en `a4abfb2979a7` (2024). | BSD-3-Clause para el código. Pesos oficiales en releases; sin términos de pesos verificados por separado. Integra BasicSR, PyTorch/torchvision y herramientas opcionales para caras. | La ruta Python requeriría resolver dependencias y probar kernels actuales. El ejecutable NCNN/Vulkan es otra ruta. Su superresolución adversarial puede reconstruir detalles de caracteres. Quedó fuera de las mediciones. |
| **Restormer v1.0**, rama consultada en `68dc6ac472db` (2025). | MIT para el código; los pesos oficiales se enlazan por tarea, con licencia separada sin verificar. La implementación de referencia usa PyTorch, BasicSR y einops. | Candidato para ruido/desenfoque. Haría falta portar y medir las activaciones por resolución y el efecto sobre caracteres pequeños. Quedó fuera de las mediciones. |
| **DocTr**, sin release versionada, rama consultada en `044648919b6b` (2026). | PyTorch y OpenCV, componentes de geometría e iluminación. La licencia del repositorio define el algoritmo incluyendo código, documentación y datos, y restringe el uso comercial. No se verificaron términos separados para cada peso. | Corrige perspectiva y luz. El remuestreo geométrico puede desplazar o recortar detalles. Windows/Blackwell, recursos y OCR quedan sin medir. |

Las estimaciones de riesgo de los tres candidatos descartados se basan en sus métodos y dependencias publicados. Los datos cuantitativos de rendimiento y VRAM se limitan a los dos motores ejecutados.

[Versiones de OpenCV](https://github.com/opencv/opencv/releases) · [Apache-2.0 de OpenCV](https://github.com/opencv/opencv/blob/4.13.0/LICENSE) · [SwinIR](https://github.com/JingyunLiang/SwinIR/tree/6545850fbf8df298df73d81f3e8cba638787c8bd) · [Real-ESRGAN v0.3.0](https://github.com/xinntao/Real-ESRGAN/releases/tag/v0.3.0) · [Restormer v1.0](https://github.com/swz30/Restormer/releases/tag/v1.0) · [DocTr y su licencia](https://github.com/fh2019ustc/DocTr/blob/044648919b6b28f2cb1b288db6d8fd97749db537/LICENSE.md)

El checkpoint **006_colorCAR_DFWB_s126w7_SwinIR-M_jpeg30.pth**, del release oficial **v0.0**, se guarda bajo `%USERPROFILE%\AI\models\local-document-studio-swinir` con SHA-256 `3b906265f869a90793e91f4532f7b3aa4de8146195acd156464bbe9b473a482d`. El instalador comprueba también el código y la licencia. El proceso de inferencia vuelve a comprobar ambos hashes de ejecución y abre los pesos con `weights_only=True`. Carga archivos locales y no descarga pesos durante el uso. [Checkpoint oficial y release](https://github.com/JingyunLiang/SwinIR/releases/tag/v0.0)

## Integridad y límites

- Los originales se almacenan byte a byte bajo UUID, con SHA-256 verificado antes y después del trabajo y antes y después de generar una descarga. Las imágenes para trabajar se orientan con EXIF y se convierten a RGB. Las transparencias se componen sobre blanco. La API y las tareas se ejecutan en loopback.
- Se permite una tarea activa. El worker ejecuta los motores solo sobre PNG locales. La GPU procesa bloques con margen, conserva el ensamblado en RAM y se fija un presupuesto de asignación de PyTorch del 35 % de la VRAM visible. Ante un OOM de activación reintenta con bloques de 378, 189 y 98 px. Un fallo de inicialización o un OOM persistente devuelve un error. El proceso se termina al cancelar o agotar el tiempo. Los estados y las últimas seis previsualizaciones pertenecen a la sesión del servidor.
- Las entradas PNG/JPEG se limitan a 50 MiB, 24 MP y 8192 px por lado. El raster de PDF se acota a 4096 px por lado (2400 px si se elige 2×). La salida de trabajo se limita a 24 MP. La ampliación opcional 2× usa interpolación bicúbica. No se evaluó un modelo neuronal de superresolución.
- El OCR compara ambos rasterizados, con un máximo de 1600 × 2200 px, conservando tildes, mayúsculas y puntuación. Bloquea la exportación si difiere, no detecta texto en ambas muestras o no puede verificarlas. La coincidencia permite pasar a revisión visual y confirmación de permiso. El OCR puede omitir los mismos detalles en ambas imágenes, y la revisión sigue siendo necesaria para símbolos, gráficos, tipografía y estructura. Los resultados sin texto detectable quedan limitados a la comparación.
- La exportación añade la marca fuera del contenido, con procedencia PNG que registra hash del original, página, parámetros, modelo y versiones del motor/OCR. La copia rasterizada no conserva la capa de texto, metadatos ni firmas del PDF. No se sobrescribe el original ni se reconstruye un PDF completo.

Consulta el [benchmark reproducible y los resultados](TESTING.md#restauración-visual-fase-3).
