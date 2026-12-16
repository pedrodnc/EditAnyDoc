# Seguimiento de la Fase 9

La [hoja de ruta](../ROADMAP.md) contiene el alcance y los criterios de aceptación completos. Actualiza este registro al terminar cada sesión y enlaza las verificaciones reproducibles y sus evidencias.

| Sesión | Entrega | Estado |
|---|---|---|
| 9A | Arquitectura, OCR avanzado y edición interactiva | Implementada y verificada con escaneos sintéticos |
| 9B | Eliminación de texto, reconstrucción del fondo y tipografía | Vista del editor implementada y verificada con escaneos sintéticos |
| 9C | Maquetación, inserción, reconstrucción y exportación PDF | Implementada en Documentos y verificada con copias descargadas de PDF sintéticos |
| 9D | Integración final, UX, verificaciones y correcciones | Recorrido guiado verificado sobre la carta de aceptación. Matriz general pendiente. |
| 9.4 | Ejecución independiente de pruebas automatizadas y regresión | Pendiente |

## 9D · Usabilidad de Documentos en Windows

Documentos consulta el OCR al abrir un escaneo y propone «Reconocer texto» si hace falta. El modo «Seleccionar párrafo» permite hacer clic en un párrafo o arrastrar sobre varios. La selección queda delimitada sobre el papel y mantiene «Borrar» y «Reemplazar» junto al contorno. «Buscar texto» abre la búsqueda de coincidencias de la página y «Marcar zona» permite delimitar un área cuando falla el OCR. Esc y los controles visibles permiten salir de los modos de selección.

El formulario de edición se muestra encima del visor, fuera del papel. «Añadir texto» abre un campo visible y enfocado al pulsar en un hueco. En IA local, la instrucción y el literal se revisan antes de ejecutar. La propuesta lleva un estado y borde propios hasta «Aplicar cambio». «Deshacer», «Rehacer» y «Exportar copia» están en el inspector fijo. Junto a la exportación se indican las ediciones pendientes que hay que aplicar o cancelar. «Cómo editar» abre recetas en un diálogo que conserva la selección y el borrador. Las pistas de botones aparecen con ratón o teclado en la barra inferior y se cierran con Esc.

Los cambios se concentran en [App.tsx](../frontend/src/App.tsx), [DirectTextLayer.tsx](../frontend/src/DirectTextLayer.tsx), [AreaEditPanel.tsx](../frontend/src/AreaEditPanel.tsx), [EditGuide.tsx](../frontend/src/EditGuide.tsx), [HintButton.tsx](../frontend/src/HintButton.tsx), el estado de [useDirectOcr.ts](../frontend/src/useDirectOcr.ts) y los estilos. Las zonas de selección múltiple reutilizan el orden de lectura, la agrupación de párrafos y las coordenadas normalizadas del OCR. El esquema del borrador, los contratos HTTP y los motores se reutilizan sin migración ni dependencias nuevas. Se corrigió un defecto reproducido al pulsar «Cancelar marcado»: el evento de un control en un portal React llegaba al capturador de puntero del papel. La regresión comprueba que pulsar el botón sale del marcado.

### Verificación de la interfaz

| Recorrido en Chrome 159 | Controles y resultado |
|---|---|
| Borrado y recuperación | Desde el original, «Reconocer texto», «Seleccionar párrafo», clic en el cuerpo, «Borrar» y «Deshacer». El contorno delimitó un párrafo. Se repitió arrastrando sobre dos párrafos y se revisó el contorno conjunto antes de pulsar Esc. |
| Búsqueda y reemplazo | «Buscar texto», «Buscar», coincidencia, «Seleccionar párrafo» y «Reemplazar». Abrir y cerrar «Cómo editar» conservó el contorno y el literal aún sin aplicar. «Previsualizar cambio» y «Aplicar cambio» compusieron dos líneas sin incidencias ni ajuste manual. |
| Inserción | «Añadir texto» y clic en un hueco. El campo «Texto nuevo» recibió el foco. Se canceló una primera escritura y se completó otra con «Previsualizar cambio» y «Aplicar cambio». La variante automática se veía más gruesa e inclinada que el cuerpo. En «Avanzado» se eligió una muestra del cuerpo y se fijaron familia, variante, tamaño e interlineado a partir del estilo estimado para la sustitución. |
| Sustitución con IA | Se importó de nuevo el original y se usó «Editar con IA local», «Seleccionar párrafo», «Reemplazar», «Interpretar instrucción» y «Confirmar y ejecutar IA». La ejecución real tardó 31,429 s. Se comprobó el literal confirmado y se alternó «Ver antes» y «Ver después» desde «Ver resultado en la página». Solo «Aplicar cambio» incorporó la propuesta al borrador. |
| Pistas y exportación | Se mostraron las pistas con ratón y Tab y se cerraron con Esc. Una prueba sintética comprobó que la pista está dentro de la ventana y fuera del papel al 200 %. Con un cambio sin aplicar, «Exportar copia» quedó desactivado y el motivo se mostró al lado. Se usaron «Exportar copia» y «Descargar copia» en ambas rutas y se reimportaron los PDF. |

Las sustituciones quedaron en Arial Narrow regular estimada de 10,84 pt, color `#343434` e interlineado de 13 pt en la vista de trabajo. Se usaron la misma familia, variante, cuerpo e interlineado en la inserción final. Se aprecia una diferencia leve de contorno y espaciado respecto a la impresión escaneada. La copia de IA mantiene una variación tonal leve dentro de la máscara.

Las comprobaciones de las copias reabiertas encontraron los literales completos en sus zonas, con el texto visible y buscable, la misma geometría de página y cero píxeles distintos fuera de las zonas editadas al 100 % y al 200 %. El SHA-256 del original coincidió al terminar. Las copias `directa-final.pdf` e `ia.pdf`, sus capturas y `verificacion-final.json` quedan en el directorio temporal local `lds-ux-9d-3f431d78`.

Pasaron `uv sync --locked`, 171 pruebas de pytest, 10 pruebas TypeScript, Ruff y su comprobación de formato, `npm.cmd ci`, typecheck y compilación. En Chrome y con FastAPI y Vite en loopback se ejecutaron los recorridos con PDF sintéticos de [zonas 9D](../tests/browser_phase9_areas.cjs), [9A](../tests/browser_phase9a.cjs), [9C](../tests/browser_phase9c.cjs), [fase 8](../tests/browser_phase8.cjs) y [Archivos](../tests/browser_phase5.cjs). Para repetirlos usa `LDS_URL` y `LDS_PLAYWRIGHT_MODULE` como en 9A. Ejecuta los recorridos de OCR uno tras otro. La prueba sobre la carta y la inferencia real de IA se hicieron aparte. La matriz general de 9.3 y la consolidación 9.4 siguen pendientes.

## Aceptación dirigida de 9D · Primer punto de control

En Windows nativo y Chrome 159 se sustituyó el primer párrafo del cuerpo de la carta en Documentos, se descargó la copia y se volvió a importar. La zona de la página 1 ocupa x=23,01–94,88 % e y=37,28–41,31 % del recorte. El literal ficticio con tildes se comprobó en la capa buscable. Los renders de la copia reabierta conservan todos los píxeles fuera de la zona a 100 % y 200 %. La geometría y el SHA-256 del original coinciden.

La ruta localizada preserva las capas de máscara fuera de la intervención. La exportación compuso dos líneas, con la primera justificada y la última alineada a la izquierda. Usó Arial Narrow regular estimada a 10,83 pt, color `#343434`, primera línea base a 327,60 pt desde el borde superior e interlineado de 13,20 pt. La fuente exacta del escaneo se desconoce. Se aprecia una diferencia leve de contorno y espaciado respecto al texto vecino.

La copia queda en el directorio temporal local de evidencias, en `lds-phase9-letter-20261213/01-sustitucion-directa.pdf`.

## Aceptación dirigida de 9D · Segundo punto de control

Se volvió a importar la carta original y se abrió «Editar con IA local» directamente. Tras seleccionar el mismo párrafo se interpretó la instrucción y se confirmó el literal ficticio. ComfyUI 0.48.0 ejecutó Qwen-Image-Edit 2511 FP8 con Lightning en 27,493 s. Studio incorporó el fondo propuesto solo dentro de la máscara y compuso dos líneas con el literal confirmado. En la vista interactiva, 32.409 de 33.058 píxeles de la máscara aceptaron la propuesta de fondo.

La copia `lds-phase9-letter-20261213/02-sustitucion-ia-local.pdf` se descargó y reabrió en Chrome. El literal visible y buscable, la igualdad de la previsualización validada y la copia, y la igualdad de píxeles fuera de la zona a 100 % y 200 % se comprobaron de forma independiente. La primera línea compuesta tiene una diferencia leve de contorno y espaciado respecto a la línea del escaneo. La edición generativa experimental tardó 41,800 s y produjo letras alteradas, tildes omitidas y extremos recortados.

### Contratos y alcance de esta entrega

- Documentos conserva la selección de fragmentos, añade la elección visible del párrafo y la búsqueda literal en la página, y permite confirmar el rectángulo dibujado cuando falla la agrupación de OCR. La propuesta de inserción se limita por las líneas vecinas y las zonas protegidas. La vista señala desbordamientos, líneas cortadas, contenido en el hueco y fuentes ausentes. Los bordes, la muestra de estilo, la fuente, el cuerpo, los márgenes, la línea base, el interlineado, la alineación y el método quedan disponibles en «Avanzado».
- El contrato `directText[page].areas` añade una lista de zonas a cada página. Cada zona guarda `id`, `rect`, `action` y `text`, más los ajustes opcionales. Un literal vacío en `replace` expresa un borrado. Las coordenadas se normalizan en la orientación de lectura vinculada a la huella de OCR. Aplicar una zona registra una operación de historial. Los borradores anteriores siguen admitiendo `lines` y `additions`.
- `POST /api/documents/{id}/pages/{number}/area-ai` recibe el rectángulo confirmado, el idioma y la huella OCR. El motor local comparte la cola y la reserva de GPU de Estudio IA. La instrucción fija al modelo pide reconstruir papel. La instrucción del usuario se interpreta en el editor, donde se muestran la acción y el literal antes de ejecutar. Solo se envía al motor el recorte autorizado. El resultado por UUID se vincula al PDF, página, huella y rectángulo. La inserción en zona libre usa composición local con el estilo de referencia.
- La máscara se calcula sobre el raster original. Se acepta la aportación del modelo en la máscara cuando su color queda cerca de la estimación local. El literal se compone sobre el fondo con Pillow y se reproduce en la capa buscable del PDF. La vista validada y la descarga se generan con el mismo compositor. La opción de página como imagen muestra su pérdida de estructura antes de guardar.
- La ruta localizada de esta carta reconoce el escaneo compuesto por papel JPEG y máscaras de un bit. Elimina las muestras de tinta de las máscaras originales dentro de la zona y añade el recorte compuesto. Mantiene el flujo JPEG original para conservar el remuestreo al 100 % y al 200 %. Al ampliar el contraste de esa subimagen por separado se aprecia el patrón tenue de compresión. La letra retirada se elimina de las máscaras y el borrado reabierto se verifica sin trazos oscuros. Esta ruta es para máscaras alineadas al eje con recursos propios de la página. Los recursos compartidos o las geometrías fuera de ese caso usan la ruta compatible.
- Las pruebas unitarias sintéticas están en [test_phase9_areas.py](../tests/test_phase9_areas.py) y [direct_text.test.mjs](../tests/direct_text.test.mjs). El motor OpenCV se comprueba por separado en [real_phase9_areas.py](../tests/real_phase9_areas.py). [browser_phase9_areas.cjs](../tests/browser_phase9_areas.cjs) verifica el desbordamiento, su corrección, la exportación y la reapertura sobre un PDF sintético. Se reutilizaron ambos lockfiles, las fuentes Windows disponibles, PaddleOCR, OpenCV, ComfyUI y los pesos instalados.

### Resultado A–F y evidencias locales

Las zonas se expresan como porcentajes del recorte de la página 1. Los documentos, recortes y capturas se conservaron en `%TEMP%/lds-phase9-letter-20261213`. Los datos personales de la carta quedan fuera del repositorio y del informe.

| Prueba | Resultado |
|---|---|
| A · Borrar y deshacer | Se encontró una frase exacta, se seleccionó todo el primer párrafo del cuerpo y se borró. El historial recuperó el estado anterior en Chrome. En `03-borrado-directo.pdf` el interior de la zona x=23,01–94,88 %, y=37,28–41,31 % quedó sin texto extraíble ni píxeles oscuros a 72, 144 y 300 ppp. |
| B · Sustituir y recomponer | `01-sustitucion-directa-final.pdf` contiene la sustitución automática de longitud similar en dos líneas en la zona de A. `04-reflujo-e-insercion.pdf` compone el párrafo de longitud distinta en tres líneas en x=23,00–94,90 %, y=46,60–52,10 %. En este último se confirmó una zona dibujada y se eligió manualmente la muestra, la familia y la variante. |
| C · Añadir un párrafo | El hueco adyacente x=23,44–94,35 %, y=30,90–32,98 % recibió una línea alineada a la izquierda y sin solapamientos, en `04-reflujo-e-insercion.pdf` y `06-insercion-ia-local.pdf`. En ambos se eligió manualmente la misma muestra y variante que en el reflujo. |
| D · Borrar y sustituir con IA | Se volvió a importar el original y se entró directamente en el modo IA. `02-sustitucion-ia-local-final.pdf` usó la ruta híbrida tras 27,802 s de inferencia real. `05-borrado-ia-local.pdf` usó una segunda ejecución que duró 27,932 s. Se comprobó también deshacer y añadir desde el mismo modo. |
| E · Exportar y reabrir | Las seis copias se reimportaron en Chrome. Se comprobaron los literales, tildes y puntuación, la ausencia del texto anterior en la zona y la igualdad píxel a píxel entre la vista previa validada y el render independiente de cada copia. |
| F · Integridad | Los seis pares dieron cero píxeles distintos fuera de las zonas en los renders igualados al 100 % y al 200 %. Se revisaron también los dos zooms de Chrome. El archivo físico tiene una página de 595,20 × 841,44 pt, giro de 0° y recorte coincidente. El SHA-256 antes y después fue `2015d6cb616129a8ddeda03be738ff8bf4689275577fde4c739a321b474e621d`. |

`00-aceptacion.json` registra regiones en puntos, los hashes y las comparaciones de copia con vista previa y original. `00-chrome-zoom.json` registra las comparaciones de los lienzos de Chrome. `00-tipografia-salida.json` registra las métricas de composición a unos 300 ppp. La línea vecina tomada como muestra se estimó en Arial Narrow regular de 10,83 pt y línea base a 340,80 pt. En la primera sustitución se reprodujo ese interlineado de 13,20 pt. El reflujo de tres líneas usó primera base a 405,36 pt y paso de 13,68 pt. La inserción queda a 268,82 pt de línea base. Las bases se miden desde el borde superior. El grosor y la familia siguen siendo estimaciones. En el PDF reabierto se distinguen levemente el contorno y el espaciado del texto nuevo frente al escaneo.

Pasaron `uv sync --locked`, 171 pruebas de pytest, 10 pruebas TypeScript, Ruff, `npm.cmd ci`, typecheck y compilación. Chrome verificó la zona sintética con desbordamiento y corrección, el OCR con edición acumulada de 9A y el recorrido de 9C, incluido el reintento de exportación, el recorte, el giro y las dos rutas de escaneo. Pasaron los recorridos con OpenCV real de 9B, 9C y zonas confirmadas. Los originales ficticios se mantuvieron intactos.

Para repetir el caso, abre Documentos, elige «Editar en la página» o «Editar con IA local» y reconoce la página. Haz clic sobre una línea y elige «Seleccionar párrafo», busca una frase exacta o arrastra una zona desde «Marcar zona». Usa «Borrar», «Reemplazar» o «Añadir texto». En el modo IA revisa la acción y el texto antes de confirmar. Revisa la previsualización, aplica el cambio y descarga la copia desde «Exportar copia». La matriz general de 9.3 y la consolidación 9.4 quedan para sus ejecuciones separadas.

## Punto de partida

La [Fase 8](PHASE8.md) documenta la revisión OCR, el editor de plantillas y la verificación de sus exportaciones. Esta es la referencia inicial para 9A. Las ediciones visibles en escaneos y la aceptación sobre copias reabiertas pertenecen al trabajo de Fase 9.

## 9A · Arquitectura y entrega

- **PaddleOCR.** Se mantiene PP-OCRv5 Mobile local en CPU con los modelos y el intérprete existentes. La API incorpora regiones independientes, párrafos, líneas y palabras. Ordena el texto por bandas y columnas y recorre las tablas con cuadrícula por filas. La detección de cuadrículas usa el OpenCV ya disponible en el trabajador OCR. La confianza continúa siendo la del reconocimiento de línea y se indica con un subrayado ámbar por debajo del 85 %.
- **PyMuPDF y PDF.js.** PyMuPDF renderiza el área del recorte vigente para OCR y compensa el giro declarado por el PDF. El editor convierte las coordenadas de lectura a la página visible de PDF.js. Las zonas de enlaces, anotaciones, campos y líneas de cuadrícula se tienen en cuenta al situar texto y dibujar la vista provisional.
- **Documentos.** «Editar en la página» abre la capa de texto sobre el visor. Clic, doble clic, triple clic y arrastre seleccionan desde el cursor hasta palabras, párrafos y fragmentos multilínea. El editor admite escritura, Supr, Retroceso, atajos del portapapeles, flechas y Mayús, y «Añadir texto» en un espacio libre. El historial y el borrador local conservan las ediciones de todas las páginas y permiten seguir editando tras recuperar el borrador.
- **Integridad.** La edición directa mantiene el texto elegido por el usuario en el borrador separado del original. Se bloquea «Exportar copia» mientras queden cambios directos, para evitar una copia que omita las ediciones. El usuario puede descartar los cambios de una página y revertir ese descarte desde el historial. El flujo de plantillas y la revisión OCR siguen disponibles.

### Archivos y contratos

| Archivo | Responsabilidad |
|---|---|
| [studio/ocr.py](../studio/ocr.py) y [studio/ocr_layout.py](../studio/ocr_layout.py) | Enriquecen el GET y el POST OCR existentes con `layout`. La revisión de transcripciones sigue usando `regions` y `blocks` con sus índices originales. |
| [studio/pdf.py](../studio/pdf.py) y [studio/ocr_worker.py](../studio/ocr_worker.py) | Raster OCR del recorte en posición de lectura, zonas PDF protegidas, geometría Paddle y detección de reglas de tabla. |
| [frontend/src/directText.ts](../frontend/src/directText.ts) y [frontend/src/directTextGeometry.ts](../frontend/src/directTextGeometry.ts) | Proyección de cambios, selección Unicode, transformación de coordenadas, posiciones de cursor y límites de la vista. |
| [frontend/src/DirectTextLayer.tsx](../frontend/src/DirectTextLayer.tsx), [frontend/src/PdfCanvas.tsx](../frontend/src/PdfCanvas.tsx) y [frontend/src/useDirectOcr.ts](../frontend/src/useDirectOcr.ts) | Captura de entradas y dibujo provisional sobre el visor. Cancelación de peticiones al cambiar documento, página o idioma. |
| [frontend/src/drafts.ts](../frontend/src/drafts.ts) y [frontend/src/App.tsx](../frontend/src/App.tsx) | Operaciones por página, historial compartido, recuperación y controles de Documentos. |

- `OcrResult.layout.version` vale 1. `layout.lines[index]` corresponde a `regions[index]` y usa rectángulos normalizados `[x0, y0, x1, y1]` en coordenadas de lectura del recorte. `layout.rotation` lleva esas coordenadas al PDF visible. Los `rect` y `polygon` de `OcrResult.regions` se entregan en coordenadas visibles. Cada palabra de `layout` indica si la caja procede del OCR (`ocr`) o se estimó al subdividir una línea (`estimated`). Sus rangos son posiciones de puntos de código de Python, con extremo final excluido. El visor los traduce a UTF-16 y sitúa los caracteres mediante interpolación entre anclas OCR.
- La caché conserva la separación por original o exportación, huella, página e idioma. Las entradas de Fase 8 sin giro se enriquecen al leerlas, sin volver a ejecutar OCR. Pueden carecer de reglas de tablas. Una entrada anterior con giro se puede revisar en el panel OCR y requiere un reconocimiento en coordenadas de lectura para editar. El nuevo resultado de páginas con giro usa una identidad de motor diferenciada para las correcciones de transcripción.
- `Operations.directText[page]` es un mapa opcional en el borrador existente. Cada página fija el idioma y la huella de la geometría y literal OCR en `source`. `lines[index].pieces` contiene rangos UTF-16 `{start, end}` del OCR original y texto literal añadido en `{text}`. `joinNext` indica que el salto lógico entre dos líneas fue eliminado. `additions` guarda un UUID, el punto normalizado en coordenadas de lectura y el literal. Las páginas con huella incompatible piden recuperar el OCR correspondiente o descartar la edición afectada.

### Verificación reproducible

[tests/test_phase9a.py](../tests/test_phase9a.py) cubre el orden de lectura, las reglas de tabla, la procedencia de las cajas, el giro, el recorte y la reutilización de caché. [tests/direct_text.test.mjs](../tests/direct_text.test.mjs) cubre fragmentos, rangos multilínea, Unicode, puntero y el historial de borradores anteriores. [tests/browser_phase9a.cjs](../tests/browser_phase9a.cjs) usa Chrome, FastAPI local, PaddleOCR real y un PDF ficticio generado por [tests/fixtures_phase9a.py](../tests/fixtures_phase9a.py).

```powershell
uv sync --locked
uv run --locked pytest -q
uv run --locked ruff check .
uv run --locked ruff format --check .
npm.cmd --prefix frontend ci
npm.cmd --prefix frontend run typecheck
npm.cmd --prefix frontend run build
node --test tests/direct_text.test.mjs
.\scripts\start.ps1
$env:LDS_URL = 'http://127.0.0.1:5173'
$env:LDS_PLAYWRIGHT_MODULE = Join-Path $env:USERPROFILE 'AI/tools/local-document-studio-browser/node_modules/playwright-core'
$env:LDS_BROWSER_EVIDENCE = Join-Path $env:TEMP 'lds-phase9a-evidence'
node tests/browser_phase9a.cjs
node tests/browser_phase8.cjs
```

En uso manual, importa un escaneo sintético, abre «Editar en la página» y, si falta la caché, pulsa «Reconocer para editar». Selecciona directamente sobre el papel y escribe. Usa «Añadir texto» y haz clic en un espacio libre para crear un bloque. Ctrl+Z deshace, Ctrl+Y o Ctrl+Mayús+Z rehace. Cambia de página y recarga para comprobar el borrador.

En Windows pasaron 132 pruebas de pytest y 5 pruebas unitarias TypeScript, además de Ruff, validación de tipos y compilación. Se conservaron los dos lockfiles y se reutilizaron los pesos locales. Chrome 159.0.8154.59 verificó el reintento tras un 503 simulado, selección parcial, multilínea y de párrafos al 75 %, 125 % y 200 %, desplazamiento del visor, corte y pegado, cambios acumulados en páginas distintas y recuperación del borrador. El escaneo girado 90° con recorte y la página mixta se comprobaron con OCR real. El SHA-256 del original coincidió al finalizar. La regresión de Fase 8 verificó la exportación nativa, comparó su raster con el de la vista en directo y repitió el recorrido de OCR de PDF e imagen.

Las evidencias se guardaron en una carpeta local fuera del repositorio. Incluyen la selección multilínea, los cambios recuperados y la selección en la página girada y recortada.

### Límites e instrucciones para 9B

1. Partir del raster del original verificado y de la huella de `layout`. Para cada línea, recorrer `pieces` en orden, identificar los intervalos originales omitidos y asociar las adiciones al límite original correspondiente. Mantener el literal del usuario como entrada de la composición. Aplicar `joinNext` cuando se recomponga el flujo.
2. Derivar máscaras de trazos a partir de las cajas de OCR y sus límites estimados. Recortar las máscaras a la región autorizada y excluir reglas de tabla, zonas PDF protegidas y caracteres originales que siguen referenciados. Añadir comprobaciones contra el raster antes de sustituir la vista de Canvas.
3. Medir fondo, textura, color, familia, variante y línea base con documentos sintéticos. Registrar los casos donde la detección automática requiera ajuste o una fuente aproximada. Evaluar primero métodos deterministas con los entornos locales existentes.
4. Mantener el esquema de borradores y la ruta normal de Documentos. Los parches blancos y Arial del visor son una aproximación de línea completa. El control de espacio marca el exceso y el reflujo definitivo corresponde a 9C, junto con la exportación y la actualización de la capa buscable.
5. Se ha probado el giro declarado por el PDF. La orientación incrustada en los píxeles, las cuadrículas sin líneas, las celdas complejas y la lectura de escaneos difíciles requieren evaluación posterior. La matriz de 240 ediciones y la revisión de copias reabiertas corresponden a 9D. La consolidación de suites y CI sigue en 9.4 con ejecución independiente.

## 9B · Primer punto de control

En Chrome 159 y Studio local, PaddleOCR reconoció «Inicio tramo central final» en el JPEG sintético con sombra de tests/fixtures_phase9b.py. tests/browser_phase9b.cjs seleccionó «tramo central» por arrastre, comprobó el portapapeles, pulsó Supr y verificó el SHA-256 descargando el original y el bloqueo de exportación. Las capturas 1-before.png y 1-delete.png de lds-phase9b-evidence mostraron ambos extremos intactos. Tras compensar 1 px de desplazamiento vertical de la captura, la diferencia del interior del papel de 690 × 724 quedó entre x=158 y x=359. Se aprecia granulado tenue sobre la sombra.

studio/localized.py valida el borrador y convierte los huecos UTF-16. studio/localized_worker.py usa OpenCV del entorno OCR para segmentar trazos y reconstruir con inpaint. studio/app.py y frontend/src/useLocalized.ts conectan la máscara transparente al visor DirectTextLayer. Cuatro comprobaciones de intervalos y typecheck pasaron. Siguiente paso: estabilizar la comparación, reducir residuos y componer los literales con estilo y ajustes. 9C y exportación siguen pendientes.

## 9B · Vista localizada en Documentos

En «Documentos → Editar en la página», reconocer el original, arrastrar sobre un fragmento y escribir o pulsar Supr. Mientras se calcula el parche se muestra el original. Alternar «Ver original» y «Ver cambios». El inspector «Edición localizada» distingue cada intervalo de cada línea. Los límites estimados requieren revisión. Los bordes son desplazamientos horizontales en puntos, positivos hacia la derecha. Se puede elegir otra línea OCR como muestra y ajustar familia, variante, color, cuerpo y desplazamiento vertical de la línea base (positivo hacia abajo). Confirmar los números con Intro o al salir del campo. Los ajustes participan en el historial y el borrador. El motor conserva las posiciones del texto superviviente.

### Implementación y contrato para 9C

- [studio/app.py](../studio/app.py) expone POST en `/api/documents/{doc_id}/pages/{number}/localized`, con la cabecera local habitual, sin escritura de PDF. [studio/localized.py](../studio/localized.py) recibe `{source, language, lines}` de la página de 9A. Verifica el SHA-256 del original mediante la ruta existente, busca el OCR por documento, hash, idioma y página, recalcula `layout_identity` de [studio/ocr_layout.py](../studio/ocr_layout.py) y contrasta versión, huella y rotación. Un original o una geometría incompatibles dan 409. Un intervalo inválido o partido dentro de un par sustituto da 422. Un fallo del proceso local da 503 y admite reintento.
- `pieces` conserva los rangos UTF-16 originales semiabiertos. `gaps` reúne literales entre tramos conservados y convierte las posiciones originales a puntos de código de Python. En cada línea se admite `adjustments` opcional. Su clave es `inicio-fin` en esos **puntos de código originales**, por ejemplo `7-20` para «tramo central». Cada valor admite `left`, `right`, `baseline` y `size` en puntos, `family` como nombre local, `variant` de 0 a 3 (regular, negrita, cursiva y ambas), `color` RGB hexadecimal y `sample` como índice de línea OCR. Si cambia el intervalo solo se aplican ajustes cuya clave aún coincide. La muestra copia el estilo estimado de la línea original completa. La línea base se ancla al destino.
- [studio/localized_worker.py](../studio/localized_worker.py) recibe en memoria el raster original vertical del recorte, limitado a 1600 × 2200 px como el OCR. PyMuPDF queda bajo el bloqueo existente. El proceso aislado usa OpenCV, NumPy y Pillow del entorno OCR instalado. No se cambiaron dependencias, pesos ni lockfiles. Se estima la tinta oscura con cierre morfológico y contraste local. Las proyecciones verticales separan caracteres. Si el recuento falla, se interpolan las cajas de palabras y se buscan huecos próximos. Se excluyen otras líneas, zonas PDF protegidas y reglas detectadas. Cuando se separan los caracteres, se limita la expansión manual a los glifos retenidos. Se dilatan trazos y se reconstruye el fondo con inpaint Navier–Stokes. La estimación compara siluetas de la línea con las caras locales permitidas por [studio/fonts.py](../studio/fonts.py). La composición posterior usa el literal del borrador.
- La respuesta contiene `png` RGBA en base64, transparente fuera de la intervención, y `rows[index]` con `stops` y `spans`. Cada intervalo incluye `start/end` en puntos de código, `rect` normalizado, `text`, `style`, `advances`, `ambiguous` y, cuando procede, `overflow` o `missingFont`. Las posiciones y avances usan el ancho del recorte en lectura. [useLocalized.ts](../frontend/src/useLocalized.ts) cancela peticiones obsoletas, [DirectTextLayer.tsx](../frontend/src/DirectTextLayer.tsx) aplica el giro y el zoom y [directTextGeometry.ts](../frontend/src/directTextGeometry.ts) recupera los cursores UTF-16. [LocalInspector.tsx](../frontend/src/LocalInspector.tsx) y [App.tsx](../frontend/src/App.tsx) coordinan ajustes, comparación y recuperación. Los píxeles calculados no se guardan en localStorage.
- **Continuidad.** En 9C partir del original verificado y de las operaciones. Recalcular máscaras a resolución de salida y consumir los literales íntegros, los ajustes, `joinNext` y `additions`. La vista acota el dibujo al hueco, a la primera línea y a un prefijo limitado para controlar memoria. Advierte si falta espacio o fuente. Una inserción entre caracteres sin hueco puede quedar invisible con aviso. Las adiciones libres mantienen el dibujo provisional de 9A. Resolver el reflujo y los excesos antes de exportar. No usar el PNG superpuesto como mecanismo de eliminación en el PDF, porque dejaría debajo el original. Reconstruir la imagen y la capa buscable, preservar recortes, giro e interacciones y comprobar la copia reabierta. Sigue bloqueada «Exportar copia» con ediciones directas.

### Verificación y comparación visual

Se ejecutaron en Windows nativo `uv sync --locked`, `uv run pytest -q` (139 aprobadas), Ruff check y format --check, `npm.cmd ci` sin conexión, typecheck y build. Pasaron siete pruebas de TypeScript. [test_phase9b.py](../tests/test_phase9b.py) incluye UTF-16, huecos, integridad, caché alterada y la regresión de la ruta del PDF al enumerar fuentes. [real_phase9b.py](../tests/real_phase9b.py) separa las pruebas con OpenCV real de la suite básica. Cubre glifos retenidos al ensanchar el borrado, espacio aislado, protección y ambigüedad. Chrome 159 pasó los recorridos de 9A y fase 8 con los dos procesos locales, incluida la exportación nativa. Para fase 8 fijar LDS_URL al puerto del frontend en desarrollo.

Con los servicios de desarrollo y las variables de 9A, ejecutar desde la raíz en PowerShell. Ajustar la ruta del intérprete si se ha configurado otro entorno OCR.

```powershell
$env:LDS_URL = 'http://127.0.0.1:5173'
$env:LDS_PLAYWRIGHT_MODULE = Join-Path $env:USERPROFILE 'AI/tools/local-document-studio-browser/node_modules/playwright-core'
$env:LDS_BROWSER_EVIDENCE = Join-Path $env:TEMP 'lds-phase9b-evidence'
New-Item -ItemType Directory -Force $env:LDS_BROWSER_EVIDENCE
node --test tests/direct_text.test.mjs
& (Join-Path $env:USERPROFILE 'AI/tools/local-document-studio-ocr/Scripts/python.exe') -I tests/real_phase9b.py
node tests/browser_phase9b.cjs
node tests/report_phase9b.cjs
```

[fixtures_phase9b.py](../tests/fixtures_phase9b.py) genera las tres páginas ficticias. [browser_phase9b.cjs](../tests/browser_phase9b.cjs) usa PaddleOCR real, comprueba portapapeles, bloqueo de exportación, SHA-256 del original descargado y ausencia de peticiones externas. [compare_phase9b.py](../tests/compare_phase9b.py) compara el papel sin cursor, con idéntica geometría al alternar las vistas. Exige diferencias dentro de la intervención, ningún cambio fuera del alfa proyectado ni de su región con margen de 2 px por remuestreo y ausencia de trazos oscuros en el interior del borrado. [report_phase9b.cjs](../tests/report_phase9b.cjs) reúne recortes de las capturas en `comparacion-9b.png` en el directorio de evidencias, fuera de Git.

| Caso | Resultado automático | Intervención manual probada aparte |
|---|---|---|
| JPEG con sombra, 100 % | 4 comparaciones correctas, borrado y «zona azul» en línea y tabla | Copiar Times New Roman negrita estimada a 18,05 pt y ajustar a 16 pt. Captura idéntica tras recargar. |
| Escaneo limpio, 100 % | 4 comparaciones de línea y tabla y una intrapalabra, «ram» en «tramo» | Reintento de la misma edición tras 503 simulado y ajuste del borde izquierdo de −1 pt. |
| JPEG con recorte y giro de 90°, 125 % | 4 comparaciones correctas en línea y tabla | Sin retoques. |

Los 13 pares pasaron sin corregir la región ni el estilo. Las dos páginas sin giro mostraron advertencia de geometría en tabla. Se conservó la regla. La línea Helvetica de 21 pt se estimó como Arial regular de 21,09–21,10 pt y la Times negrita de 18 pt como Times New Roman. Hay pequeñas diferencias de contorno y grano tenue en la sombra JPEG. El texto más corto deja espacio visible. No se ha medido fidelidad a 300 ppp. Trazos unidos, contraste inverso, fondos ilustrados, orientación incrustada en píxeles, tipografía mixta, ligaduras y reglas ausentes en cachés antiguas requieren revisión. Estas muestras no estiman el rendimiento sobre documentos reservados. No se ejecutaron 9C, la matriz de 9D ni la consolidación 9.4.

## 9C · Composición y exportación

**Estado.** Implementada en Documentos y verificada con PDF sintéticos. Se ejercitaron las dos rutas de escaneo en una copia de tres páginas y se reabrió el archivo descargado. La aceptación del producto en documentos reservados sigue en 9D.

### Alcance y contratos

- «Previsualizar» envía las operaciones `directText` del borrador, serializadas como `direct_text` en la API. «Exportar copia» revisa todas las páginas editadas y muestra la ruta, las pérdidas y las incidencias de composición de cada una. Si el servidor devuelve un error, el borrador se puede corregir o volver a enviar desde el diálogo.
- La revisión consulta `POST /api/documents/{id}/pages/{number}/localized`. El contrato incorpora `route`, `losses` e `issues` además del parche y sus filas. `working-preview` genera una imagen de la copia validada con los cambios acumulados. `POST /exports` repite las comprobaciones a resolución de salida y solo guarda el PDF cuando todas pasan.
- Cada operación conserva la huella de la geometría OCR, el idioma, las piezas de línea y las adiciones. Los ajustes del motor incluyen `joinNext` y `flow` (`auto`, `keep` y `close`). La API conserva `method` para forzar una ruta compatible. La interfaz revisa la ruta que selecciona el motor.
- Por región, la redacción retira la imagen original de la página editada y coloca el escaneo compuesto con los píxeles de la intervención reconstruidos. La capa buscable se escribe con el literal editado. La ruta de página como imagen sustituye el contenido y los recursos de esa página y reconstruye su capa OCR. Conserva los objetos de enlace, anotación y formulario.
- La composición de una página girada se monta con `show_pdf_page` en las coordenadas del recorte sin girar. Después se restaura el giro declarado. Para comparar la copia se reutiliza la escala del raster original, incluidas las páginas con recortes fraccionarios. Se comprueba que el raster compuesto sea el único recurso de imagen extraíble de la página editada, incluso dentro de un Form XObject. Los recursos compartidos siguen disponibles en las páginas que los usan.
- El reflujo agrupa los fragmentos de una misma palabra y conserva el literal al insertar entre caracteres. La capa buscable se ajusta a las filas compuestas. Las adiciones libres se escriben como texto visible y buscable en el recorte. Se verifican por separado su texto y su contribución al render. Se rechazan las que no caben dentro de la página.
- En la ruta directa de texto PDF, la redacción retira el texto anterior y conserva las imágenes y el dibujo vectorial. El reemplazo se compone como texto PDF visible. Se comprueba el contenido textual y el render fuera de los rectángulos de edición. El editor nativo por bloques de fase 8 sigue su recorrido habitual.

### Archivos y dependencias

| Área | Archivos |
|---|---|
| Composición, escritura y comprobación de la copia | [direct.py](../studio/direct.py), [localized_worker.py](../studio/localized_worker.py), [pdf.py](../studio/pdf.py) y la integración existente en [template.py](../studio/template.py) y [app.py](../studio/app.py) |
| Documentos y contrato HTTP | [App.tsx](../frontend/src/App.tsx), [api.ts](../frontend/src/api.ts), [useLocalized.ts](../frontend/src/useLocalized.ts) y los modelos de [contracts.py](../studio/contracts.py) |
| Pruebas CPU, motor real y navegador | [test_phase9c.py](../tests/test_phase9c.py), [real_phase9c.py](../tests/real_phase9c.py), [browser_phase9c.cjs](../tests/browser_phase9c.cjs), [verify_phase9c_copy.py](../tests/verify_phase9c_copy.py) y [fixtures_phase9c.py](../tests/fixtures_phase9c.py) |
| Regresiones previas | [browser_phase9b.cjs](../tests/browser_phase9b.cjs), [real_phase9b.py](../tests/real_phase9b.py) y [browser_phase8.cjs](../tests/browser_phase8.cjs) |

Se usaron las dependencias de los lockfiles, las fuentes Windows disponibles, el entorno OCR/OpenCV instalado y el Playwright externo que ya usaban las pruebas del repositorio. Los originales, las copias y las capturas de las pruebas permanecen en almacenamiento temporal local.

### Verificación

| Prueba | Resultado |
|---|---|
| Base de 9C antes del cambio | 16 aprobadas y un `xfail` por giro con recorte. Los 11 casos de `test_windows_services.py` pasaron en Windows, incluidos los tres que habían fallado con `GetExtendedTcpTable failed` en una ejecución independiente. |
| Integración específica de 9C | 24 casos. Cubren giros de 90°, 180° y 270°, recorte fraccionario, adición girada, imagen no dibujada dentro de un Form XObject, imagen compartida, conservación de dibujo vectorial nativo, búsquedas, errores y reintento. Se retiró el `xfail`. |
| Comprobaciones generales | `uv sync --locked`, pytest completo con 163 aprobadas, Ruff check y format, npm ci, typecheck y build. Pasaron los siete casos de TypeScript de `direct_text.test.mjs`. |
| Motor real | Pasaron `real_phase9b.py` y `real_phase9c.py` con OpenCV instalado. La inserción dentro de palabra tiene una regresión con reflujo y literal exacto. |
| Chrome 159 y servicios locales | Primer control de sustitución descargada y reabierta. Recorrido acumulado con sustitución e inserción entre caracteres en la ruta localizada, y borrado e inserción libre en la ruta de página como imagen. El recorrido comprueba el aviso de pérdida y simula un fallo HTTP 503 seguido de un reintento con las mismas operaciones. |
| Copia descargada, verificación independiente | PDF de tres páginas. La copia coincide con el render de trabajo en las páginas editadas. Se comprobaron los píxeles del fragmento borrado en la imagen extraída, el texto buscable, el OCR visual tras reimportar, la geometría, los elementos interactivos de la muestra, la igualdad de los píxeles de la página de control y el SHA-256 del original. |
| Regresiones de navegador | Visual de 9B y flujo nativo de fase 8, incluida la igualdad de la previsualización y el PDF descargado para los bloques nativos. |

Para repetirlo, inicia FastAPI y Vite en loopback con un directorio de datos temporal. Define `LDS_URL` con la URL de Vite y `LDS_PLAYWRIGHT_MODULE` con la ruta al `playwright-core` ya instalado. Ejecuta `node tests/browser_phase9c.cjs`. La opción `--checkpoint` limita el recorrido a la primera sustitución. La variable opcional `LDS_BROWSER_EVIDENCE` indica dónde guardar los PDF y capturas ficticios. Ejecuta los recorridos con OCR uno tras otro porque el trabajador local solo admite un reconocimiento activo a la vez.

### Límites y continuidad

- La ruta de página como imagen aplana el dibujo vectorial y las imágenes dentro del recorte. La capa reconstruida depende de la exactitud y el orden del OCR. El PDF conserva sus dimensiones, recorte y giro, con un único raster de página para el contenido anterior.
- La composición de escaneos sigue usando estimaciones de estilo. En el PDF reabierto se aprecia una variación leve de tono en el fondo de la zona reconstruida y la nota de la página girada se compuso con una fuente con serifa frente a las líneas de control de palo seco. La conversión del raster localizado también puede variar levemente respecto a JPEG con perfil ICC. En la ruta nativa directa el reemplazo usa la fuente estimada y se verifica la conservación visual fuera de las cajas editadas.
- La revisión previa usa la resolución del visor. La previsualización validada y el guardado pueden encontrar un exceso a resolución de salida. La inserción libre comprueba el borde de la página al componer la copia. Queda por evaluar la detección de obstáculos a lo largo de un párrafo añadido y ampliar el control manual de la tipografía.
- La prueba de navegador ejercita las dos rutas de escaneo seleccionadas automáticamente y un documento ficticio. El selector de método, los documentos reservados, la matriz de 240 ediciones, la fidelidad tipográfica a 300 ppp y los casos complejos de columnas, ligaduras y tablas quedan para 9D. La consolidación de suites y CI se ejecuta en 9.4.

### Corrección de la previsualización del borrador

#### Exportación con escalas fraccionarias

En `studio/direct.py`, la colocación del recorte de máscaras reserva 0,02 píxeles por borde antes de convertir a puntos PDF. Al guardar matrices con decimales, MuPDF podía ampliar el recorte una fila o columna al redondear hacia fuera y remuestrear el contenido. Se mantienen los umbrales visuales y las comprobaciones del texto y del exterior de la zona.

La prueba de `tests/test_phase9_areas.py` compara los píxeles de la copia reabierta a 300 ppp y escalas 4,5 y 3,125 con una región que contiene líneas completas. Una selección que atraviesa tinta puede presentar diferencias de borde y el editor rechaza zonas que cortan líneas OCR. En una prueba adicional con página A4 sintética, las seis escalas probadas reprodujeron exactamente la composición tras la corrección.

En Chrome se ejecutó `node tests/browser_phase9_areas.cjs` con y sin `--stencil`. La prueba abre el archivo descargado por Chrome y verifica texto y hash del original. La muestra de máscaras de `tests/fixtures_phase9c.py` usa 300 ppp. Sin cambios de API, dependencias o formato de borrador.

#### Vista previa y texto buscable

- «Previsualizar» envía las operaciones de la página visible a `working-preview?scope=page`. Al validar la página, muestra el original junto a la copia de trabajo. Mientras espera, indica el progreso. Si la generación falla, muestra el motivo sin presentar el original como resultado y permite volver a abrir la vista. Cerrar el diálogo cancela la solicitud de la vista. «Exportar copia» conserva la validación del documento completo.
- `tests/browser_phase9_areas.cjs` comprueba en Chrome que un error de generación deja el diálogo sin imagen, que el reintento presenta la copia modificada y que el borrador se recupera tras recargar la pestaña. La copia exportada se reabre con el texto editado y el original sintético conserva su SHA-256.
- La capa buscable usa la fuente Unicode incrustada para caracteres fuera de Latin-1. PyMuPDF sustituía por puntos medios algunos caracteres que CP1252 sí acepta, como el euro, la raya y las comillas curvas. La validación literal se conserva y la regresión comprueba esos caracteres al extraer texto del PDF reabierto.
- La exportación de escaneos con máscaras coloca el recorte compuesto en las coordenadas PDF de su rejilla de píxeles. Antes lo estiraba hasta los bordes fraccionarios de la selección y la verificación visual podía rechazar la copia. La regresión reproduce ese rechazo con papel JPEG y un recorte sintético de alto contraste. El recorrido `node tests/browser_phase9_areas.cjs --stencil` usa esta ruta con OCR real, recupera el borrador y reabre la copia exportada.

#### Ajuste del texto en zonas marcadas

La composición conserva el ancho OCR de origen cuando cabe el párrafo. Si hace falta espacio, puede usar el margen derecho disponible dentro de la zona y reducir hasta un 20 % el tamaño estimado. Los valores explícitos de tamaño, interlineado y desplazamiento de la línea base se respetan. La revisión de zonas usa la misma imagen y escala que la exportación para evitar diferencias al medir los glifos.

`tests/real_phase9_areas.py` reproduce la restricción del ancho OCR y verifica el ajuste, el exceso real y el tamaño manual. `tests/test_phase9c.py` comprueba la igualdad de las imágenes y escalas enviadas al motor en las rutas localizada, por máscaras y por página. Chrome verificó el aviso de exceso y la descarga y reapertura de la copia en los escaneos sintéticos con y sin máscaras. El formato del borrador y la API se mantienen.

#### Continuidad visual al aplicar una muestra de estilo

Al aplicar el reemplazo de un párrafo, `DirectTextLayer.tsx` entrega a `App.tsx` las operaciones junto con la imagen validada. `useLocalized.ts` la reutiliza mientras corresponda a la versión exacta de las operaciones. El visor conserva el resultado al cerrar el formulario, incluso si una segunda petición hubiera fallado. El borrador guarda la muestra y los ajustes con el formato existente.

`tests/browser_phase9_areas.cjs` vuelve a abrir un párrafo reemplazado, elige una muestra y ajusta el tamaño. Comprueba los píxeles antes y después de aplicar y tras recargar, verifica las operaciones enviadas para exportar y compara el PDF reabierto con la vista previa de la copia de trabajo. La regresión reproduce la desaparición de la imagen al aplicar en la versión anterior.
