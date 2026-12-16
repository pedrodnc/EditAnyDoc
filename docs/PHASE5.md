# Fase 5 · DOCX, imágenes y composición PDF

## Arquitectura

FastAPI conserva cada original bajo UUID y SHA-256. Los PDF anteriores conservan sus rutas y metadatos. Los nuevos originales quedan en `artifacts/docx` y `artifacts/image`. Las copias nuevas y sus registros de procedencia se publican de forma atómica en `artifacts/exports`. El catálogo **Archivos → Exportaciones** muestra las 100 descargas locales más recientes. Incluye los PDF del editor y las nuevas descargas de Restauración visual y Estudio IA. El catálogo permanece al reiniciar Studio. Los ajustes DOCX, los ajustes de imagen y la lista de composición pertenecen a la sesión de interfaz.

| Ruta | Función |
|---|---|
| `POST /api/artifacts/docx`, `GET /api/artifacts/docx/{id}` | Importación e inspector estructural. |
| `POST /api/artifacts/docx/{id}/exports` | Copia DOCX con los cambios de texto solicitados. |
| `POST /api/artifacts/image` | Importación por formato real, dimensiones orientadas y transparencia. |
| `POST /api/artifacts/image/{id}/preview`, `POST /api/artifacts/image/{id}/exports` | Vista PNG y copia en el formato solicitado. |
| `POST /api/artifacts/assemble` | Composición ordenada de páginas PDF, imágenes y restauraciones verificadas. |
| `GET /api/artifacts/exports`, `GET /api/artifacts/exports/{id}` | Catálogo y descargas de copias nuevas. |
| `GET /api/resources` | Estado de motores y telemetría local global y por proceso. |

Las escrituras reutilizan la cabecera de solicitud local. El lector de imágenes se comparte con los motores existentes. El módulo **Imágenes** puede entregar el UUID del original a Restauración visual o Estudio IA. Las operaciones de imagen deterministas se previsualizan y exportan desde **Imágenes**. Los controles de OCR y revisión visual se mantienen en el circuito de restauración. Los workflows generativos producen su propio tipo de derivado.

## DOCX y fidelidad

`python-docx` 1.2.0 y `lxml` 6.2.1 inspeccionan paquetes DOCX estándar en su orden de lectura, con párrafos, tablas de primer nivel, estilos, formato directo de fragmentos, recuento de secciones e imágenes. La vista es estructural. Escribir un lector OOXML completo añadiría lógica de estilos y relaciones ya resuelta por python-docx. Los cambios se aplican al XML del fragmento y la copia reutiliza directamente las demás partes del ZIP. El editor sustituye texto simple del cuerpo del documento y conserva las propiedades del fragmento. El exportador cambia únicamente la parte XML principal y registra el SHA-256 de origen en el catálogo local. Las demás partes conservan sus bytes descomprimidos, incluidos encabezados, pies, estilos e imágenes. La compresión del ZIP puede cambiar.

La detección informa de funciones con soporte parcial, como listas, campos, notas, hipervínculos, tablas anidadas, ecuaciones, comentarios y control de cambios. Algunas estructuras y la protección de Word bloquean la edición. Se rechazan paquetes cifrados, firmados, con macros, objetos activos o contenido vinculado distinto de hipervínculos. Se limita el tamaño de las partes XML y del paquete descomprimido. En las tablas con fusiones la vista presenta las celdas almacenadas. La maquetación, los encabezados, las imágenes y la tipografía efectiva se revisan en Word. Una sustitución más larga puede desplazar contenido o cambiar la paginación.

Se comprobó la presencia de Word de escritorio 16.0.20625.20174 por ejecutable y registro de Windows. Word es el motor disponible para revisar una copia en una sesión interactiva. El servidor usa vista estructural. La automatización de Office en procesos desatendidos puede bloquearse y Microsoft desaconseja esa integración. LibreOffice sería otro renderizador de escritorio, con posibles diferencias de compatibilidad. Un renderizador OOXML propio daría control de la vista, con el coste de reproducir el diseño de Word. No se instaló un conversor adicional. [API de texto de python-docx](https://python-docx.readthedocs.io/en/stable/api/text.html) · [Consideraciones de Microsoft para automatización de Office](https://learn.microsoft.com/en-us/office/client-developer/integration/considerations-unattended-automation-office-microsoft-365-for-unattended-rpa)

## Imágenes y páginas

Pillow 13.0.0 admite en este Windows PNG, JPEG, WebP y TIFF de un fotograma o página, hasta 50 MiB, 24 MP y 8192 px por lado. Orienta EXIF al decodificar. Redacción y recorte reciben regiones en el original orientado. La máscara opaca sustituye los píxeles antes del recorte, giro, escalado y ajustes. Los giros disponibles son 90°, 180° y 270° en sentido horario. La copia contiene píxeles nuevos sin EXIF de origen. PNG, WebP y TIFF admiten alfa; JPEG se compone sobre blanco cuando se conserva la opción de transparencia. El registro local conserva operación, formato y hashes. Los motores de IA reciben RGB orientado. Los TIFF multipágina y las imágenes animadas se rechazan.

**Componer PDF** permite combinar originales PDF, sus copias del editor, imágenes originales o editadas y restauraciones aprobadas. Quitar páginas permite extraer una sola página o un subconjunto. Los metadatos PDF registran el tipo de fuente, SHA-256 y número de página. El catálogo conserva el orden. Las páginas PDF conservan rotación y contenido de página. Se consolidan anotaciones y formularios visibles y se omiten enlaces, acciones y propiedades del documento origen. Las firmas no conservan validez en el PDF compuesto. La inserción de imágenes compone alfa sobre blanco. El PDF admite hasta 250 páginas, 60 MP de fuentes rasterizadas distintas y 100 MiB de salida. Las restauraciones se incorporan como PNG con procedencia y deben seguir disponibles en la sesión del motor con coincidencia OCR y revisión visual.

## GPU y cargas externas

`GpuCoordinator` reserva mutuamente ComfyUI y el worker CUDA de SwinIR en la instancia de FastAPI. OpenCV, el OCR CPU, la inspección y las exportaciones documentales funcionan de forma independiente. La reserva de SwinIR termina después de que sale el worker de inferencia, antes del OCR. La cancelación actúa sobre el árbol del worker generado por Studio. Estudio IA cancela por ID del trabajo. Al terminar un trabajo propio, solicita descargar los modelos de la instancia dedicada si su cola está vacía. La API de ComfyUI acusa recibo de esa solicitud de forma asíncrona. Si el trabajo remoto sigue activo, el control de cola impide iniciar otro trabajo incompatible.

El adaptador de producción verifica PID, hora de inicio, ejecutable del Portable y socket de escucha en loopback con el registro del script de Studio. Una instancia no registrada queda fuera de las operaciones. La admisión con una sola GPU usa pisos orientativos de 3.072 MiB libres para SwinIR y 4.096 MiB para ComfyUI. Los umbrales evitan intentos bajo presión evidente. Una lectura favorable admite el intento y la inferencia aún puede fallar por memoria. Si el controlador omite los contadores o hay varias GPU, se mantiene la exclusión mutua y la aplicación muestra la telemetría disponible.

`nvidia-smi` aporta VRAM global y PID de cómputo. `psutil` 7.2.2 aporta memoria del sistema, conjunto de trabajo por PID y comprobación de identidad del servicio. Los PID ajenos observados se muestran como externos. El desglose de VRAM puede aparecer vacío con WDDM. La contabilización global abarca más que esa lista de PID. Studio consulta a los procesos ajenos de forma pasiva.

## Continuidad

El empaquetado y una nueva ronda de rendimiento quedan pendientes de autorización posterior. La fase posterior puede reutilizar los fixtures, los scripts de verificación, el inventario de versiones y el registro de procedencia. Una medición controlada deberá registrar carga global y por PID antes, durante y después, distinguir arranque frío de ejecución en caliente y registrar explícitamente los contadores que WDDM no reporte.
