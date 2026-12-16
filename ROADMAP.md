# Hoja de ruta

| Fase | Entrega |
|---|---|
| 0 | Auditoría del entorno Windows, GPU, driver, espacio, herramientas y compatibilidad. Completada y aprobada. |
| 1 | Importación, inspección, visor, anotaciones de región y copia identificada sobre PDFs sintéticos. Completada y verificada. |
| 2 | Edición de plantillas autorizadas, OCR CPU en español e inglés, borradores persistentes, desbordamientos y verificación de copias. Implementada y verificada con PDFs ficticios. |
| 3 | Restauración local de páginas e imágenes, comparación OCR y exportación derivada. Implementada y verificada en Windows. |
| 4 | Estudio IA con ComfyUI opcional, generación y edición de imágenes propias, procedencia y benchmark. Implementada y verificada en Windows. |
| 5 y 5.1 | DOCX, edición de imágenes, composición PDF, catálogo, arbitraje GPU y revisión de exportaciones limpias. Referencia local `57a2796`. |
| 6 | Launcher nativo para Windows, servidor de producción en loopback, servicios bajo demanda, telemetría y diagnóstico. Referencia local `476bd1d`. [Arquitectura y verificación](docs/PHASE6.md). |
| 7 | Modelos complementarios para edición visual, perfiles locales, varias referencias, comparación entre inferencias y evaluación en RTX 5060 Ti. Referencia local `59abcdc`. [Investigación, instalación y verificación](docs/PHASE7.md). |
| 8 | Auditoría y editor documental avanzado. Composición determinista PDF, previsualización, borradores, fuentes locales y revisión OCR. [Alcance y evidencia](docs/PHASE8.md). |
| 9 | Prioridad máxima. Edición visible en PDF escaneados, nativos y mixtos. Selección OCR, sustitución, borrado e inserción con conservación de estilo. En curso. |
| 9A | Arquitectura, OCR avanzado y edición interactiva. Implementada y verificada con escaneos sintéticos. [Registro y continuidad](docs/PHASE9_PROGRESS.md). |
| 9B | Vista localizada implementada en Documentos. Verificada con escaneos sintéticos, giro y recorte. [Comparación, límites y contrato para 9C](docs/PHASE9_PROGRESS.md#9b--vista-localizada-en-documentos). |
| 9C | Maquetación, inserción, reconstrucción y exportación PDF. Implementada en Documentos y verificada en Chrome con ambas rutas de escaneo, giro y recorte, copias reabiertas y SHA-256 del original. [Pruebas y límites](docs/PHASE9_PROGRESS.md#9c--composición-y-exportación). |
| 9D | Integración final, UX, verificaciones y correcciones. Pendiente. |
| 9.4 | Ejecución independiente de pruebas unitarias, integración, regresión funcional y visual, navegador y CI. Pendiente. |
| 10 | DOCX avanzado y procesamiento multipágina. Edición estructural y previsualización verificable, secciones, tablas y cambios coordinados entre páginas. |
| 11 | Optimización integral y rendimiento. Documentos largos, trabajo en lote, renderizado bajo demanda, perfiles CPU y memoria, y tiempos de respuesta. |
| 12 | Auditoría final y versión estable. Regresión de formatos y recuperación, integridad, licencias y preparación de distribución Windows. |
| 12.1 | Preparación de la publicación de código abierto y validación desde un clon limpio. Pendiente. |

El 80 % aproximado del esfuerzo restante se reserva al procesamiento y la edición documental. La auditoría adelantó a Fase 8 los requisitos para verificar el editor de extremo a extremo, incluidos un inventario tipográfico acotado y OCR por intervalos. Fase 9 profundizará en los casos donde la agrupación y la composición actuales tienen límites. Estudio IA y Restauración visual se mantienen como módulos complementarios.

## Fase 9 · Edición directa de texto en PDF — en curso, máxima prioridad

El caso principal es una página escaneada. Desde Documentos, el usuario debe poder seleccionar y escribir sobre la página con la naturalidad de un editor de texto. La revisión OCR de la fase 8 seguirá disponible por separado.

### Sesiones de implementación

| Sesión | Entrega y comprobación |
|---|---|
| 9A | Auditar PaddleOCR, PDF.js, PyMuPDF, geometría y borradores. Enriquecer el OCR con estructura, orden de lectura, confianza y geometría detectada o estimada. Integrar selección y edición sobre la página con teclado y ratón, historial, recuperación y representación visual provisional. Verificar con escaneos sintéticos en navegador. |
| 9B | Eliminar trazos mediante máscaras y reconstruir fondo, textura y líneas. Proteger elementos vecinos. Estimar y reproducir tipografía, mostrar aproximaciones y ofrecer ajuste manual. Se verificaron 13 comparaciones en Chrome. Persisten grano leve en JPEG y límites estimados en trazos unidos. |
| 9C | Componer texto literal, insertar y recomponer dentro del bloque con control de desbordamiento. Documentos revisa la ruta y las incidencias antes de exportar. Se comprobaron ambas rutas de escaneo en una copia de tres páginas, la inserción con giro y la regresión nativa. El selector de método y la evaluación de documentos reservados siguen en 9D. |
| 9D | Integrar el flujo en Documentos, pulir selección y ajustes manuales, explicar la ruta automática y permitir cambiarla. Ejecutar la aceptación completa de 9.3, revisar copias reabiertas, corregir fallos y documentar pérdidas de fidelidad. |

Las secciones 9.1–9.3 definen el alcance y la aceptación del conjunto. Cada sesión incorpora sus pruebas específicas y registra entregas, contratos, evidencias y próximos pasos en [docs/PHASE9_PROGRESS.md](docs/PHASE9_PROGRESS.md). La fase 9.4 tiene autorización y ejecución independientes.

### 9.1 Seleccionar y editar sobre la página

- Alinear palabras, líneas y párrafos del OCR con el visor al cambiar zoom, rotación o recorte. Permitir clic para colocar el cursor, doble clic para seleccionar una palabra y arrastre para seleccionar desde parte de una palabra hasta varias líneas. Respetar el orden de lectura, columnas y celdas. Señalar lecturas dudosas y permitir ajustar la selección.
- Sustituir escribiendo o pegando. Supr o Retroceso eliminan la selección, incluido un bloque completo. Reconstruir el fondo y permitir cerrar el hueco dentro del párrafo o mantener el espacio. Insertar en el cursor o pulsar «Añadir texto» y hacer clic en una zona vacía para crear un párrafo sin detección previa.
- Heredar el estilo de la selección o de un párrafo vecino elegido por el usuario. Conservar familia, cuerpo en puntos, peso, cursiva, color, línea base, espaciado, sangrías, interlineado y alineación. Usar métricas PDF cuando existan. En escaneos, estimar el estilo mediante muestras renderizadas y fuentes locales. Mostrar la aproximación y permitir ajustar o copiar estilo.
- Reajustar líneas solo dentro del bloque afectado. Ante desbordamiento, mostrar el exceso y ofrecer ampliar hacia espacio libre o ajustar manualmente. Evitar recortes, cambios silenciosos de tamaño y desplazamientos de otros bloques. Integrar vista en directo, comparación, deshacer, rehacer y recuperación del borrador.

### 9.2 Métodos integrados y seleccionables

1. **PDF nativo.** Editar los objetos de texto compatibles y conservar los elementos vectoriales ajenos. En páginas mixtas elegir por región y distinguir texto visible de capas OCR invisibles.
2. **Escaneo por región.** Localizar los trazos originales, retirarlos únicamente dentro de la máscara y reconstruir fondo, textura y líneas. Componer el texto exacto con tipografía ajustada. Proteger caracteres vecinos, tablas, imágenes y elementos interactivos. Probar primero métodos deterministas y evaluar IA local para fondos difíciles.
3. **Página como imagen.** Renderizar internamente la página a resolución suficiente, editar en el mismo visor y reinsertarla en una copia del PDF. Conservar dimensiones físicas, orientación, recortes y orden. Limitar la conversión a las páginas intervenidas. Avisar antes de cualquier pérdida de funciones y ofrecer el método localizado cuando sea viable.

El modo automático explicará su elección y permitirá cambiar de método antes de exportar. Actualizar la capa de texto buscable en las zonas editadas, eliminar coincidencias obsoletas y evitar duplicados. Comprobar que el texto retirado tampoco reaparece al extraer imágenes de la copia.

### Ejemplo de interacción

Seleccionar «Hola me llamo Pedro y trabajo de desarrollador en esta empresa y me gusta mucho» y escribir «Hola soy Mario y trabajo de profesor en la universidad.» ilustra el gesto esperado. Si el original usa Arial de 8 pt, el reemplazo debe heredar ese estilo. Este ejemplo queda fuera de la evaluación.

### 9.3 Aceptación integral de la edición documental

**Corpus de evaluación.** Preparar ocho documentos ficticios de seis páginas cada uno. Seis serán escaneados, uno mixto y uno nativo. Reservar dos escaneados completos para la evaluación final, sin usarlos para ajustar el algoritmo. Generar para cada caso el original y la versión corregida desde una misma fuente de maquetación independiente del editor. Conservar textos, estilos, coordenadas, zonas autorizadas y zonas protegidas de referencia. Aplicar a ambas versiones la misma degradación reproducible. El editor solo recibe el PDF de entrada.

| Documento | Dificultad que debe resolver |
|---|---|
| Boletín escaneado | Dos columnas, texto justificado de 8 pt, guiones de final de línea, encabezados, pies y notas. |
| Catálogo escaneado | Tablas con celdas combinadas, cifras alineadas, unidades, precios, líneas finas y fondos alternos. |
| Manual escaneado | Párrafos con negrita y cursiva, viñetas anidadas, ilustraciones y pies de figura. |
| Informe con OCR previo | Capa invisible desplazada, errores de reconocimiento y líneas duplicadas. Seleccionar según el contenido visible. |
| Revista escaneada, reservada | Tipografías desconocidas, papel con textura, sombra de encuadernación, texto junto a fotografías y columnas estrechas. |
| Anexo escaneado, reservado | Páginas inclinadas y giradas, tablas apaisadas, ruido, baja resolución y fragmentos con contraste débil. |
| PDF mixto | Escaneo con texto vectorial superpuesto, recortes, enlaces, anotaciones y campos interactivos. |
| PDF nativo | Fuentes incrustadas y subconjuntos, ligaduras, párrafos de varios estilos y páginas de tamaños distintos. |

Combinar en los escaneos 150, 200 y 300 ppp, JPEG de calidad 25 y 70, inclinaciones de hasta 3° y rotaciones de página de 90° y 180°. Incluir español e inglés, tildes, ñ, €, porcentajes, decimales y caracteres confundibles (0/O, 1/l/I). Registrar qué combinaciones cubre cada documento.

**Recorrido obligatorio por documento.** Ejecutar desde Documentos al menos doce ediciones acumuladas repartidas entre cuatro o más páginas. Reservar una página íntegra como control. Preparar las selecciones y los resultados esperados antes de ejecutar la prueba. Incluir estas doce acciones en el mismo borrador.

1. Sustituir parte de una palabra y una cifra dentro de una cadena, manteniendo los caracteres adyacentes (dos acciones).
2. Sustituir una selección que empieza y termina a mitad de línea y cruza al menos tres líneas. Acortar otro párrafo un 40 % y alargar otro un 50 % donde quepa, recomponiendo las líneas dentro de la columna (tres acciones).
3. Eliminar una palabra cerrando el hueco, una línea conservando el espacio y un párrafo completo junto a una regla o figura (tres acciones).
4. Insertar texto entre palabras, crear un párrafo final en una zona vacía heredando el estilo y añadir una línea dentro de una celda o recuadro (tres acciones).
5. Volver a seleccionar una frase recién insertada y modificarla tras guardar y recuperar el borrador (una acción).

Alternar zoom al 75 %, 125 % y 200 %. Deshacer y rehacer varias operaciones, cambiar de página, cerrar el editor y recuperar la sesión. Exportar, abrir la copia en un segundo visor y volver a editarla en Studio. Verificar que la segunda exportación conserva todos los cambios previos.

**Casos límite adicionales.** Forzar un desbordamiento junto a otra columna, una selección ambigua entre celdas, una fuente ausente y un OCR incorrecto. Comprobar que se puede corregir la selección y el texto manualmente, elegir una fuente aproximada y cancelar sin alterar el borrador. El desbordamiento debe quedar visible y resolverse antes de exportar. Probar también un fallo de exportación y un reintento sin duplicar operaciones.

**Comparación de métodos.** Ejecutar los 96 cambios en modo automático. Repetir los 72 cambios de escaneos por cada método manual, desde originales independientes. Registrar por documento el método, resultado al primer intento, correcciones manuales, latencia y consumo de memoria. El recorrido debe completarse dentro de Studio. Separar los resultados reservados y los de cada método.

**Criterios de cierre propuestos.** Estos umbrales son objetivos de desarrollo pendientes de medición.

- Los 96 cambios automáticos y los 144 de las dos rutas manuales deben poder completarse tras revisión. Verificar el texto literal visible, su orden, búsqueda y copia sin duplicados. Comprobar cada borrado en la imagen y en la capa de texto. Revisar visualmente las diferencias que señale el OCR independiente.
- En modo automático, al menos 90 % de las ediciones de escaneos deben superar la revisión al primer intento sin retocar selección, fuente o posición. Exigir al menos 80 % en cada escaneo reservado. Excluir únicamente los casos límite adicionales. Publicar numeradores y denominadores.
- En muestras con fuente conocida y disponible, reproducir familia y variante. Medir a 300 ppp frente a la referencia corregida. Exigir error de cuerpo de hasta 0,5 pt y desplazamiento de línea base de hasta 1 pt en al menos el 95 % de las líneas editadas. Revisar aparte las fuentes sustituidas y documentar su ajuste.
- Cero recortes, solapamientos, restos de texto, parches visibles o cambios de columna involuntarios. Comparar a 100 % y 200 % el fondo, color, grosor, espaciado y continuidad de las líneas de tabla. Un fallo de integridad bloquea el cierre aunque las medias sean favorables.
- Comparar los renders antes y después con el mismo motor y resolución fuera de las máscaras previstas. Toda diferencia debe investigarse. Conservar páginas de control, dimensiones, recortes, orientación, orden y elementos interactivos. Verificar el SHA-256 del original antes y después.
- Adjuntar a la evaluación las diferencias visuales, resultados por operación, ejemplos difíciles, fallos y tiempos p50 y p95. Una prueba de API aislada o una captura del editor deja pendiente la comprobación de la copia reabierta.

## Fase 9.4 · Pruebas automatizadas y regresión — pendiente

Desarrollar las pruebas junto con los cambios de la fase 9. Ejecutar la consolidación integral de 9.4 en una sesión independiente de 9A–9D y antes de ampliar DOCX. La matriz de 240 ediciones evalúa el producto de extremo a extremo. Las suites siguientes deben detectar la causa de los fallos de forma aislada y repetible.

| Suite | Casos mínimos y comprobaciones |
|---|---|
| Unitarias de Python con pytest | Transformaciones ida y vuelta entre píxeles, puntos y coordenadas normalizadas, rotación y recorte. Orden de lectura, rangos parciales, Unicode, ligaduras, cálculo de líneas, desbordamiento y selección de fuente. Probar límites, entradas inválidas y errores sin iniciar servicios. |
| Unitarias de TypeScript y componentes | Probar funciones de selección, sustitución, borrado e inserción. Comprobar cursor, teclado, arrastre, zoom, deshacer y rehacer, borradores antiguos, cancelación y respuestas OCR tardías. Añadir un comando de pruebas sin modo interactivo en frontend. |
| Integración y contratos | FastAPI, validación de datos, almacenamiento temporal y PyMuPDF real. Importar, editar, previsualizar, exportar, reabrir y verificar la copia. Cubrir reintentos, concurrencia, fallo de escritura e integridad SHA-256 del original. |
| Regresión funcional | Mantener casos mínimos por defecto con resultado esperado y referencia al fallo. Cubrir bloqueo por imagen de fondo en escaneo, borrado total, OCR invisible duplicado, pérdida de tildes, desplazamiento al cambiar zoom y cambios fuera de selección. Preservar PDF nativo, DOCX, imágenes, OCR, restauración y lanzador. |
| Regresión visual | Renderizar originales, referencias independientes y exportaciones a resolución fija con fuentes redistribuibles. Comparar por región y fuera de máscara. Generar imágenes de diferencias al fallar, documentar tolerancias y exigir revisión de cualquier actualización de referencias. |
| Extremo a extremo | Reutilizar las pruebas de navegador existentes. Con el frontend compilado y la API local, seleccionar, editar, recuperar el borrador y descargar una copia. Verificar el archivo descargado independientemente de la pantalla. |
| Rendimiento y motores reales | Medir p50, p95, RAM y VRAM frente a una referencia del mismo entorno. Ejecutar OCR real en CPU y pruebas opcionales de GPU por separado. Registrar versiones y distinguir motores ausentes de fallos. |

### Ejecución y cierre

- Inventariar y ejecutar las pruebas actuales antes de modificar el editor. Registrar fallos previos y casos omitidos. Usar directorios temporales por prueba, semillas fijas y entornos aislados. Prohibir descargas implícitas durante los tests.
- En cada propuesta de cambio, ejecutar en Windows limpio las suites obligatorias de CPU, análisis estático, tipos, compilación y un recorrido de navegador. Documentar comandos locales equivalentes. En ejecución programada o previa a una versión, ampliar a regresión visual completa, matriz de aceptación y perfiles con motores reales en equipos compatibles.
- Publicar informes de resultados y cobertura por ramas de Python y TypeScript. Fijar la referencia inicial por módulo y evitar retrocesos sin justificación. Cada operación crítica debe cubrir éxito, error y recuperación donde proceda.
- Cerrar al reproducir dos ejecuciones limpias consecutivas sin fallos ni omisiones obligatorias. Demostrar que una alteración intencionada y temporal en la selección, el borrado y la exportación hace fallar sus regresiones respectivas. Retirar las alteraciones y verificar la suite final.

## Fase 12.1 · Preparación de la publicación de código abierto — pendiente

- Revisar derechos y compatibilidad de dependencias, en especial PyMuPDF, recursos, fuentes y modelos opcionales. Acordar la licencia del código, incorporar LICENSE y avisos de terceros y separar los pesos de la distribución.
- Auditar archivos e historial para evitar divulgar secretos, documentos, rutas privadas y datos de pruebas reales. Validar una instalación limpia sin las rutas del equipo del autor.
- Incluir README de instalación, CONTRIBUTING con comandos de prueba, SECURITY para comunicar vulnerabilidades y una guía de versiones. Verificar desde un clon limpio que un colaborador puede ejecutar las pruebas básicas sin GPU ni credenciales.
- Preparar el repositorio y las notas de versión para revisión antes de autorizar su publicación.

Cada fase se inicia con autorización. Los originales, las exportaciones y los archivos de trabajo permanecen en local.
