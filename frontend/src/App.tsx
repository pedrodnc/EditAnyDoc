import { VisualStudio } from './VisualStudio'
import { RestorationPanel } from './RestorationPanel'
import { useEffect, useRef, useState } from 'react'
import type { Annotation, DocumentInfo, PageInfo, Rect } from './api'
import { endpoint, exportPdf, getDocument, getPage, importPdf, kinds, workingPreview } from './api'
import { OcrPanel, TemplateEditor } from './DocumentTools'
import { activeKey, initialTypography, listDrafts, loadDraft, move, newDraft, record, saveDraft } from './drafts'
import type { Draft, Operations } from './drafts'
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

function Inspector({ info, document, page, onBlock }: { info?: PageInfo; document: DocumentInfo; page: number; onBlock: (rect: Rect, text: string) => void }) {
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
          {info.blocks.length ? info.blocks.map((block, i) => <div key={i}>
            <button className="block-detected extracted" onClick={() => onBlock(block.rect, block.text)}>{block.text}</button>
            <p className="small muted">{block.typography.map((face) => face.font + ' · ' + face.size + ' pt · ' + face.color).join(' / ')}</p>
          </div>) : <p className="muted small">Sin texto extraíble en esta página.</p>}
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
  const [module, setModule] = useState<'documents' | 'visual'>('documents')
  const [document, setDocument] = useState<DocumentInfo>()
  const [draft, setDraft] = useState<Draft>()
  const [draftList, setDraftList] = useState<{id: string; name: string}[]>([])
  const [saveError, setSaveError] = useState('')
  const [info, setInfo] = useState<PageInfo>()
  const [fitWidth, setFitWidth] = useState(620)
  const [selecting, setSelecting] = useState(false)
  const [regions, setRegions] = useState<Rect[]>([])
  const [templateAuthorized, setTemplateAuthorized] = useState(false)
  const [authorized, setAuthorized] = useState(false)
  const [busy, setBusy] = useState('')
  const [error, setError] = useState('')
  const [status, setStatus] = useState('')
  const [dragging, setDragging] = useState(false)
  const [previewError, setPreviewError] = useState(false)
  const [previewOpen, setPreviewOpen] = useState(false)
  const [comparison, setComparison] = useState('')
  const [previewIssue, setPreviewIssue] = useState('')
  const [previewBusy, setPreviewBusy] = useState(false)
  const previewVersion = useRef(0)
  const input = useRef<HTMLInputElement>(null)
  const surface = useRef<HTMLDivElement>(null)
  const dialog = useRef<HTMLDialogElement>(null)
  const id = document?.id
  const page = draft?.page ?? 1
  const zoom = draft?.zoom ?? ZOOM_DEFAULT
  const selection = draft?.selection
  const annotations = draft?.current.annotations ?? []
  const blocks = draft?.current.blocks ?? []
  const style = draft?.style ?? 'outline'
  const note = draft?.note ?? ''
  const options = { annotations, blocks, authorized, template_authorized: templateAuthorized }
  const hasChanges = annotations.length + blocks.length > 0
  const copyReady = hasChanges && authorized && (!blocks.length || templateAuthorized)

  function update(patch: Partial<Draft>) {
    setDraft((current) => current && { ...current, ...patch })
  }

  function change(label: string, patch: (ops: Operations) => Operations, view: Partial<Draft> = {}) {
    setDraft((current) => current && { ...record(current, label, patch(current.current)), ...view })
  }

  useEffect(() => {
    const controller = new AbortController()
    try {
      setDraftList(listDrafts())
      const last = localStorage.getItem(activeKey)
      const saved = last && loadDraft(last)
      if (saved) {
        setBusy('Recuperando borrador…')
        void getDocument(saved.id).then((value) => {
          if (controller.signal.aborted) return
          setDocument(value)
          setDraft(saved)
        }).catch((failure) => {
          if (!controller.signal.aborted) setError(errorMessage(failure))
        }).finally(() => { if (!controller.signal.aborted) setBusy('') })
      }
    } catch { setSaveError('No se pudieron leer los borradores locales.') }
    return () => controller.abort()
  }, [])

  useEffect(() => {
    if (!draft) return
    try {
      saveDraft(draft)
      setDraftList(listDrafts())
      setSaveError('')
    } catch { setSaveError('No se pudo guardar el borrador local. Comprueba el espacio disponible.') }
  }, [draft])

  useEffect(() => () => { if (comparison) URL.revokeObjectURL(comparison) }, [comparison])

  async function reopen(target: string) {
    if (!target || busy) return
    setBusy('Recuperando borrador…')
    setError('')
    setStatus('')
    try {
      const restored = loadDraft(target)
      if (!restored) throw new Error('El borrador local no está disponible.')
      const value = await getDocument(restored.id)
      setDraft(restored)
      setDocument(value)
      setSelecting(false)
      setAuthorized(false)
      setTemplateAuthorized(false)
      setRegions([])
      setStatus('Borrador recuperado.')
    } catch (failure) { setError(errorMessage(failure)) }
    finally { setBusy('') }
  }

  async function preview() {
    setPreviewError(false)
    setComparison('')
    setPreviewIssue('')
    setPreviewOpen(true)
    dialog.current?.showModal()
    if (!id || !copyReady) return
    const version = ++previewVersion.current
    setPreviewBusy(true)
    try {
      const image = await workingPreview(id, page, options)
      if (version === previewVersion.current) setComparison(URL.createObjectURL(image))
    } catch (failure) {
      if (version === previewVersion.current) setPreviewIssue(errorMessage(failure))
    } finally {
      if (version === previewVersion.current) setPreviewBusy(false)
    }
  }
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
    update({ page: target, selection: undefined, editing: undefined, note: '', typography: initialTypography })
    surface.current?.scrollTo(0, 0)
  }

  async function open(file?: File) {
    if (!file || busy) return
    setError('')
    setStatus('')
    setBusy('Importando PDF…')
    try {
      if (!file.name.toLowerCase().endsWith('.pdf')) throw new Error('Selecciona un archivo con extensión .pdf.')
      if (file.size > 50 * 1024 * 1024) throw new Error('El límite por PDF es de 50 MiB.')
      const imported = await importPdf(file)
      setDocument(imported)
      setDraft(newDraft(imported))
      setSelecting(false)
      setAuthorized(false)
      setTemplateAuthorized(false)
      setRegions([])
      setStatus('PDF importado. El original se ha guardado intacto.')
    } catch (err) {
      setError(errorMessage(err))
    } finally { setBusy('') }
  }

  function add() {
    if (!selection || annotations.length >= MAX_ANNOTATIONS) return
    const entry: Annotation = { page, rect: selection, style, note: note.trim() }
    change('Añadir anotación', (ops) => ({ ...ops, annotations: [...ops.annotations, entry] }), { selection: undefined, note: '', editing: undefined })
    setStatus('Anotación añadida al borrador.')
  }

  function saveBlock() {
    if (!draft || !selection || !templateAuthorized) return
    const block = { page, rect: selection, ...draft.typography }
    const editing = draft.editing
    change(editing === undefined ? 'Añadir bloque' : 'Editar bloque', (ops) => ({
      ...ops, blocks: editing === undefined ? [...ops.blocks, block] : ops.blocks.map((item, index) => index === editing ? block : item),
    }), { editing: undefined, selection: undefined, typography: initialTypography })
  }

  function editBlock(index: number) {
    const { page: target, rect, ...typography } = blocks[index]
    update({ page: target, selection: rect, editing: index, typography })
  }

  async function download() {
    if (!id || !copyReady || busy) return
    setError('')
    setBusy('Generando copia…')
    try {
      const { id: exportId, download: url } = await exportPdf(id, options)
      update({ lastExport: exportId })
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
      <nav className="module-nav" aria-label="Módulos">
        <button className="button" aria-pressed={module === 'documents'} onClick={() => setModule('documents')}>Documentos</button>
        <button className="button" aria-pressed={module === 'visual'} onClick={() => setModule('visual')}>Estudio IA</button>
      </nav>
      <div className="header-actions" style={module === 'visual' ? { visibility: 'hidden' } : undefined}>
        {!!draftList.length && <select aria-label="Borradores locales" className="draft-picker" value={id ?? ''} disabled={!!busy}
          onChange={(event) => void reopen(event.target.value)}>
          <option value="" disabled>Borradores locales</option>
          {draftList.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
        </select>}
        <span className="local"><i /> Local</span>
        <button className="button" disabled={!!busy} onClick={() => input.current?.click()}><b aria-hidden="true">↑</b> Importar PDF</button>
      </div>
      <input ref={input} hidden type="file" accept=".pdf,application/pdf" aria-label="Archivo PDF"
        onChange={(event) => { void open(event.currentTarget.files?.[0]); event.currentTarget.value = '' }} />
    </header>

    <main className="workspace" hidden={module !== 'documents'}>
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
            <button title="Reducir zoom" aria-label="Reducir zoom" disabled={!document || zoom === 50} onClick={() => update({ zoom: Math.max(50, zoom - 25) })}>−</button>
            <button title="Restablecer zoom" aria-label={'Restablecer zoom. Actual ' + zoom + '%'} disabled={!document} onClick={() => update({ zoom: ZOOM_DEFAULT })}>{zoom}%</button>
            <button title="Ampliar zoom" aria-label="Ampliar zoom" disabled={!document || zoom === 200} onClick={() => update({ zoom: Math.min(200, zoom + 25) })}>+</button>
          </div>
          <button className={'select-button ' + (selecting ? 'active' : '')} aria-pressed={selecting} disabled={!pdf}
            onClick={() => { setSelecting(!selecting); update({ selection: undefined, editing: undefined, typography: initialTypography }) }}><span aria-hidden="true" /> Seleccionar región</button>
          <button className="preview-button" disabled={!pdf}
            onClick={() => void preview()}>Previsualizar</button>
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
                selecting={selecting} selection={selection} annotations={visibleAnnotations}
                ocr={regions} blocks={blocks.filter((item) => item.page === page).map((item) => item.rect)}
                onSelect={(rect) => update({ selection: rect, editing: undefined })} /></div>
            : <p className={pdfError ? 'error viewer-status' : 'muted viewer-status'} role={pdfError ? 'alert' : 'status'}>{pdfError || 'Abriendo documento…'}</p>}
        </div>
      </section>

      <aside className="inspector pane" aria-label="Inspector documental">
        {document &&
          <Inspector info={info} document={document} page={page} onBlock={(rect, text) =>
            update({ selection: rect, typography: { ...initialTypography, text: text.trimEnd() }, editing: undefined })} />}
        <RestorationPanel documentId={document?.id} page={page} />
        {document ? <>
          <OcrPanel key={document.id} id={document.id} page={page} corrections={draft?.current.corrections ?? {}} onRegions={setRegions}
            exportId={draft?.lastExport} language={draft?.ocrLanguages?.[page] ?? 'es'}
            onLanguage={(language) => update({ ocrLanguages: { ...draft?.ocrLanguages, [page]: language } })}
            onCorrect={(key, text) => change('Revisar transcripción OCR', (ops) => ({ ...ops, corrections: { ...ops.corrections, [key]: text } }))} />
          <section className="annotations">
            <label className="check"><input type="checkbox" checked={templateAuthorized} onChange={(event) => setTemplateAuthorized(event.target.checked)} />
              Esta plantilla es propia o tengo permiso para editar su contenido.</label>
          </section>
          <TemplateEditor value={draft?.typography ?? initialTypography} editing={draft?.editing}
            allowed={templateAuthorized} blocks={blocks} active={!!selection}
            onChange={(typography) => update({ typography })} onSave={saveBlock} onEdit={editBlock}
            onRemove={(index) => change('Quitar bloque', (ops) => ({ ...ops, blocks: ops.blocks.filter((_, n) => n !== index) }),
              { editing: undefined, selection: undefined, typography: initialTypography })} />
          <section className="annotations">
            <div className="panel-title"><h2>Anotaciones</h2><span className="pill">{annotations.length}</span></div>
            {selection ? <div className="annotation-form">
              <label>Estilo<select value={style} onChange={(event) => update({ style: event.target.value as Annotation['style'] })}><option value="outline">Contorno</option><option value="highlight">Resaltado</option></select></label>
              <label>Nota opcional<textarea rows={2} maxLength={1000} value={note} onChange={(event) => update({ note: event.target.value })} /></label>
              <button className="button" disabled={annotations.length >= MAX_ANNOTATIONS} onClick={add}>Añadir anotación</button>
            </div> : <p className="muted small">{selecting ? 'Arrastra sobre la página para delimitar una región.' : 'Usa «Seleccionar región» para anotar la página.'}</p>}
            {annotations.length >= MAX_ANNOTATIONS && <p className="muted small">Límite de 100 anotaciones por copia.</p>}
            {annotations.map((item, index) => <div className="annotation-row" key={index}>
              <button className="annotation-jump" onClick={() => navigate(item.page)}>{item.style === 'outline' ? 'Contorno' : 'Resaltado'} · pág. {item.page}</button>
              <button aria-label={'Quitar anotación ' + (index + 1)} title="Quitar anotación"
                onClick={() => change('Quitar anotación', (ops) => ({ ...ops, annotations: ops.annotations.filter((_, n) => n !== index) }))}>×</button>
              {item.note && <small>{item.note}</small>}
            </div>)}
          </section>
          <section className="annotations">
            <div className="panel-title"><h2>Historial del borrador</h2></div>
            <div className="history-buttons">
              <button className="button" disabled={!draft?.past.length} onClick={() => setDraft((value) => value && move(value, true))}>Deshacer</button>
              <button className="button" disabled={!draft?.future.length} onClick={() => setDraft((value) => value && move(value, false))}>Rehacer</button>
            </div>
            {draft?.past.length ? <ol className="small">{draft.past.map((entry, index) => <li key={index}>{entry.label}</li>)}</ol>
              : <p className="small muted">Aún no hay operaciones guardadas.</p>}
          </section>
          <section className="export-panel">
            <h2>Exportación</h2>
            {document.signature_flags > 0 && <p className="small warning">El PDF tiene indicadores de firma. La copia modificada no conserva su validez.</p>}
            <label className="check"><input type="checkbox" checked={authorized} onChange={(event) => setAuthorized(event.target.checked)} /> Tengo permiso para modificar y exportar esta copia.</label>
            <button className="button primary" disabled={!copyReady || !!busy} onClick={() => void download()}>Exportar copia</button>
            <small className="muted">La copia llevará una marca visible en cada página.</small>
          </section>
        </> : <><div className="side-heading"><h2>Inspector</h2></div><p className="pane-hint">Importa un documento para consultar sus propiedades y preparar una copia anotada.</p></>}
      </aside>
    </main>

    <VisualStudio visible={module === 'visual'} />
    {module === 'visual' ? <footer className="status-bar"><span>Almacenamiento local</span></footer> :
    <footer className="status-bar">
      <span title={document?.name}>{document ? document.name + ' · Original preservado' : 'Sin documento abierto'}</span>
      {error || saveError ? <span className="error" role="alert">{error || saveError}</span> : <span role="status">{busy || status}</span>}
      <span>{document ? sizeLabel(document.size) + ' · PDF' : 'Almacenamiento local'}</span>
    </footer>}

    <dialog ref={dialog} onClose={() => { previewVersion.current++; setPreviewOpen(false); setComparison(''); setPreviewBusy(false) }} onClick={(event) => { if (event.target === event.currentTarget) dialog.current?.close() }}>
      <div className="dialog-content">
        <div className="panel-title"><h2>Previsualización · página {page}</h2><button className="button" onClick={() => dialog.current?.close()}>Cerrar</button></div>
        {id && <div className={comparison ? 'comparison' : ''}><figure>
          {comparison && <figcaption>Original</figcaption>}
          <div className="preview-paper">
          <img src={previewOpen ? endpoint(id) + '/pages/' + page + '/preview' : undefined}
            alt={'Vista previa de la página ' + page} onError={() => setPreviewError(true)} />
          {!comparison && !previewError && <RegionLayer annotations={visibleAnnotations} ocr={regions} />}
          </div></figure>
          {comparison && <figure><figcaption>Copia de trabajo validada</figcaption>
            <div className="preview-paper"><img src={comparison} alt="Copia de trabajo de la página" /></div>
          </figure>}
        </div>}
        {previewBusy && <p role="status">Comprobando texto, regiones y procedencia…</p>}
        {previewIssue && <p className="error" role="alert">{previewIssue}</p>}
        {hasChanges && !copyReady && <p className="small muted">Confirma los permisos de exportación para comparar con la copia de trabajo.</p>}
        {previewError && <p className="error" role="alert">No se pudo generar la previsualización.</p>}
      </div>
    </dialog>
  </div>
}
