# Fase 8 · Editor documental avanzado

## Alcance y punto de partida

La prioridad del proyecto es componer, revisar y exportar documentos propios en local. La Fase 8 se concentra en el editor de plantillas PDF de página fija y en la revisión OCR de PDF e imágenes. DOCX conserva su recorrido de Fase 5. Estudio IA y Restauración visual tienen accesos independientes.

La referencia de partida es **a02b348**, sobre **b123e60**. Antes del commit local se ejecutaron las 105 pruebas originales, Ruff, su comprobación de formato, TypeScript y Vite. La revisión de Git incluyó el índice, el historial, los archivos sin seguimiento, las exclusiones de pesos, originales, datos de trabajo, dependencias y compilación, y una búsqueda por patrones habituales de claves. El único archivo rastreado con nombre de entorno es `.env.example`. Los JSON de modelos son manifiestos y workflows. Chrome 159 reprodujo los recorridos de Fases 2 y 5 sobre FastAPI de producción con el almacenamiento de prueba aislado.

## Auditoría funcional de la referencia

Se importó un PDF control de cinco páginas con una página nativa, una imagen escaneada, la misma imagen con dos líneas invisibles PDF, texto vectorial superpuesto a una imagen, y una página escaneada en inglés. Se solicitaron inspecciones y previsualizaciones reales, se ejecutó PaddleOCR en CPU y se contrastó el SHA-256 del original. Se completaron además en Chrome la edición DOCX, los ajustes de imagen y la exportación de una composición sintética.

| Tipo | Observación en Fase 7 | Resultado de Fase 8 |
|---|---|---|
| PDF nativo | Extraía bloques, texto, recuento de líneas y propiedades de fuente. Se seleccionaba el bloque extenso o un rectángulo. | Selección explícita de líneas de un bloque y copia del texto de página. Edición y exportación deterministas por región. El párrafo del PDF sigue siendo una agrupación geométrica. |
| Escaneado solo imagen | Visor, anotaciones, exportación limpia y OCR en CPU a petición. La edición de texto sobre el raster devolvía 422. | OCR por página o intervalo, palabras, confianza, revisión, copia y TXT. Los píxeles de la imagen conservan el contenido escaneado. |
| Escaneado con capa OCR | Se etiquetaba como mixto. La capa era extraíble y la comparación OCR coincidió en las dos líneas control. Editar el bloque sobre el raster devolvía 422. | Etiqueta propia cuando una imagen dominante acompaña texto invisible. Se puede inspeccionar la capa y contrastarla con un reconocimiento de los píxeles. El TXT conserva las correcciones manuales. |
| PDF mixto | Mostraba bloques vectoriales e imágenes juntos. El control de texto superpuesto al raster devolvía 422. | Se pueden editar las regiones de texto que quedan fuera de imágenes y otros objetos protegidos, comprobado con un caso mixto nuevo. |
| DOCX | Vista de párrafos, runs, estilos y tablas. Edición acotada de fragmentos simples del cuerpo. Copia separada. | El recorrido y la preservación de tablas, encabezados, pies, estilos e imágenes siguen cubiertos. La vista estructural carece de paginación Word y herramientas de maquetación avanzada. |
| Imagen con texto | Archivos permitía ajustes visuales y Restauración comparaba el OCR de dos rasterizados. El OCR de transcripción estaba limitado al circuito PDF. | OCR sobre el original de PNG, JPEG, WebP o TIFF admitido por Archivos, con revisión local, copia y TXT. Al volver a Imágenes se recupera el último original y su revisión. Las coordenadas de palabras están en el resultado. La selección de palabras sobre el visor está disponible en PDF. |

### Carencias en orden de prioridad

1. **Previsualización tardía y composición incompleta.** Solo se veía el bloque guardado mediante la comparación manual. Se verificaron izquierda, centro y derecha, interlineado, sangría y espaciado. La justificación devolvió HTTP 422 y la prueba que combinaba el euro y la flecha se rechazó al verificar la extracción. El borrador persistía en el navegador, pero cambiar de página reiniciaba el texto que aún se estaba redactando.
2. **Lectura OCR poco navegable.** El motor ya daba polígonos y confianza por línea, contraste con PDF, correcciones persistentes y caché por idioma. Faltaban palabras, agrupación, acceso en lote y salida TXT. La etiqueta de PDF mixto era la misma para la capa invisible y el texto visible sobre imagen.
3. **Selección y tipografía acotadas.** El inspector mostraba los estilos extraídos del PDF, pero solo se podía seleccionar el bloque agregado o una región. Se editaba con Helvetica, Times y Courier, sin variantes ni alternativas locales.
4. **Trabajo avanzado por formato.** La recomposición semántica y las columnas complejas, la corrección del raster de un escaneado, la maquetación nativa DOCX y la expansión segura a espacios compartidos requieren decisiones específicas por formato. La auditoría confirma que agrupar todo bajo un motor visual perdería las garantías de texto y de geometría del PDF.

## Antes y después en el editor

| Operación | Fase 7 | Fase 8 |
|---|---|---|
| Selección | Bloque extraído o rectángulo | Bloque, línea extraída o rectángulo ajustable con sus cuatro bordes. |
| Párrafos | Cada salto manual abría un párrafo | En borradores nuevos, un salto conserva la línea y una línea vacía inicia párrafo. El formato anterior conserva su interpretación. |
| Propiedades | Tamaño, color, interlineado, sangría inicial y separación | Se añaden negrita, cursiva y justificación de líneas ajustadas. La última línea y los saltos manuales conservan la alineación inicial. El ajuste divide por espacios. Una palabra indivisible demasiado ancha genera un aviso. |
| Tipografía | Tres familias PDF básicas | Tres familias PDF con cuatro variantes y un inventario acotado de cinco familias Windows con variantes según instalación y derechos de incrustación. |
| Previsualización | Comparación de cambios guardados | Composición en el visor tras una pausa de 280 ms. La página recibe el mismo compositor y comprobación de texto y píxeles de la exportación. La comparación manual comprueba todas las páginas y muestra original y copia. |
| Historial y borrador | Historial de 30 operaciones guardadas | Se conserva el historial y también el bloque en curso al navegar o recargar. La exportación pide cerrar o guardar las ediciones pendientes. |
| Interfaz | Restauración dentro del inspector | Visor central, herramientas de texto primero y acceso directo a propiedades, OCR, historial y exportación. Restauración visual y Estudio IA en módulos independientes. |

**Atajos.** Ctrl+Intro guarda desde el campo de texto. Ctrl+Z deshace y Ctrl+Y o Ctrl+Mayús+Z rehace en el visor. Dentro de un campo editable se conservan los atajos del navegador. Alt+Re Pág y Alt+Av Pág cambian de página desde el visor.

## Tipografía, OCR y maquetación

- El inventario Windows evalúa las caras TrueType de Arial, Times New Roman, Georgia, Courier New y Calibri del directorio de fuentes del sistema. Comprueba los permisos de incrustación del campo OpenType `fsType`. Solo usa caras presentes, con contornos y con permiso de incrustación editable o instalable. Una cara Windows usada se incrusta completa en el PDF, sujeto a sus derechos. La aplicación no empaqueta, sirve ni descarga archivos de fuentes. La muestra del inspector usa la familia local o el equivalente CSS. El visor usa el raster de la composición exacta. [Microsoft Learn, redistribución e incrustación de fuentes](https://learn.microsoft.com/en-us/typography/fonts/font-faq)
- Una fuente incrustada o subconjunto del original informa sobre sus fragmentos PDF. La familia, licencia y repertorio del subconjunto pueden ser insuficientes para componer texto nuevo, por lo que la edición pide una fuente disponible. El OCR deduce texto a partir de píxeles. Sus resultados carecen de propiedades verificadas de familia, tamaño o peso.
- PyMuPDF recompone en coordenadas PDF y comprueba la extracción de cada bloque y los píxeles exteriores. Windows puede mapear un mismo glifo a espacio normal e inseparable. La salida fija la asignación del espacio normal para preservar la copia literal. Si faltan glifos o falla la verificación literal, el editor informa y bloquea la exportación. La vista directa valida la página activa y la exportación valida el documento completo.
- PaddleOCR sigue en CPU con PP-OCRv5 Mobile y pesos locales. La organización por bloques agrupa las líneas consecutivas por la separación vertical y el solape horizontal en el orden que entrega Paddle. Las palabras unen las cajas de fragmentos cuando sus caracteres coinciden con la línea reconocida. Si el motor no devuelve fragmentos compatibles, se conserva la línea sin inventar sus palabras. El intervalo procesa hasta 25 páginas desde la actual, utiliza la caché por página y conserva resultados parciales al detenerlo. Los TXT usan las revisiones guardadas y UTF-8.
- La confianza es por línea. Se señalan valores inferiores al 85 %, caracteres de sustitución y tramos distintos respecto al texto extraíble del PDF. El umbral es una señal de revisión. La coincidencia entre OCR y capa extraíble deja pendiente el cotejo visual. La revisión manual cambia el borrador y su TXT. El raster escaneado y su capa PDF original se conservan.
- Los rectángulos que coinciden con imágenes, enlaces, widgets o anotaciones existentes siguen protegidos. Se pueden componer textos en regiones libres, incluidos márgenes de una página mixta. El inspector identifica bloques y líneas que contienen texto invisible. Los gráficos vectoriales conservan sus objetos y se comparan los píxeles fuera de las regiones solicitadas. Una plantilla de geometría fija puede requerir ampliar el rectángulo para alojar el texto. Quedan fuera el reflujo entre columnas o páginas, la escritura bidireccional y la composición de escrituras complejas. Las tildes españolas se aceptan como caracteres precompuestos.

## Verificación reproducible

Los fixtures de `tests/fixtures_phase8.py` se generan en memoria. Combinan PDF nativo, escaneos a 96, 144 y 240 dpi, una capa invisible, una página mixta, tabla, pie, encabezado, fondo vectorial y una lámina PNG. Las pruebas incluyen párrafos largos y cortos, saltos, sangrías, símbolos, variantes, límites de fuente, desbordamientos, integridad, coincidencia de PNG entre vista y copia y caché. Los fixtures anteriores aportan PDF rotados y DOCX con tablas y encabezados y pies en sus propias partes.

Con FastAPI de producción en loopback y el OCR opcional instalado, ejecuta desde la raíz.

```powershell
uv run --locked pytest -q
uv run --locked ruff check .
uv run --locked ruff format --check .
npm.cmd --prefix frontend run typecheck
npm.cmd --prefix frontend run build
$env:LDS_URL = 'http://127.0.0.1:8000'
node tests/browser_phase8.cjs
uv run --locked python -m tests.measure_phase8 --url $env:LDS_URL --out "$env:TEMP/lds-phase8-mediciones.json"
```

El programa de mediciones registra CER y WER literales, confianza, palabras, tiempo de pared, inferencia, caché y RAM pico del worker OCR, más las medianas de siete vistas en directo y comparaciones completas y tres exportaciones. `LDS_PLAYWRIGHT_MODULE` y `LDS_BROWSER_EVIDENCE` permiten usar el Playwright local y guardar capturas fuera del repositorio.

## Resultados en Windows

Pasaron **123 pruebas pytest**, incluidas las **105** de referencia. También pasaron Ruff, la comprobación de formato, TypeScript y Vite. Los dos lockfiles se conservaron. Se verificaron las cuatro variantes de las cinco familias Windows disponibles y de las tres familias PDF con una frase sintética que incluía tildes, diéresis, eñe, euro, viñeta e interrogación invertida.

Los seis pesos locales del manifiesto de Fase 7 coincidieron en tamaño con la referencia. La comprobación de ejecución reutilizó los pesos instalados y la auditoría de Git mantuvo fuera de seguimiento los modelos y los datos generados.

Chrome **159.0.8154.59** con FastAPI real verificó la región editable, edición multilínea con Arial negrita cursiva y justificación, desbordamiento, selección de una línea extraída, historial con teclado, recuperación al navegar y recargar, exportación y coincidencia byte a byte del PNG del visor con la página exportada rasterizada a igual resolución. La comprobación preservó el SHA-256 del original, la tabla, el encabezado, el pie y los gráficos fuera del rectángulo. Se revisaron las capturas del editor y OCR. En OCR se comprobó el lote de dos páginas, selección de palabra, corrección, portapapeles, TXT UTF-8 y recuperación del OCR de una imagen al recargar.

Se repitieron los recorridos anteriores de DOCX, imágenes, composición, exportaciones, OCR ES/EN y restauración en Chrome. Estudio IA ejecutó FLUX.2 Klein, Qwen-Image-Edit 2511 Lightning y LongCat-Image-Edit Turbo con sus pesos instalados. Pasaron comparación, cancelación de Qwen y recuperación con FLUX, cuyo PNG volvió a coincidir con la misma semilla e imagen de entrada. Restauración verificó OpenCV y SwinIR, cancelación, PNG con procedencia y bloqueo por diferencias OCR. Los recorridos documentales funcionaron con ComfyUI detenido. Las verificaciones de navegador bloquearon solicitudes fuera de loopback y terminaron sin errores de JavaScript.

| Muestra OCR | dpi | Palabras | Primera lectura (s) | Caché (ms) | RAM pico del worker (MiB) |
|---|---:|---:|---:|---:|---:|
| PDF escaneado, español | 96 | 8 | 7,571 | 30,1 | 1290,7 |
| PDF con capa invisible, español | 240 | 8 | 7,687 | 22,7 | 1290,7 |
| PDF escaneado, inglés | 144 | 5 | 7,298 | 9,6 | 1290,0 |
| PNG original, inglés | 144 | 5 | 5,064 | 28,3 | 584,6 |

Ocho líneas de control produjeron coincidencia literal en español e inglés, con **CER y WER del 0 %** en estas cuatro muestras limpias. La capa invisible coincidió en dos de dos líneas. Los rangos y resultados corresponden a este conjunto sintético. Se conserva el programa reproducible para evaluar escaneos degradados o estructuras más complejas en la siguiente fase.

En un PDF mixto de cinco páginas y 60120 bytes, la mediana HTTP local fue de **71,3 ms** para validar y rasterizar la página activa, **272,7 ms** para la comparación completa y **245,4 ms** para exportar. La vista automática añade la pausa de edición de 280 ms. Las siete parejas de PNG de vista directa y comparación completa fueron idénticas. Las cifras de OCR incluyen arranque del worker, inferencia y tiempo de API. La medición no extrapola tiempos a documentos largos. La evidencia se guardó en una carpeta local fuera del repositorio.

## Pendiente para Fase 9

- Medir orden de lectura, columnas, tablas, notas, páginas giradas o degradadas y errores que conservan alta confianza.
- Refinar las señales de caracteres dudosos con referencias sintéticas y medir qué casos requieren revisión manual.
- Mejorar desbordamientos difíciles, palabras largas, preservación tipográfica y selección de variantes adicionales según el corpus.
- Evaluar estrategias de plantilla escaneada que conserven la estructura y el fondo. El OCR de esta fase permite revisar texto sin modificar los píxeles visibles.

La maquetación DOCX y los cambios estructurales entre páginas se programan para la Fase 10. El trabajo de Fase 9 permanece pendiente de autorización.
