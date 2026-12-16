import { useRef } from 'react'

export function EditGuide() {
  const dialog = useRef<HTMLDialogElement>(null)
  return <>
    <button className="button" onClick={() => dialog.current?.showModal()}>Cómo editar</button>
    <dialog ref={dialog} aria-labelledby="edit-guide-title">
      <div className="dialog-content edit-guide">
        <div className="panel-title"><h2 id="edit-guide-title">Cómo editar</h2>
          <button className="button" onClick={() => dialog.current?.close()}>Cerrar guía</button></div>
        <dl>
          <dt>Seleccionar, buscar o marcar un párrafo</dt>
          <dd>Si Studio lo pide, pulsa <b>Reconocer texto</b>. Pulsa <b>Seleccionar párrafo</b> y haz clic en el texto, o arrastra sobre varios párrafos. También puedes usar <b>Buscar texto</b>, elegir una coincidencia y pulsar <b>Seleccionar párrafo</b>. Si el OCR agrupa mal el texto, usa <b>Marcar zona</b>, arrastra y pulsa <b>Confirmar zona</b>. Revisa el contorno antes de editar.</dd>
          <dt>Borrar texto y recuperarlo</dt>
          <dd>Pulsa <b>Borrar</b> junto a la selección. Usa <b>Deshacer</b> para recuperar el texto.</dd>
          <dt>Reemplazar conservando el estilo</dt>
          <dd>Pulsa <b>Reemplazar</b>, escribe y elige <b>Previsualizar cambio</b>. Studio estima el estilo del escaneo. Si hace falta, corrígelo en <b>Avanzado</b> y pulsa <b>Aplicar cambio</b>.</dd>
          <dt>Añadir texto en blanco</dt>
          <dd>Pulsa <b>Añadir texto</b>, haz clic en un hueco y escribe. Usa <b>Previsualizar cambio</b> y <b>Aplicar cambio</b> para guardar en el borrador, o <b>Cancelar</b> para salir.</dd>
          <dt>Editar con IA desde el original</dt>
          <dd>Importa el PDF original y elige <b>Editar con IA local</b>. Selecciona un párrafo o marca una zona y pulsa <b>Reemplazar</b>. Escribe «Borra el texto seleccionado y escribe en su lugar [texto nuevo]» y pulsa <b>Interpretar instrucción</b>. Revisa el literal y pulsa <b>Confirmar y ejecutar IA</b>, <b>Ver resultado en la página</b> y <b>Aplicar cambio</b>.</dd>
          <dt>Revisar y exportar</dt>
          <dd>Usa <b>Previsualizar</b> para revisar el borrador. Pulsa <b>Exportar copia</b> y, tras la revisión, <b>Descargar copia</b>. Abre el PDF descargado para comprobarlo.</dd>
        </dl>
      </div>
    </dialog>
  </>
}
