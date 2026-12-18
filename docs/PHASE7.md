# Fase 7 · Modelos para edición visual local

Investigación del 12 de diciembre de 2026. Destino Windows 11, Ryzen 7 5800X, 32 GiB de RAM y RTX 5060 Ti de 16 GiB (Blackwell, capacidad CUDA 12.0). La referencia local de Fase 6 es `b123e60`, sobre `c2bb98c`. La suite original pasó sus 98 pruebas.

## Recursos y método

La primera lectura de C: fue de 161.861.959.680 bytes libres (150,75 GiB). Windows informó 18.891 MiB de RAM disponibles de 32.691 MiB visibles. La GPU tenía 1.413 MiB globales ocupados, 9 % de utilización y 16.311 MiB totales. El almacén configurado bajo `AI/models` ocupaba 8.379.079.707 bytes (7,80 GiB), incluidos 8.255.049.810 bytes de FLUX, 21.108.052 de OCR y 102.921.845 de SwinIR. Los demás runtimes y modelos del equipo tienen su propio ciclo de vida. Una parte del espacio global ocupado corresponde al trabajo externo temporal indicado por el usuario.

El Portable existente es **ComfyUI 0.48.0, PyTorch 2.14.1+cu130**, CUDA 13.0 y driver 621.47. SwinIR usa un entorno separado con **PyTorch 2.12.0+cu132**. Ambos intérpretes informaron capacidad (12, 0). Los flujos de esta fase usan nodos incorporados. OCR continúa en CPU. El inventario de NVIDIA en WDDM devuelve procesos de escritorio y valores de consumo por PID no disponibles. Las pruebas muestrean la carga del equipo y distinguen la RAM residente del proceso, la reserva del asignador de PyTorch y la VRAM global.

La búsqueda de pesos revisó el almacén configurado y las ubicaciones conocidas de la caché Hugging Face, LM Studio y Portable. Ningún archivo de los candidatos apareció allí antes de la descarga. El Portable ocupa 4,606 GB y los entornos de restauración y OCR 3,064 GB y 0,764 GB. OpenCV 4.13.0, PaddlePaddle 3.3.1 y PaddleOCR 3.3.2 siguieron disponibles. C: contiene las descargas de Studio. D: tenía unos 16,87 GiB libres y quedó fuera de la instalación.

| Recurso | Inicio | Cierre, servicios de verificación detenidos |
|---|---:|---:|
| C: libre global | 150,75 GiB | 92,24 GiB |
| RAM global disponible | 18.891 MiB | 19.339 MiB |
| VRAM global ocupada | 1.413 MiB | 178 MiB |
| Almacén configurado | 7,80 GiB · 15 archivos | 48,69 GiB · 21 archivos |

El incremento atribuible a los seis pesos nuevos fue **43.898.535.571 bytes (40,88 GiB)**. La variación de espacio global incluye la actividad normal de Windows y de las otras cargas. Al cierre se midieron 15.873 MiB globales de VRAM libre y 0 % de actividad de GPU. Los puertos aislados 18007, 18187 y 15177 quedaron libres.

## Selección y alternativas

Los tamaños se expresan en GB decimales. «Conjunto» suma los componentes necesarios para la variante de referencia y puede incluir pesos reutilizables. Las estimaciones de RAM libre son márgenes de planificación y varían por resolución, tamaño de las referencias y caché de Windows. Cuando el conjunto lógico supera la VRAM, el motor intercambia pesos entre CPU y GPU por etapas.

Como referencia para las variantes pendientes, un conjunto de 13–18 GB se evaluaría con 8–12 GiB de RAM libre inicial y la mayor parte posible de la VRAM. Para conjuntos de 22–32 GB, el margen de partida sería 12–18 GiB de RAM libre y offload. A partir de 40 GB se espera presión fuerte de RAM y posible paginación en este equipo. Son presupuestos aproximados para imágenes de hasta 1 MP. Las activaciones aumentan con la resolución, el número de referencias y el perfil de atención.

| Modelo y licencia | Distribución local, memoria y capacidad diferenciada |
|---|---|
| **FLUX.2 [klein] 4B**, 15-01-2026, 4B, Apache-2.0 | Base instalada. FP8 + encoder FP4 + VAE, 8,255 GB. Nativo en ComfyUI. Generación y edición en cuatro pasos. El 4B base sin destilar también existe en BF16, con más pasos y mayor latencia. [Fabricante](https://github.com/black-forest-labs/flux2) · [ComfyUI](https://docs.comfy.org/tutorials/flux/flux-2-klein) |
| **Qwen-Image-Edit, 2509 y 2511**, 18-08, 22-09 y 23-12 de 2025, ~20B, Apache-2.0 | La revisión 2511 es la elegida. Nativo, FP8 mixto, BF16 e INT8 con rotación; existen GGUF y SVDQuant externos. Edición dirigida de texto, objetos, personas y composición multirreferencia. La revisión inicial trabaja con una imagen; 2509 y 2511 admiten varias. 2511 completa en FP8 con encoder FP8 y VAE, **30,172 GB**; Lightning eleva a **31,022 GB**. 16 GiB de VRAM requieren offload; se planificó trabajar con 12–18 GiB de RAM global libre al empezar. [Proyecto Qwen](https://github.com/QwenLM/Qwen-Image) · [2511](https://huggingface.co/Qwen/Qwen-Image-Edit-2511) · [Conversión nativa](https://huggingface.co/Comfy-Org/Qwen-Image-Edit) |
| **Qwen-Image y 2512**, 04-08 y 31-12 de 2025, ~20B, Apache-2.0 | Generación, texto tipográfico y realismo humano en 2512. Nativo, BF16, FP8 y GGUF comunitario. El 2512 FP8 suma **30,069 GB** con encoder y VAE. Comparte 9,638 GB con Edit 2511. Requiere offload en 16 GiB. La generación de texto complejo justificaría una prueba propia. [Modelo y fechas](https://github.com/QwenLM/Qwen-Image) · [Difusión, encoder y VAE](https://huggingface.co/Comfy-Org/Qwen-Image) |
| **Qwen-Image-Layered**, 19-12-2025, ~20B, Apache-2.0 | Descompone la imagen en capas RGBA editables. BF16 o FP8 en ComfyUI; paquete FP8 de **30,172 GB** con encoder compartido y VAE específico. Se espera presión y offload similares a Qwen 20B. Su contrato de salida multicapa requiere una integración adicional. [Pesos originales](https://huggingface.co/Qwen/Qwen-Image-Layered) · [Distribución ComfyUI](https://huggingface.co/Comfy-Org/Qwen-Image-Layered_ComfyUI) |
| **Qwen-Image-2.1 / Turbo**, 20-09 y 09-10 de 2026, 7B, Qwen Research License | Uso no comercial. Generación, edición, alfa nativo, máscaras, 2K y hasta diez referencias en orientación oficial. Transformer INT8 más encoder INT8 y VAE, **17,283 GB**; con encoder W4A8, **14,244 GB**. El expansor opcional W4A8 añade 6,724 GB por tipo de tarea. Nativo en el Portable; el perfil INT8 puede intercambiar pesos/activaciones a RAM en 16 GiB. El mayor valor para Studio sería conservar transparencia o controlar por máscara. [Qwen](https://github.com/QwenLM/Qwen-Image-2.1) · [Pesos ComfyUI](https://huggingface.co/Comfy-Org/Qwen-Image-2.1) · [Guía](https://docs.comfy.org/tutorials/image/qwen/qwen-image-2-1) |
| **Qwen-Image-2.0 y 3.0**, 10-02 y 21-07 de 2026 | Las publicaciones consultadas presentan la oferta en línea y sus capacidades de texto y detalle fotográfico. Para 3.0 no se verificó un conjunto de pesos públicos con licencia y ruta en ComfyUI. [2.0](https://qwen.ai/blog?id=qwen-image-2.0) · [3.0](https://qwen.ai/blog?id=qwen-image-3.0) |
| **FLUX.1 Kontext [dev]**, 26-06-2025, 12B, pesos FLUX no comerciales | Edición de productos, diseños y texto con contexto. Nativo, BF16 o FP8. El transformer FP8 escalado ocupa 11,905 GB, más T5 XXL FP8 (~4,9 GB), CLIP-L (~0,25 GB) y VAE (~0,34 GB), alrededor de **17,4 GB** en conjunto. La RTX puede ejecutarlo por etapas con offload. El VAE coincide con el de LongCat, los encoders son adicionales. [Guía y archivos](https://docs.comfy.org/tutorials/flux/flux-1-kontext-dev) · [Modelo](https://huggingface.co/black-forest-labs/FLUX.1-Kontext-dev) |
| **FLUX.2 [klein] 9B y FLUX.2 [dev]**, 15-01-2026 y 25-11-2025, 9B y 32B, pesos FLUX no comerciales | Ambos nativos. Klein 9B NVFP4 ocupa 5,761 GB de transformer; con encoder 8B cuantizado y VAE, orden de **11–15 GB** según encoder. Comparte VAE con el 4B; puede exigir offload al subir resolución. [dev] FP8 ronda **50 GB** con encoder y VAE, con presión alta de RAM y offload en esta máquina. El 9B mejora la comparación dentro de la misma familia; los modelos elegidos añaden familias de edición distintas. [Klein](https://github.com/black-forest-labs/flux2) · [9B NVFP4](https://huggingface.co/black-forest-labs/FLUX.2-klein-9b-nvfp4) · [dev](https://huggingface.co/black-forest-labs/FLUX.2-dev) |
| **FLUX 3 Image Klein**, 15-10-2026, 5,6B, FLUX Kommunity License | Nativo, BF16, FP8 anunciado, INT8 y NVFP4. NVFP4 + encoder INT8 + VAE compatible con Studio suma **10,473 GB**; con expansor opcional W4A8 **17,197 GB**. El fabricante documenta 8 GB de VRAM con INT8; el conjunto del workflow y las referencias pueden exigir offload. Sus cajas delimitadoras, hasta diez referencias y salida de hasta 4K sí se diferencian. Los pesos requieren acceso y aceptación de términos. [Publicación](https://bfl.ai/blog/flux-3-image-klein) · [Paquete nativo](https://huggingface.co/black-forest-labs/flux-3-image-klein-comfy) |
| **FLUX 3.1 Image**, 03-12-2026 | Edición multirreferencia y por máscara. El fabricante publica modos Fast y Quality en Studio y API, con licencia separada de pesos para empresas. Queda fuera del entorno local sin servicios de pago. [Anuncio](https://bfl.ai/blog/flux-3-1/) |
| **LongCat-Image, Edit y Edit Turbo**, diciembre de 2025 y 03-02-2026 para Turbo, 6B, Apache-2.0 | Nativo. Elegido **Edit Turbo BF16**, ocho pasos, transformer de 12,541 GB, encoder FP8 compartido y VAE FLUX.1: **22,261 GB** en total, **12,877 GB** nuevos tras Qwen. La versión de generación y la edición completa son checkpoints distintos de tamaño equivalente. Esta ruta necesita offload parcial, estima 8–14 GiB de RAM libre para empezar; prioriza una edición relativamente rápida de una referencia con transformer en BF16. [Publicación](https://github.com/meituan-longcat/LongCat-Image) · [Conversión](https://huggingface.co/Comfy-Org/LongCat-Image) |
| **FireRed-Image-Edit 1.1**, 03-03-2026, ~20B, Apache-2.0 | Refuerzo de retrato, fusión y texto con estilo. Workflow del fabricante; el Q4_K_M publicado exige ComfyUI-GGUF y suma 13,066 GB de transformer, unos **22,7 GB** con encoder/VAE de Qwen si se usa una combinación compatible. FP8 y BF16 disponibles por otras rutas; offload previsto para 16 GiB. Se solapa con Qwen 2511 en varios casos. [Publicación](https://github.com/FireRedTeam/FireRed-Image-Edit) · [Paquete ComfyUI](https://huggingface.co/FireRedTeam/FireRed-Image-Edit-1.1-ComfyUI) |
| **JoyAI-Image-Edit**, 2026, distribución nativa publicada 20-07-2026, ~16B según tamaño BF16, Apache-2.0 | Control espacial de cámara, posición y rotación. El paquete nativo suma **26,751 GB en INT8** o **50,316 GB en BF16**. 16 GiB implican offload; INT8 es la variante sensata para una evaluación futura. Encoder Qwen3-VL y VAE WAN adicionales. [Proyecto](https://github.com/jd-opensource/JoyAI-Image) · [Paquete](https://huggingface.co/Comfy-Org/JoyAI-Image-Edit) |
| **Fibo 2.0 Edit Turbo**, 20-10-2026, 8B, CC BY-NC 4.0 | Máscaras, edición multirreferencia y control por JSON estructurado. Paquete ComfyUI BF16/INT8. En INT8, **13,603 GB** con encoder 4B y VAE reutilizable; BF16 ~25,665 GB. En 16 GiB, activaciones o varias referencias pueden motivar offload. La distribución comercial separada pide 32 GB de VRAM; esa cifra pertenece a su propio runtime. [Bria](https://huggingface.co/briaai/Fibo-2.0-edit-turbo) · [ComfyUI](https://huggingface.co/Comfy-Org/Fibo-2.0) |
| **MiniMax-H3-Image**, 10-11-2026, 33,1B originales, MiniMax-H3-Image Community License | Edición y generación de hasta 16 MP y 16 referencias. Nativo en el código de ComfyUI 0.48.0. El paquete ofrece BF16 podado, INT8, W4A8 y NVFP4. El conjunto NVFP4 podado más encoder NVFP4 y VAE FP16 suma **29,393 GB**. INT8 + encoder INT8 + VAE suma **49,289 GB**. Añadir el expansor de instrucciones suma otra descarga. En 16 GiB y 32 GiB, el offload agresivo y la memoria de activaciones a alta resolución hacen poco atractiva una instalación inicial. [Modelo y licencia](https://huggingface.co/MiniMaxAI/MiniMax-H3-Image) · [Paquete nativo](https://huggingface.co/Comfy-Org/MiniMax-H3-Image) |
| **SeedVR2**, 3B y 7B, edición de pesos 3B en junio de 2025, Apache-2.0 en el paquete ComfyUI | Superresolución generativa de foto y vídeo. Nativo en 0.48.0. 3B NVFP4 + VAE FP16 **2,498 GB**; 3B FP8 + VAE **3,894 GB**; 7B NVFP4 + VAE **5,261 GB**. También BF16, INT8 y MXFP8. La VRAM depende de escala, mosaico y vídeo. Posible para fotos en Blackwell; en documentos puede reconstruir detalles y letras. [Guía](https://docs.comfy.org/tutorials/utility/seedvr2) · [Pesos](https://huggingface.co/Comfy-Org/SeedVR2) |
| **Real-ESRGAN x4plus** y **HAT-S x4** | Real-ESRGAN (2021, BSD-3-Clause, ~16,7M) y HAT-S (2023, Apache-2.0, ~9,6M) ofrecen superresolución 4×. Pesos de unos 67 MB y 39 MB respectivamente, de precisión completa, con loader de upscale compatible si reconoce la arquitectura y mosaicos. VRAM muy inferior a los modelos de edición para mosaicos; requiere verificar fidelidad local frente a SwinIR. [Real-ESRGAN](https://github.com/xinntao/Real-ESRGAN) · [HAT](https://github.com/XPixelGroup/HAT) |

En las comparaciones de terceros de [Mage-Flow-Edit](https://huggingface.co/SceneWorks/Mage-Flow-Edit), las referencias publicadas en ImgEdit-Bench fueron 4,51 para Qwen 2511, 4,45 para LongCat Edit completo y 3,71 para Kontext dev. Las versiones completas y los muestreos largos de ese trabajo difieren de los perfiles Lightning y Turbo medidos aquí. [From Evaluation to Evolution](https://arxiv.org/abs/2610.41210) compara tareas de seguimiento, preservación y calidad, e incluye Qwen 2511, FireRed 1.1 y JoyAI. [Zero-Shot Vision Learners](https://arxiv.org/abs/2605.04566) cubre, entre otros, Qwen 2.1, FLUX 3 Klein, LongCat y Fibo 2 Turbo en tareas visuales específicas. No hay un resultado externo común que cubra todas las cuantizaciones, resoluciones, semillas y perfiles locales. Los modelos de restauración se evalúan en sus propias tareas y conjuntos. Los resultados de la arena pública suelen corresponder a endpoints concretos, con ajustes distintos de los pesos locales.

## Cuantizaciones

| Variante | Decisión en este equipo |
|---|---|
| BF16 y FP16 | Ambos usan dos bytes por parámetro. Qwen 2511 BF16 ocupa 40,861 GB solo en el transformer, **50,500 GB** con encoder FP8 y VAE. El offload sería persistente. LongCat permite conservar BF16 con un transformer de 12,541 GB. FP16 es relevante para decodificadores concretos; no se forzó una conversión FP16 para estos transformers. |
| FP8 mixto e INT8 | Qwen 2511 FP8 20,534 GB, INT8 ConvRot 20,499 GB para el transformer. La diferencia de espacio es marginal. Se probó FP8 con el workflow nativo del modelo. La ejecución CUDA de un grafo con pesos FP8 no verifica por sí sola el uso de Tensor Cores FP8 en todos sus operadores. |
| NVFP4 y MXFP8 | Blackwell puede acelerar estas representaciones cuando coincide la ruta del empaquetado con el kernel. El encoder Qwen2.5-VL NVFP4 de Comfy-Org ocupa 6,114 GB frente a 9,385 GB FP8. Se conservó el encoder FP8 compartido que documentan los dos workflows. Para Qwen 2511 existen empaquetados SVDQuant W4A4 FP4 de terceros, que añaden el plugin Nunchaku y requieren un wheel compatible con el Portable. FLUX 3 Klein y SeedVR2 sí tienen pesos nativos NVFP4. [Nunchaku](https://github.com/nunchux-ai/ComfyUI-nunchaku) · [Encoder Comfy-Org](https://huggingface.co/Comfy-Org/Qwen-Image/tree/main/split_files/text_encoders) |
| GGUF Q4_K_M, Q5_K_M, Q6_K | Qwen 2511 de Unsloth ocupa 12,843 / 15,396 / 17,948 GB de transformer respectivamente, o 22,481 / 25,034 / 27,586 GB con encoder FP8 y VAE. Q6 conserva más precisión y probablemente mantiene offload; Q5 queda como hipótesis si el presupuesto de memoria o la latencia requieren cambiar de empaquetado. Estas rutas necesitan ComfyUI-GGUF y sus resultados dependen del loader y de los pesos. [Pesos y tamaños](https://huggingface.co/unsloth/Qwen-Image-Edit-2511-GGUF/tree/main) · [Loader](https://github.com/city96/ComfyUI-GGUF) |

## Instalación e integración

La instalación se dirige al almacén configurado de Studio. Comprueba el espacio de la unidad antes de cada descarga, reserva 25 GiB sobre los bytes que aún faltan, reanuda archivos parciales y solo publica pesos con tamaño y SHA-256 correctos. Las revisiones, procedencias, bytes y hashes están en [visual-weights.json](../studio/workflows/visual-weights.json). El encoder común se descarga una vez. Los VAEs en uso son específicos por arquitectura; `ae.safetensors` de FLUX.1 y `flux2-vae.safetensors` de FLUX.2 son artefactos diferentes.

| Componente | Archivo | Bytes | Fuente |
|---|---|---:|---|
| Transformer de Qwen | `qwen_image_edit_2511_fp8mixed.safetensors` | 20.533.762.817 | Comfy-Org/Qwen-Image-Edit |
| Encoder compartido | `qwen_2.5_vl_7b_fp8_scaled.safetensors` | 9.384.670.680 | Comfy-Org/Qwen-Image |
| VAE de Qwen | `qwen_image_vae.safetensors` | 253.806.246 | Comfy-Org/Qwen-Image |
| Lightning | `Qwen-Image-Edit-2511-Lightning-4steps-V1.0-bf16.safetensors` | 849.608.296 | lightx2v/Qwen-Image-Edit-2511-Lightning |
| Transformer LongCat | `longcat_image_edit_turbo_bf16.safetensors` | 12.541.383.144 | Comfy-Org/LongCat-Image |
| VAE de LongCat | `ae.safetensors` | 335.304.388 | Comfy-Org/z_image_turbo |

El VAE de LongCat se obtuvo de la copia pública que enlaza la plantilla de Comfy-Org. La ruta original de FLUX.1-schnell pidió autenticación. La copia pública tiene el mismo SHA-256 y tamaño. [Plantilla LongCat](https://github.com/Comfy-Org/workflow_templates/blob/main/templates/image_longcat_image_edit.json)

```powershell
.\scripts\install-visual-model.ps1 -Model qwen-edit-2511,longcat-edit-turbo
```

En **Estudio IA**, el selector muestra la cuantización, capacidades y disponibilidad del perfil. Con ComfyUI apagado, el inventario del almacén configurado conserva el estado local de los archivos. Con ComfyUI activo, se consulta qué nombres reconoce el motor. La instalación verifica integridad; el inventario interactivo consulta presencia para evitar releer decenas de GB en cada consulta.

FLUX genera o edita; Qwen y LongCat editan. El primer archivo es la imagen principal y FLUX y Qwen admiten hasta dos referencias adicionales. Cada perfil fija sampler y parámetros. Qwen ofrece el modelo completo (40 pasos, CFG 4) y Lightning (4 pasos, CFG 1). LongCat Turbo usa ocho pasos y CFG 1. El historial conserva semillas, parámetros, pesos y hashes originales; el panel puede comparar resultados terminados seleccionados del historial. Los registros anteriores de FLUX siguen visibles y exportables. El controlador serializa las tareas GPU de Estudio IA y SwinIR, solicita descargar los modelos de su ComfyUI dedicado después de cada trabajo y mantiene la cancelación por identificador.

La primera tanda de LongCat reveló un recorte a 512 px y una desalineación a 1536 px. El nodo original codificaba el latente de referencia a 1 MP aunque el sampler tenía otro lienzo. El flujo definitivo redimensiona la imagen a las dimensiones pedidas y usa su latente a la vez como referencia y como lienzo del sampler. Si cambia la proporción respecto al original, el recorte es centrado. La tanda diagnóstica se conserva en `longcat-antes-ajuste`, fuera de las cifras finales.

## Ensayo reproducible

Las entradas son un gráfico de Pillow, el mismo motivo con un título ficticio, un personaje original dibujado para la prueba y un paisaje fotográfico sintético de la Fase 4. El benchmark puede volver a generar el paisaje con FLUX y registra los hashes de todas las entradas. Cada caso usa lote 1, sampler Euler y la semilla 41027; la repetición caliente usa 41028 para forzar muestreo. La misma semilla de cada caso se aplica en todos los modelos comparables. Los casos cubren cambio de objetos, color, estilo, iluminación, fondo, personaje, varias referencias y texto, en 512, 768, 1024 y 1536 px.

El lote usa una instancia de verificación con puertos propios, configurada en `LDS_SETTINGS_FILE`. «Frío» indica la primera inferencia tras solicitar la liberación de pesos. «Caliente» indica repetición con el motor y sus cachés en la misma tanda. El tiempo de ejecución de ComfyUI incluye cargas y codificación. El tiempo al primer paso permite distinguir la espera inicial y la primera iteración. El tiempo de pared incluye también comunicación y sondeo. El muestreo de memoria y los PNG son evidencia local en `%USERPROFILE%/AI/work/lds-phase7-verification/benchmark`.

```powershell
$evidence = "$env:USERPROFILE/AI/work/lds-phase7-verification/benchmark"
uv run --locked python -m tests.measure_visual_models --out $evidence --model flux2-klein-4b
uv run --locked python -m tests.measure_visual_models --out $evidence --photo "$evidence/entrada-foto.png" --model qwen-edit-2511 --profile lightning
uv run --locked python -m tests.measure_visual_models --out $evidence --photo "$evidence/entrada-foto.png" --model qwen-edit-2511 --only color-frio color-caliente texto referencias
uv run --locked python -m tests.measure_visual_models --out $evidence --photo "$evidence/entrada-foto.png" --model longcat-edit-turbo
```

La estimación de preservación del motivo mide el error absoluto medio RGB en escala 0–255 fuera del área solicitada. Para personajes, texto, fondo y edición fotográfica se compara el montaje visual. La evaluación cubre un conjunto pequeño de instrucciones en inglés y la fotografía de FLUX puede favorecer rasgos asociados a ese modelo. Los picos dependen del intervalo de muestreo. WDDM omite la VRAM por PID en este equipo. La VRAM reservada por PyTorch de ComfyUI excluye otros mecanismos de asignación. El intercambio a CPU se infiere también por el tamaño de los pesos y las fases de carga.

## Mediciones CUDA

Las 33 inferencias de la matriz terminaron con las dimensiones pedidas. La tabla muestra segundos de pared. El guion indica un caso fuera de la tanda abreviada del perfil completo. LongCat ejecutó nueve casos porque el workflow admite una sola referencia.

| Caso y resolución (px) | FLUX.2 Klein FP8 | Qwen Lightning | Qwen completo | LongCat Turbo BF16 |
|---|---:|---:|---:|---:|
| Color frío · 512 | 25,69 | 26,94 | 228,95 | 39,27 |
| Color caliente · 512 | 1,55 | 19,06 | 222,44 | 17,23 |
| Objeto · 1024 | 6,59 | 25,84 | — | 30,27 |
| Estilo · 1024 | 6,83 | 26,05 | — | 30,56 |
| Iluminación · 768 | 3,83 | 21,49 | — | 21,72 |
| Fondo · 1024 | 6,88 | 25,86 | — | 30,42 |
| Personaje · 1024 | 6,66 | 25,91 | — | 30,38 |
| Dos referencias · 768 | 5,80 | 33,86 | 499,06 | Una referencia |
| Texto · 1024 | 6,64 | 25,91 | 366,14 | 30,41 |
| Color · 1536 | 12,48 | 41,17 | — | 65,83 |

| Perfil | Casos | Frío hasta sampler · primer paso (s) | Pico RAM de ComfyUI (MiB) | Pico VRAM global (MiB) | Mínimo RAM libre global (MiB) | VRAM global antes → después de liberar (MiB) |
|---|---:|---:|---:|---:|---:|---:|
| FLUX.2 Klein FP8 | 10 | 21,78 · 24,20 | 2.825 | 10.881 | 13.273 | 9.319 → 1.533 |
| Qwen 2511 Lightning | 10 | 6,98 · 17,63 | 11.560 | 15.696 | 3.950 | 10.929 → 1.233 |
| Qwen 2511 completo | 4 | 6,31 · 17,83 | 10.532 | 15.746 | 4.977 | 13.035 → 1.131 |
| LongCat Turbo BF16 | 9 | 28,41 · 33,28 | 3.682 | 15.931 | 13.848 | 10.205 → 413 |

Qwen FP8 requiere intercambio de pesos con RAM aun en el perfil Lightning. El peso de la variante completa y Lightning es el mismo; Lightning añade el adaptador y reduce pasos y CFG. El costo del perfil completo se concentró en el muestreo. LongCat usó menos RAM del proceso que Qwen y llegó al pico global de VRAM más alto de la matriz. Los JSON incluyen ejecución del motor, duración de pared, muestras y estado de cada caso. Las primeras tandas coincidieron en parte con las descargas de Studio y el equipo mantuvo sus cargas externas. Las cifras reflejan este entorno y sus cachés.

## Comparación visual

- **FLUX** cambió el motivo y el título «ORBITA AZUL», conservó la colocación de los tres cuadrados y mantuvo un encuadre más fiel en la escena iluminada. Fue el que produjo el cambio de color más localizado de los dos perfiles de cuatro pasos. Su linograbado modificó bastante la paleta. En el caso de fondo añadió un pico pequeño junto al original.
- **Qwen Lightning** conservó los colores del motivo al aplicar el linograbado, dibujó dos picos claramente separados, mantuvo la cara, el sombrero y la bufanda del personaje y transcribió «ORBITA AZUL». En iluminación desplazó y amplió la cabaña. El cambio de color desplazó algo el marco y dio un MAE fuera del área objetivo de 17,19 / 15,61 / 11,88 a 512 frío, 512 caliente y 1536 px. FLUX obtuvo 5,65 / 8,90 / 5,49 respectivamente.
- **Qwen completo** redujo el MAE de los dos cambios de color a 7,95 y 2,73. Conservó la estructura del cartel y escribió exactamente «ORBITA AZUL». En la composición mantuvo el rostro y los accesorios del personaje y dejó la cabaña visible. Lightning también cumplió esos requisitos en las dos muestras y tardó mucho menos. La ventaja del perfil completo se observó en la preservación del motivo con estas semillas.
- **LongCat Turbo** conservó la colocación del motivo a 512 px, escribió «ORBITA AZUL» y añadió dos picos bien diferenciados manteniendo la cabaña y el bosque. En la escena cálida mantuvo el encuadre, con una sombra azul menos marcada que en FLUX. El linograbado añadió tramas fuertes conservando la paleta. A 1536 px duplicó el marco. El MAE fuera del área objetivo fue 5,36 / 4,14 / 28,48. Su mejor rango práctico en esta tanda fue 512–1024 px.

## SwinIR y arbitraje de GPU

SwinIR-M color JPEG30 completó un trabajo real de 1024 × 1024 sobre el paisaje sintético degradado. El motor y su guardado tardaron **17,203 s**; el flujo de la API con comprobación OCR, **30,932 s**. Pico del proceso **1.400,27 MiB** de RAM, **2.054,47 MiB** asignados y **4.070 MiB** reservados por el asignador CUDA. Mosaico de 378 px. Al presentar una generación de FLUX mientras SwinIR tenía reservada la GPU, Studio devolvió **HTTP 409**. La VRAM global pasó de 1.601 a 1.546 MiB en las muestras de reposo antes y después. Los casos con OOM simulado confirman error visible, liberación y posterior envío de un trabajo. Los artefactos `swinir-real.json` y `swinir-real.png` quedan en la raíz de verificación.

## Verificación y estado local

Pasaron **105 pruebas pytest**, incluidas las 98 de partida. La suite cubre validación de modelo, perfil y referencias, inventario con archivos ausentes, arranque con un modelo distinto de FLUX, cambio de modelo, errores, cancelación, procedencia y liberación de recursos. Pasaron `uv sync --locked`, Ruff, la comprobación de formato, `npm ci`, TypeScript, la compilación Vite y `git diff --check`.

Chrome **159.0.8154.59** en producción con FastAPI real verificó el selector, los límites de referencias, los tres modelos, la comparación de resultados, la cancelación de Qwen en ejecución y la recuperación con FLUX. El PNG de FLUX se repitió byte a byte con la misma imagen, instrucción y semilla. Con ComfyUI detenido se verificaron el inventario local y la integridad del PDF sintético. En desarrollo con Vite y FastAPI se repitieron los recorridos de PDF, OCR, DOCX, imágenes, composición y exportaciones. Las pruebas de navegador vigilaron errores de página y solicitudes fuera del origen.

La auditoría local revisó nombres sensibles, firmas habituales de credenciales, extensiones de pesos y directorios generados. Los pesos, datos sintéticos, PNG y métricas se guardaron fuera de Git. La referencia de Fase 6 quedó en `b123e60`. Los cambios de Fase 7 quedaron en el árbol de trabajo de `main` y todo el historial permanece local.

## Modelos que conviene mantener

- **FLUX.2 Klein FP8** como opción habitual de generación y edición rápida. En este conjunto fue especialmente sólido en cambios localizados de color y mantuvo un consumo claramente menor.
- **Qwen 2511 Lightning** para cambios de estilo, instrucciones complejas y composición con varias referencias. **Qwen completo** queda como segundo perfil cuando la preservación del motivo justifique minutos adicionales. En estos casos su texto y composición se parecieron a los de Lightning. Su preservación del marco mejoró frente a Lightning en ambas semillas del recolor. La mejora frente a FLUX se observó en una de ellas.
- **LongCat Turbo BF16** para edición de una referencia hasta 1024 px, especialmente cambios de fondo o estilo con RAM limitada. El montaje muestra la pérdida de fidelidad del marco a 1536 px.
- **SwinIR y OpenCV** para el flujo de restauración documental, sujetos a las comprobaciones de OCR ya existentes.

Los dos modelos elegidos quedaron instalados. Las alternativas quedan en el informe como trabajo posible. Qwen 2.1 aporta máscaras y transparencia, FLUX 3 Klein aporta cajas y más referencias, y SeedVR2 3B NVFP4 aporta superresolución creativa. Sus pesos, términos y condiciones de ejecución se evaluarán según el objetivo de una fase posterior. La matriz, los hashes y el instalador quedan listos para reutilizarse cuando se autorice la Fase 8.
