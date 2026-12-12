import { useEffect, useRef, useState } from 'react'
import type { Annotation, DocumentInfo, PageInfo, Rect } from './api'
import { endpoint, exportPdf, getPage, importPdf, kinds } from './api'
import PdfCanvas, { RegionLayer, usePdf } from './PdfCanvas'

const ZOOM_DEFAULT = 100
const MAX_ANNOTATIONS = 100

function sizeLabel(size: number) {
  return size < 1024 * 1024 ? (size / 1024).toFixed(1) + ' KiB' : (size / (1024 * 1024)).toFixed(1) + ' MiB'
}

function errorMessage(error: unknown) {
  if (error instanceof TypeError) return 'No se pudo conectar con el servidor local.'
  return error instanceof Error ? error.message : 'Se produjo un error.'
}

function Inspector({ info, document, page }: { info?: PageInfo; document: DocumentInfo; page: number }) {
  const [panel, setPanel] = useState<'page' | 'document'>('page')
  return <>
    <div className="tabs" aria-label="Panel de información">
      <button className={panel === 'page' ? 'active' : ''} aria-pressed={panel === 'page'} onClick={() => setPanel('page')}>Página</button>
      <button className={panel === 'document' ? 'active' : ''} aria-pressed={panel === 'document'} onClick={() => setPanel('document')}>Documento</button>
    </div>
    {panel === 'page' ? <>
      <div className="panel-title"><h2>Propiedades</h2><span className="pill">{kinds[document.page_types[page - 1]]}</span></div>
      {info ? <>
        <dl className="properties">
          <div><dt>Dimensiones</dt><dd>{Math.round(info.width)} × {Math.round(info.height)} pt</dd></div>
          <div><dt>Rotación</dt><dd>{info.rotation}°</dd></div>
        </dl>
        <details><summary>Bloques de texto <span>{info.blocks.length}</span></summary>
          {info.blocks.length ? info.blocks.map((block, i) => <p className="extracted" key={i}>{block.text}</p>) : <p className="muted small">Sin texto extraíble en esta página.</p>}
        </details>
        <details><summary>Imágenes <span>{info.images.length}</span></summary>
          <ul>{info.images.map((image, i) => <li key={i}>{image.width} × {image.height} px</li>)}</ul>
        </details>
        <details><summary>Fuentes <span>{info.fonts.length}</span></summary>
          <ul>{info.fonts.map((font, i) => <li key={i}>{font.name} <span className="muted">· {font.type}</span></li>)}</ul>
        </details>
      </> : <p className="muted small">Consultando propiedades de página…</p>}
    </> : <>
      <div className="panel-title"><h2>Información</h2><span className="pill">{kinds[document.kind]}</span></div>
      <dl className="properties">
        <div><dt>Archivo</dt><dd>{document.name}</dd></div>
        <div><dt>Páginas</dt><dd>{document.pages}</dd></div>
        <div><dt>Tamaño</dt><dd>{sizeLabel(document.size)}</dd></div>
        {Object.entries({ title: 'Título', author: 'Autor', subject: 'Asunto', creator: 'Aplicación', producer: 'Productor', format: 'Formato' })
          .filter(([key]) => document.metadata[key])
          .map(([key, label]) => <div key={key}><dt>{label}</dt><dd>{document.metadata[key]}</dd></div>)}
        <div><dt>SHA-256</dt><dd><code>{document.sha256}</code></dd></div>
      </dl>
    </>}
  </>
}

export default function App() {
  const [document, setDocument] = useState<DocumentInfo>()
  const [page, setPage] = useState(1)
  const [info, setInfo] = useState<PageInfo>()
  const [zoom, setZoom] = useState(ZOOM_DEFAULT)
  const [fitWidth, setFitWidth] = useState(620)
  const [selecting, setSelecting] = useState(false)
  const [selection, setSelection] = useState<Rect>()
  const [annotations, setAnnotations] = useState<Annotation[]>([])
  const [style, setStyle] = useState<Annotation['style']>('outline')
  const [note, setNote] = useState('')
  const [authorized, setAuthorized] = useState(false)
  const [busy, setBusy] = useState('')
  const [error, setError] = useState('')
  const [status, setStatus] = useState('')
  const [dragging, setDragging] = useState(false)
  const [previewError, setPreviewError] = useState(false)
  const [previewOpen, setPreviewOpen] = useState(false)
  const input = useRef<HTMLInputElement>(null)
  const surface = useRef<HTMLDivElement>(null)
  const dialog = useRef<HTMLDialogElement>(null)
  const id = document?.id
  const { pdf, error: pdfError } = usePdf(id ? endpoint(id) + '/original' : '')
  const visibleAnnotations = annotations.filter((item) => item.page === page)

  useEffect(() => {
    const element = surface.current
    if (!element) return
    const observer = new ResizeObserver(([entry]) => setFitWidth(Math.max(180, Math.min(690, entry.contentRect.width - 44))))
    observer.observe(element)
    return () => observer.disconnect()
  }, [])

  useEffect(() => {
    setInfo(undefined)
    if (!id) return
    const controller = new AbortController()
    void getPage(id, page, controller.signal).then(setInfo).catch((err) => {
      if (!controller.signal.aborted) setError(errorMessage(err))
    })
    return () => controller.abort()
  }, [id, page])

  function navigate(target: number) {
    if (!document || target < 1 || target > document.pages || target === page) return
    setPage(target)
    setSelection(undefined)
    setNote('')
    surface.current?.scrollTo(0, 0)
  }

  async function open(file?: File) {
    if (!file || busy) return
    if (annotations.length && !window.confirm('Abrir otro PDF descartará las anotaciones de este borrador.')) return
    setError('')
    setStatus('')
    setBusy('Importando PDF…')
    try {
      if (!file.name.toLowerCase().endsWith('.pdf')) throw new Error('Selecciona un archivo con extensión .pdf.')
      if (file.size > 50 * 1024 * 1024) throw new Error('El límite por PDF es de 50 MiB.')
      const imported = await importPdf(file)
      setDocument(imported)
      setPage(1)
      setZoom(ZOOM_DEFAULT)
      setAnnotations([])
      setSelection(undefined)
      setSelecting(false)
      setNote('')
      setAuthorized(false)
      setStatus('PDF importado. El original se ha guardado intacto.')
    } catch (err) {
      setError(errorMessage(err))
    } finally { setBusy('') }
  }

  function add() {
    if (!selection || annotations.length >= MAX_ANNOTATIONS) return
    setAnnotations((current) => [...current, { page, rect: selection, style, note: note.trim() }])
    setSelection(undefined)
    setNote('')
    setStatus('Anotación añadida al borrador.')
  }

  async function download() {
    if (!id || !authorized || !annotations.length || busy) return
    setError('')
    setBusy('Generando copia…')
    try {
      const { download: url } = await exportPdf(id, annotations, authorized)
      // Use the attachment name provided by the API without exposing the original path.
      const link = window.document.createElement('a')
      link.href = url
      link.download = ''
      link.click()
      setStatus('Copia modificada generada.')
    } catch (err) { setError(errorMessage(err)) }
    finally { setBusy('') }
  }

  return <div className="studio">
    <header className="app-header">
      <div className="brand"><div className="brand-mark" aria-hidden="true"><i /></div><h1>Local Document Studio</h1></div>
      <div className="header-document">{document?.name ?? 'Espacio de trabajo'}</div>
      <div className="header-actions">
        <span className="local"><i /> Local</span>
        <button className="button" disabled={!!busy} onClick={() => input.current?.click()}><b aria-hidden="true">↑</b> Importar PDF</button>
      </div>
      <input ref={input} hidden type="file" accept=".pdf,application/pdf" aria-label="Archivo PDF"
        onChange={(event) => { void open(event.currentTarget.files?.[0]); event.currentTarget.value = '' }} />
    </header>

    <main className="workspace">
      <aside className="pages pane" aria-label="Navegación de páginas">
        <div className="side-heading"><h2>Páginas</h2>{document && <span>{document.pages}</span>}</div>
        {document ? <div className="page-list">
          {document.page_types.map((kind, index) => <button key={index} className={'page-item ' + (index + 1 === page ? 'current' : '')}
            aria-current={index + 1 === page ? 'page' : undefined} onClick={() => navigate(index + 1)}>
            <span className="page-glyph" aria-hidden="true" /><span>Página {index + 1}<small>{kinds[kind]}</small></span>
          </button>)}
        </div> : <p className="pane-hint">Aquí aparecerán las páginas del PDF.</p>}
      </aside>

      <section className="viewer" aria-label="Visor PDF">
        <div className="toolbar">
          <div className="toolbar-group">
            <button title="Página anterior" aria-label="Página anterior" disabled={!document || page === 1} onClick={() => navigate(page - 1)}>‹</button>
            <span className="page-count">{document ? page + ' / ' + document.pages : '— / —'}</span>
            <button title="Página siguiente" aria-label="Página siguiente" disabled={!document || page === document.pages} onClick={() => navigate(page + 1)}>›</button>
          </div>
          <div className="toolbar-group zoom">
            <button title="Reducir zoom" aria-label="Reducir zoom" disabled={!document || zoom === 50} onClick={() => setZoom(Math.max(50, zoom - 25))}>−</button>
            <button title="Restablecer zoom" aria-label={'Restablecer zoom. Actual ' + zoom + '%'} disabled={!document} onClick={() => setZoom(ZOOM_DEFAULT)}>{zoom}%</button>
            <button title="Ampliar zoom" aria-label="Ampliar zoom" disabled={!document || zoom === 200} onClick={() => setZoom(Math.min(200, zoom + 25))}>+</button>
          </div>
          <button className={'select-button ' + (selecting ? 'active' : '')} aria-pressed={selecting} disabled={!pdf}
            onClick={() => { setSelecting(!selecting); setSelection(undefined) }}><span aria-hidden="true" /> Seleccionar región</button>
          <button className="preview-button" disabled={!pdf}
            onClick={() => { setPreviewError(false); setPreviewOpen(true); dialog.current?.showModal() }}>Previsualizar</button>
        </div>

        <div ref={surface} className={'surface ' + (dragging ? 'dragging' : '')}
          onDragOver={(event) => { event.preventDefault(); setDragging(true) }}
          onDragLeave={(event) => { if (!event.currentTarget.contains(event.relatedTarget as Node | null)) setDragging(false) }}
          onDrop={(event) => { event.preventDefault(); setDragging(false); void open(event.dataTransfer.files[0]) }}>
          {!document ? <div className="empty">
            <div className="empty-art" aria-hidden="true"><div className="art-page back" /><div className="art-page front"><i /><i /><i /><b>PDF</b></div></div>
            <h2>Abre un PDF para empezar</h2>
            <p>Arrastra un archivo al visor o selecciónalo en tu equipo.</p>
            <button className="button primary" disabled={!!busy} onClick={() => input.current?.click()}>Seleccionar PDF</button>
            <small>Hasta 50 MiB · 250 páginas</small>
          </div> : pdf && !pdfError
            ? <div className="paper-wrap"><PdfCanvas pdf={pdf} page={page} width={fitWidth * zoom / 100}
                selecting={selecting} selection={selection} annotations={visibleAnnotations} onSelect={setSelection} /></div>
            : <p className={pdfError ? 'error viewer-status' : 'muted viewer-status'} role={pdfError ? 'alert' : 'status'}>{pdfError || 'Abriendo documento…'}</p>}
        </div>
      </section>

      <aside className="inspector pane" aria-label="Inspector documental">
        {document ? <>
          <Inspector info={info} document={document} page={page} />
          <section className="annotations">
            <div className="panel-title"><h2>Anotaciones</h2><span className="pill">{annotations.length}</span></div>
            {selection ? <div className="annotation-form">
              <label>Estilo<select value={style} onChange={(event) => setStyle(event.target.value as Annotation['style'])}><option value="outline">Contorno</option><option value="highlight">Resaltado</option></select></label>
              <label>Nota opcional<textarea rows={2} maxLength={1000} value={note} onChange={(event) => setNote(event.target.value)} /></label>
              <button className="button" disabled={annotations.length >= MAX_ANNOTATIONS} onClick={add}>Añadir anotación</button>
            </div> : <p className="muted small">{selecting ? 'Arrastra sobre la página para delimitar una región.' : 'Usa «Seleccionar región» para anotar la página.'}</p>}
            {annotations.length >= MAX_ANNOTATIONS && <p className="muted small">Límite de 100 anotaciones por copia.</p>}
            {annotations.map((item, index) => <div className="annotation-row" key={index}>
              <button className="annotation-jump" onClick={() => navigate(item.page)}>{item.style === 'outline' ? 'Contorno' : 'Resaltado'} · pág. {item.page}</button>
              <button aria-label={'Quitar anotación ' + (index + 1)} title="Quitar anotación"
                onClick={() => setAnnotations((current) => current.filter((_, n) => n !== index))}>×</button>
              {item.note && <small>{item.note}</small>}
            </div>)}
          </section>
          <section className="export-panel">
            <h2>Exportación</h2>
            {document.signature_flags > 0 && <p className="small warning">El PDF tiene indicadores de firma. La copia modificada no conserva su validez.</p>}
            <label className="check"><input type="checkbox" checked={authorized} onChange={(event) => setAuthorized(event.target.checked)} /> Tengo permiso para anotar y exportar esta copia.</label>
            <button className="button primary" disabled={!authorized || !annotations.length || !!busy} onClick={() => void download()}>Exportar copia</button>
            <small className="muted">La copia llevará una marca visible en cada página.</small>
          </section>
        </> : <><div className="side-heading"><h2>Inspector</h2></div><p className="pane-hint">Importa un documento para consultar sus propiedades y preparar una copia anotada.</p></>}
      </aside>
    </main>

    <footer className="status-bar">
      <span>{document ? 'Original preservado' : 'Sin documento abierto'}</span>
      {error ? <span className="error" role="alert">{error}</span> : <span role="status">{busy || status}</span>}
      <span>{document ? sizeLabel(document.size) + ' · PDF' : 'Almacenamiento local'}</span>
    </footer>

    <dialog ref={dialog} onClose={() => setPreviewOpen(false)} onClick={(event) => { if (event.target === event.currentTarget) dialog.current?.close() }}>
      <div className="dialog-content">
        <div className="panel-title"><h2>Previsualización · página {page}</h2><button className="button" onClick={() => dialog.current?.close()}>Cerrar</button></div>
        {id && <div className="preview-paper">
          <img src={previewOpen ? endpoint(id) + '/pages/' + page + '/preview' : undefined}
            alt={'Vista previa de la página ' + page} onError={() => setPreviewError(true)} />
          {!previewError && <><RegionLayer annotations={visibleAnnotations} />
          {annotations.length > 0 && <span className="preview-stamp">COPIA MODIFICADA</span>}</>}
        </div>}
        {previewError && <p className="error" role="alert">No se pudo generar la previsualización.</p>}
      </div>
    </dialog>
  </div>
}
