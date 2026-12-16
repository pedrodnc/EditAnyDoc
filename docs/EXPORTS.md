# Política de exportación limpia

Studio está destinado a material propio. La importación clasifica las páginas PDF por sus características técnicas para orientar el uso del visor y el OCR. El tipo de página, la apariencia, los logotipos, los metadatos de origen, la transcripción y los resultados de IA no determinan autoría ni emisión. Los campos históricos de autorización se aceptan por compatibilidad de API y carecen de efectos en las operaciones.

`studio/export_policy.py` centraliza los nombres de descarga y la escritura de procedencia en PDF y PNG. El catálogo conserva la procedencia de las exportaciones nuevas de Archivos, Restauración visual y Estudio IA. Las copias del editor PDF se incluyen en el catálogo por su identificador de exportación y conservan la procedencia en el propio PDF.

| Flujo | Contenido que se exporta | Procedencia |
|---|---|---|
| PDF del editor | Los cambios solicitados y las anotaciones del borrador. Una exportación sin operaciones mantiene los píxeles de la página escaneada. | Los metadatos registran el SHA-256 de origen y las páginas de las operaciones. |
| DOCX | Cambios de fragmentos simples del cuerpo. Se conservan las demás partes del paquete. | El catálogo guarda el SHA-256 de origen, el de salida y los cambios. |
| Imágenes y conversiones | El raster procesado en el tamaño y formato resultantes. | El catálogo conserva hashes, operaciones y formato. |
| Composición | Las páginas y los rasterizados seleccionados, en su orden. | Los metadatos PDF y el catálogo registran las fuentes, hashes y números de página. |
| Restauración visual | Los píxeles de la restauración que pasó la comparación OCR y la revisión visual. | El PNG conserva la procedencia iTXt e incorpora los hashes del original y del resultado verificado. |
| Estudio IA | Los píxeles de la salida generada o editada. | El PNG conserva la procedencia iTXt del trabajo, el workflow, los parámetros y los hashes correspondientes. |

La exportación conserva UUID independientes y comprueba la integridad del original. Se mantienen los diagnósticos de fuente y desbordamiento, la comparación de regiones, el OCR y los controles técnicos de formatos y estructuras. Por ejemplo, el editor de bloques PDF sigue protegiendo las imágenes de escaneo y otros elementos con los que se solapa un bloque. Puede anotarse una página escaneada, restaurarla o exportarla directamente.

La política rige los archivos creados a partir de este cambio. Las marcas que ya forman parte del contenido de un original o de una copia antigua se conservan cuando ese contenido se vuelve a usar en una composición. Para obtener una nueva exportación limpia a partir de un documento anterior, se puede partir de su original preservado.
