import { reviewDirectPage, useLocalized } from './useLocalized'
import type { DirectReport, PreparedPatch } from './useLocalized'
import { areaIssue } from './AreaEditPanel'
import LocalInspector from './LocalInspector'
import { ArtifactWorkspace } from './ArtifactWorkspace'
import type { ImageSource, PageChoice } from './ArtifactWorkspace'
import { ResourceStatus } from './ResourceStatus'
import { VisualStudio } from './VisualStudio'
import { RestorationPanel } from './RestorationPanel'
import { useEffect, useRef, useState } from 'react'
import type { Annotation, DocumentInfo, PageInfo, Rect } from './api'
import { endpoint, exportPdf, getDocument, getPage, importPdf, kinds, workingPreview } from './api'
import { TemplateEditor } from './DocumentTools'
import DirectTextLayer from './DirectTextLayer'
import { useDirectOcr } from './useDirectOcr'
import { OcrPanel } from './OcrPanel'
import { EditGuide } from './EditGuide'
import { HintButton } from './HintButton'
import { activeKey, initialTypography, listDrafts, loadDraft, move, newDraft, record, saveDraft } from './drafts'
import type { Draft, Operations } from './drafts'
import PdfCanvas, { RegionLayer, usePdf } from './PdfCanvas'

const ZOOM_DEFAULT = 100
const MAX_ANNOTATIONS = 100
const directRoutes: Record<DirectReport['route'], string> = {
  localized: 'Escaneo por región',
  stencil: 'Escaneo por región · máscaras del original',
  page: 'Página como imagen',
  text: 'Texto PDF',
}

function sizeLabel(size: number) {
  return size < 1024 * 1024 ? (size / 1024).toFixed(1) + ' KiB' : (size / (1024 * 1024)).toFixed(1) + ' MiB'
}

function errorMessage(error: unknown) {
  if (error instanceof TypeError) return 'No se pudo conectar con el servidor local.'
  return error instanceof Error ? error.message : 'Se produjo un error.'
}

function Inspector({ info, document, page, onBlock }: { info?: PageInfo; document: DocumentInfo; page: number; onBlock: (rect: Rect, text: string) => void }) {
  const [panel, setPanel] = useState<'page' | 'document'>('page')
  const [copyStatus, setCopyStatus] = useState('')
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
        {(document.page_types[page - 1] === 'ocr_layer' || document.page_types[page - 1] === 'scanned') &&
          <p className="small muted">{info.blocks.length ? 'La capa de texto es invisible. La imagen contiene el texto visible.' :
            'La página contiene una imagen. Usa OCR para extraer su texto.'}</p>}
        <details><summary>Bloques de texto <span>{info.blocks.length}</span></summary>
          {!!info.blocks.length && <button className="button" onClick={() => void navigator.clipboard
            .writeText(info.blocks.map((block) => block.text).join('\n\n'))
            .then(() => setCopyStatus('Texto PDF copiado.')).catch(() => setCopyStatus('No se pudo copiar.'))}>Copiar texto PDF</button>}
          {copyStatus && <p role="status" className="small">{copyStatus}</p>}
          {info.blocks.length ? info.blocks.map((block, i) => <div key={i}>
            {block.contains_hidden
              ? <><p className="small extracted">{block.text}</p><small className="muted">Contiene texto invisible</small></>
              : <button className="block-detected extracted" onClick={() => onBlock(block.rect, block.text)}>{block.text}</button>}
            {block.text_lines.length > 1 && block.text_lines.some((line) => !line.contains_hidden) &&
              <details><summary>Seleccionar línea</summary>
                {block.text_lines.map((line, index) => !line.contains_hidden && <button key={index} className="block-detected"
                  onClick={() => onBlock(line.rect, line.text)}>{line.text}</button>)}
              </details>}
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
  const [module, setModule] = useState<'documents' | 'visual' | 'artifacts' | 'restoration'>('documents')
  const [pages, setPages] = useState<PageChoice[]>([])
  const [visualImage, setVisualImage] = useState<ImageSource>()
  const [restorationImage, setRestorationImage] = useState<ImageSource>()
  const [document, setDocument] = useState<DocumentInfo>()
  const [draft, setDraft] = useState<Draft>()
  const [draftList, setDraftList] = useState<{id: string; name: string}[]>([])
  const [saveError, setSaveError] = useState('')
  const [info, setInfo] = useState<PageInfo>()
  const [fitWidth, setFitWidth] = useState(620)
  const [selecting, setSelecting] = useState(false)
  const [regions, setRegions] = useState<Rect[]>([])
  const [addingText, setAddingText] = useState<false | 'area' | 'legacy'>(false)
  const [areaControls, setAreaControls] = useState<HTMLDivElement | null>(null)
  const [areaPending, setAreaPending] = useState(false)
  const [aiMode, setAiMode] = useState(false)
  const [busy, setBusy] = useState('')
  const [error, setError] = useState('')
  const [status, setStatus] = useState('')
  const [dragging, setDragging] = useState(false)
  const [previewError, setPreviewError] = useState(false)
  const [previewOpen, setPreviewOpen] = useState(false)
  const [comparison, setComparison] = useState('')
  const [previewIssue, setPreviewIssue] = useState('')
  const [previewBusy, setPreviewBusy] = useState(false)
  const [copyReview, setCopyReview] = useState<Record<number, DirectReport>>()
  const [reviewError, setReviewError] = useState('')
  const [copyError, setCopyError] = useState('')
  const reviewRequest = useRef<AbortController>(null)
  const previewRequest = useRef<AbortController>(null)
  const [live, setLive] = useState(true)
  const [liveResult, setLiveResult] = useState<{ key: string; url?: string; issue?: string }>()
  const input = useRef<HTMLInputElement>(null)
  const surface = useRef<HTMLDivElement>(null)
  const dialog = useRef<HTMLDialogElement>(null)
  const exportDialog = useRef<HTMLDialogElement>(null)
  const id = document?.id
  const page = draft?.page ?? 1
  const directMode = draft?.directMode === true
  const scanMode = directMode || aiMode
  const scanned = !!document && document.page_types[page - 1] !== 'native'
  const directPages = draft?.current.directText
  const directPage = directPages?.[page]
  const directText = Object.fromEntries(Object.entries(directPages ?? {}).filter(([, item]) =>
    Object.keys(item.lines).length || item.areas?.length || item.additions.some((addition) => addition.text.trim())))
  const hasDirectEdits = Object.keys(directText).length > 0
  const directOcr = useDirectOcr(id, page, directPage?.language ?? draft?.ocrLanguages?.[page] ?? 'es', scanned || scanMode || !!directPage)
  const rawOcr = directOcr.result
  const directResult = rawOcr?.layout ? rawOcr as typeof rawOcr & { layout: NonNullable<typeof rawOcr.layout> } : undefined
  const sourceChanged = !!directResult && !!directPage && directResult.layout.id !== directPage.source
  const editReady = !!directResult && !sourceChanged
  const [preparedDirect, setPreparedDirect] = useState<PreparedPatch>()
  const local = useLocalized(id, page, editReady ? directPage : undefined, preparedDirect)
  const [compareOriginal, setCompareOriginal] = useState(false)
  useEffect(() => setCompareOriginal(false), [directPage, scanMode, page, id])
  const zoom = draft?.zoom ?? ZOOM_DEFAULT
  const selection = draft?.selection
  const annotations = draft?.current.annotations ?? []
  const blocks = draft?.current.blocks ?? []
  const style = draft?.style ?? 'outline'
  const note = draft?.note ?? ''
  const options = { annotations, blocks, directText }
  const editing = draft?.editing
  const typography = draft?.typography
  const originalBlock = editing === undefined ? undefined : blocks[editing]
  const dirty = !!(selection && typography?.text.trim() &&
    (originalBlock ? Object.entries(typography).some(([key, value]) => originalBlock[key as keyof typeof typography] !== value) ||
      selection.some((edge, index) => edge !== originalBlock.rect[index]) : draft?.editTouched !== false))
  const editingBlocks = dirty && selection && typography
    ? editing === undefined ? [...blocks, { page, rect: selection, ...typography }]
      : blocks.map((block, index) => index === editing ? { page, rect: selection, ...typography } : block)
    : blocks
  const liveOptions = { annotations: annotations.filter((item) => item.page === page),
    blocks: editingBlocks.filter((item) => item.page === page) }
  const previewOptions = {
    ...liveOptions,
    directText: directText[page] ? { [page]: directText[page] } : {},
  }
  const pageHasPreviewChanges = !!(previewOptions.annotations.length ||
    previewOptions.blocks.length || previewOptions.directText[page])
  const liveKey = live && id && module === 'documents' && liveOptions.blocks.length
    ? JSON.stringify(liveOptions) : ''
  const currentLiveKey = liveKey ? id + ':' + page + ':' + liveKey : ''
  const currentLive = liveResult?.key === currentLiveKey ? liveResult : undefined

  useEffect(() => {
    if (!id || !liveKey) return
    const active = new AbortController()
    let url = ''
    const timer = window.setTimeout(() => {
      void workingPreview(id, page, JSON.parse(liveKey), active.signal).then((image) => {
        if (active.signal.aborted) return
        url = URL.createObjectURL(image)
        setLiveResult({ key: currentLiveKey, url })
      }).catch((failure) => {
        if (!active.signal.aborted) setLiveResult({ key: currentLiveKey, issue: errorMessage(failure) })
      })
    }, 280)
    return () => {
      window.clearTimeout(timer)
      active.abort()
      if (url) URL.revokeObjectURL(url)
    }
  }, [id, page, liveKey, currentLiveKey])

  function update(patch: Partial<Draft>) {
    setDraft((current) => current && { ...current, ...patch })
  }

  function change(label: string, patch: (ops: Operations) => Operations, view: Partial<Draft> = {}) {
    setDraft((current) => current && { ...record(current, label, patch(current.current)), ...view })
  }

  function correctTranscript(key: string, text: string) {
    change('Revisar transcripción OCR', ops => ({ ...ops, corrections: { ...ops.corrections, [key]: text } }))
  }

  function history(undo: boolean) {
    if (!(undo ? draft?.past.length : draft?.future.length)) return
    setDraft((current) => current && move(current, undo))
    setStatus(undo ? 'Último cambio deshecho.' : 'Cambio recuperado en el borrador.')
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
      setRegions([])
      setStatus('Borrador recuperado.')
    } catch (failure) { setError(errorMessage(failure)) }
    finally { setBusy('') }
  }

  async function preview() {
    previewRequest.current?.abort()
    setPreviewError(false)
    setComparison('')
    setPreviewIssue('')
    setPreviewOpen(true)
    dialog.current?.showModal()
    if (!id || !pageHasPreviewChanges) return
    const request = new AbortController()
    previewRequest.current = request
    setPreviewBusy(true)
    try {
      const image = await workingPreview(id, page, previewOptions, request.signal)
      if (!request.signal.aborted) setComparison(URL.createObjectURL(image))
    } catch (failure) {
      if (!request.signal.aborted) setPreviewIssue(errorMessage(failure))
    } finally {
      if (!request.signal.aborted) setPreviewBusy(false)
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
    void getPage(id, page, controller.signal).then((value) => {
      if (!controller.signal.aborted) setInfo(value)
    }).catch((err) => {
      if (!controller.signal.aborted) setError(errorMessage(err))
    })
    return () => controller.abort()
  }, [id, page])

  function navigate(target: number) {
    if (!document || target < 1 || target > document.pages || target === page) return
    setAddingText(false)
    setDraft((current) => {
      if (!current) return current
      const { [target]: next, ...pending } = current.pending ?? {}
      if (dirty && current.selection) pending[page] = {
        selection: current.selection, typography: current.typography, replaces: originalBlock?.rect,
      }
      const replaces = next?.replaces
      const index = replaces && current.current.blocks.findIndex((block) =>
        block.page === target && block.rect.every((edge, i) => edge === replaces[i]))
      return { ...current, pending, page: target, selection: next?.selection,
        editing: index !== undefined && index >= 0 ? index : undefined, note: '',
        typography: next?.typography ?? initialTypography, editTouched: !!next }
    })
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
      setAiMode(false)
      setAddingText(false)
      setSelecting(false)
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
    if (!draft || !selection) return
    const block = { page, rect: selection, ...draft.typography }
    const editing = draft.editing
    change(editing === undefined ? 'Añadir bloque' : 'Editar bloque', (ops) => ({
      ...ops, blocks: editing === undefined ? [...ops.blocks, block] : ops.blocks.map((item, index) => index === editing ? block : item),
    }), { editing: undefined, selection: undefined, typography: initialTypography })
  }

  function editBlock(index: number) {
    const { page: target, rect, ...typography } = blocks[index]
    setDraft((current) => {
      if (!current) return current
      const { [target]: next, ...pending } = current.pending ?? {}
      if (target !== page && dirty && current.selection) pending[page] = {
        selection: current.selection, typography: current.typography, replaces: originalBlock?.rect,
      }
      if (next && !next.replaces?.every((edge, i) => edge === rect[i])) pending[target] = next
      return { ...current, pending, page: target, selection: next && !pending[target] ? next.selection : rect,
        editing: index, typography: next && !pending[target] ? next.typography : typography,
        editTouched: !!next && !pending[target] }
    })
  }

  const pendingText = !!Object.keys(draft?.pending ?? {}).length
  const exportBlock = areaPending ? 'Pulsa «Aplicar cambio» o cancela la edición en curso.'
    : dirty ? 'Guarda el bloque actual en Texto o cancela su edición.'
      : pendingText ? 'Vuelve a las páginas con «Texto pendiente» y guarda o cancela sus bloques.' : busy
  const reviewHasIssues = Object.values(copyReview ?? {}).some(report => report.issues.length)

  async function reviewCopy() {
    if (!id || exportBlock) return
    if (!hasDirectEdits) {
      await download()
      return
    }
    if (!exportDialog.current?.open) exportDialog.current?.showModal()
    reviewRequest.current?.abort()
    const request = new AbortController()
    reviewRequest.current = request
    setCopyReview(undefined)
    setCopyError('')
    setReviewError('')
    const reports: Record<number, DirectReport> = {}
    for (const [number, operation] of Object.entries(directText)) {
      try {
        const { route, losses, issues } = Number(number) === page && local.patch
          ? local.patch : await reviewDirectPage(id, Number(number), operation, request.signal)
        if (request.signal.aborted) return
        reports[Number(number)] = { route, losses, issues }
      } catch (failure) {
        if (!request.signal.aborted) setReviewError('Página ' + number + '. ' + errorMessage(failure))
        return
      }
    }
    setCopyReview(reports)
  }

  async function download() {
    if (!id || exportBlock || (hasDirectEdits && (!copyReview || reviewHasIssues))) return
    setError('')
    setCopyError('')
    setStatus('')
    setBusy('Generando copia…')
    try {
      const { id: exportId, download: url } = await exportPdf(id, options)
      update({ lastExport: exportId })
      // Use the attachment name provided by the API without exposing the original path.
      const link = window.document.createElement('a')
      link.href = url
      link.download = ''
      link.click()
      setStatus('Exportación completada.')
      exportDialog.current?.close()
    } catch (err) {
      if (exportDialog.current?.open) setCopyError(errorMessage(err))
      else setError(errorMessage(err))
    }
    finally { setBusy('') }
  }

  return <div className="studio" onKeyDown={(event) => {
    if (module !== 'documents' || !document || (event.target as HTMLElement).closest('dialog') ||
        (event.target as HTMLElement).closest('input, textarea, select, [contenteditable=true]')) return
    const key = event.key.toLowerCase()
    if (event.ctrlKey && (key === 'z' || key === 'y')) {
      event.preventDefault()
      history(key === 'z' && !event.shiftKey)
    } else if (event.altKey && (event.key === 'PageUp' || event.key === 'PageDown')) {
      event.preventDefault()
      navigate(page + (event.key === 'PageUp' ? -1 : 1))
    }
  }}>
    <header className="app-header">
      <div className="brand"><div className="brand-mark" aria-hidden="true"><i /></div><h1>Local Document Studio</h1></div>
      <nav className="module-nav" aria-label="Módulos">
        <button className="button" aria-pressed={module === 'documents'} onClick={() => setModule('documents')}>Documentos</button>
        <button className="button" aria-pressed={module === 'artifacts'} onClick={() => setModule('artifacts')}>Archivos</button>
        <button className="button" aria-pressed={module === 'restoration'} onClick={() => setModule('restoration')}>Restauración visual</button>
        <button className="button" aria-pressed={module === 'visual'} onClick={() => setModule('visual')}>Estudio IA</button>
      </nav>
      <div className="header-actions" style={module !== 'documents' ? { visibility: 'hidden' } : undefined}>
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
            <span className="page-glyph" aria-hidden="true" /><span>Página {index + 1}<small>{kinds[kind]}</small>
              {draft?.pending?.[index + 1] && <small className="warning">Texto pendiente</small>}</span>
          </button>)}
        </div> : <p className="pane-hint">Aquí aparecerán las páginas del PDF.</p>}
      </aside>

      <section className="viewer" aria-label="Visor PDF" tabIndex={0}>
        <div className="toolbar">
          <div className="toolbar-group">
            <HintButton hint="Página anterior · Alt+Re Pág" aria-label="Página anterior" disabled={!document || page === 1} onClick={() => navigate(page - 1)}>‹</HintButton>
            <span className="page-count">{document ? page + ' / ' + document.pages : '— / —'}</span>
            <HintButton hint="Página siguiente · Alt+Av Pág" aria-label="Página siguiente" disabled={!document || page === document.pages} onClick={() => navigate(page + 1)}>›</HintButton>
          </div>
          <div className="toolbar-group zoom">
            <HintButton hint="Reduce el zoom del visor." aria-label="Reducir zoom" disabled={!document || zoom === 50} onClick={() => update({ zoom: Math.max(50, zoom - 25) })}>−</HintButton>
            <HintButton hint="Restablece el zoom del visor al 100 %." aria-label={'Restablecer zoom. Actual ' + zoom + '%'} disabled={!document} onClick={() => update({ zoom: ZOOM_DEFAULT })}>{zoom}%</HintButton>
            <HintButton hint="Amplía el zoom del visor." aria-label="Ampliar zoom" disabled={!document || zoom === 200} onClick={() => update({ zoom: Math.min(200, zoom + 25) })}>+</HintButton>
          </div>
          <HintButton hint="Dibuja un área para una anotación o un bloque de plantilla." className={'select-button ' + (selecting ? 'active' : '')} aria-pressed={selecting} disabled={!pdf || areaPending}
            onClick={() => { setSelecting(!selecting); setAiMode(false); setAddingText(false); update({ directMode: false, selection: undefined, editing: undefined, typography: initialTypography }) }}><span aria-hidden="true" /> Seleccionar región</HintButton>
          <button className={directMode ? 'active' : ''} aria-pressed={directMode} disabled={!pdf || areaPending} onClick={() => {
            setSelecting(false)
            setAiMode(false)
            setAddingText(false)
            update({ directMode: !directMode })
          }}>Editar en la página</button>
          <button className={aiMode ? 'active' : ''} aria-pressed={aiMode}
            disabled={!pdf || !scanned || areaPending} onClick={() => {
              setSelecting(false); setAddingText(false); setAiMode(!aiMode); update({ directMode: false })
            }}>Editar con IA local</button>
          {document && (scanned || scanMode) && <HintButton hint="Sitúa un párrafo en un espacio libre de la página."
            className={addingText ? 'active' : ''} aria-pressed={!!addingText} disabled={!editReady || areaPending}
            onClick={() => {
              setSelecting(false)
              setCompareOriginal(false)
              if (!scanMode) update({ directMode: true })
              setAddingText(addingText ? false : 'area')
            }}>{addingText ? 'Cancelar inserción' : 'Añadir texto'}</HintButton>}
          <button className="preview-button" disabled={!pdf || areaPending}
            onClick={() => void preview()}>Previsualizar</button>
          <HintButton hint="Muestra en el visor los ajustes de los bloques de plantilla mientras los editas."
            className={'preview-button' + (live ? ' active' : '')} disabled={!pdf} aria-pressed={live}
            onClick={() => setLive(!live)}>Vista en directo</HintButton>
          <EditGuide />
        </div>
        <div className="viewer-controls">
        {(scanMode || directPage || (scanned && !selecting)) && <div className="live-status direct-text-status">
          {directOcr.error && <span className="error" role="alert">{directOcr.error} Vuelve a pulsar «Reconocer texto» para reintentar.</span>}
          {sourceChanged ? <span className="error" role="alert">La geometría OCR cambió. Recupera el OCR original del borrador o descarta la edición de esta página.</span>
            : directOcr.running ? <span role="status">Reconociendo texto en esta página… Cuando termine podrás seleccionarlo.</span>
              : rawOcr === undefined ? <span role="status">Buscando texto reconocido…</span>
                : !editReady ? <><span>Reconoce el texto para empezar a editar.</span>
                  <button className="button primary" disabled={!pdf} onClick={() => {
                    if (!scanMode) update({ directMode: true })
                    directOcr.run()
                  }}>Reconocer texto</button></>
                  : <span role="status">{addingText ? 'Haz clic en un espacio libre y escribe. Pulsa Esc para cancelar.'
                    : compareOriginal ? 'Viendo el original. Pulsa «Ver cambios» para volver a editar.'
                      : aiMode ? 'IA local · elige un párrafo o marca la zona que quieres cambiar.'
                        : scanMode ? directResult?.layout.lines.length ? 'Selecciona el texto que quieras editar'
                          : 'El OCR no encontró texto. Prueba «Marcar zona» para editar un área del escaneo.'
                          : 'Texto reconocido. Pulsa «Editar en la página» para seleccionarlo.'}</span>}
          {editReady && directPage && (Object.keys(directPage.lines).length > 0 || !!directPage.areas?.length) && <>
            {local.error ? <span role="alert">{local.error} <button className="button" onClick={local.retry}>Reintentar vista</button></span>
              : !local.patch ? <span role="status">Reconstruyendo fondo…</span>
                : <button className="button" aria-pressed={compareOriginal} disabled={areaPending} onClick={() => setCompareOriginal(!compareOriginal)}>
                  {compareOriginal ? 'Ver cambios' : 'Ver original'}</button>}
          </>}
          {directPage && <button className="button" disabled={areaPending} onClick={() => {
            change('Descartar edición directa de la página', (ops) => {
              const directText = { ...ops.directText }
              delete directText[page]
              return { ...ops, directText }
            })
          }}>Descartar edición de esta página</button>}
        </div>}
        {scanMode && editReady && <div className="scan-tools">
          <div className="scan-tools" ref={setAreaControls} />
          {directMode && <details><summary>Avanzado</summary>
            <button className="button" onClick={() => setAddingText('legacy')}>Añadir en el cursor</button>
          </details>}
        </div>}
        {!!currentLiveKey && <div className="live-status" role={currentLive?.issue ? 'alert' : 'status'}>
          {currentLive?.issue || (currentLive?.url ? (dirty ? 'Vista en directo · cambios sin guardar' : 'Vista en directo · borrador') : 'Componiendo la página…')}
        </div>}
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
            ? <div className="paper-wrap"><PdfCanvas key={id + ':' + page} pdf={pdf} page={page} width={fitWidth * zoom / 100}
                selecting={selecting} selection={selection} annotations={visibleAnnotations} liveImage={currentLive?.url}
                ocr={scanMode ? [] : regions} blocks={blocks.filter((item) => item.page === page).map((item) => item.rect)}
                onSelect={(rect) => update({ selection: rect, editing: undefined, typography: initialTypography, editTouched: false })}>
                {editReady && directResult && id && <DirectTextLayer patch={local.patch} compare={compareOriginal} key={id + ':' + page + ':' + aiMode + ':' + directResult.layout.id} result={directResult} draft={directPage}
                  controls={areaControls} documentId={id} page={page} scan={document.page_types[page - 1] !== 'native'} ai={aiMode}
                  corrections={draft?.current.corrections ?? {}} onCorrect={correctTranscript}
                  enabled={scanMode} adding={addingText} onAdded={() => setAddingText(false)} onPending={setAreaPending}
                  onCommit={(value, label, group, patch) => {
                    if (patch) setPreparedDirect({ draft: value, patch })
                    setDraft((current) => current && current.id === id &&
                      current.page === page ? record(current, label, { ...current.current,
                      directText: { ...current.current.directText, [page]: value } }, group) : current)
                    setStatus('Cambio aplicado al borrador. Puedes seguir editando o exportar una copia.')
                  }}
                  onHistory={history} />}
              </PdfCanvas></div>
            : <p className={pdfError ? 'error viewer-status' : 'muted viewer-status'} role={pdfError ? 'alert' : 'status'}>{pdfError || 'Abriendo documento…'}</p>}
        </div>
      </section>

      <aside className="inspector pane" aria-label="Inspector documental">
        {document ? <>
          <div className="inspector-controls">
          <nav className="inspector-nav" aria-label="Herramientas del documento">
            {[['Texto', 'document-editor'], ['Propiedades', 'document-properties'], ['OCR', 'document-ocr'],
              ['Historial', 'document-history']].map(([label, target]) =>
              <button key={target} className="button" onClick={() => {
                const panel = window.document.getElementById(target)
                panel?.scrollIntoView({ block: 'start' })
                panel?.focus({ preventScroll: true })
              }}>{label}</button>)}
          </nav>
          <div className="history-buttons">
            <HintButton className="button" hint="Deshace el último cambio del borrador · Ctrl+Z" disabled={!draft?.past.length} onClick={() => history(true)}>Deshacer</HintButton>
            <HintButton className="button" hint="Recupera el cambio deshecho · Ctrl+Y o Ctrl+Mayús+Z" disabled={!draft?.future.length} onClick={() => history(false)}>Rehacer</HintButton>
            <button className="button primary" aria-describedby={exportBlock ? 'export-block' : undefined}
              disabled={!!exportBlock} onClick={() => void reviewCopy()}>Exportar copia</button>
          </div>
          {exportBlock && <p id="export-block" className="small warning" role="status">{exportBlock}</p>}
          {document.signature_flags > 0 && <p className="small warning">El PDF tiene indicadores de firma. La firma del original pierde validez en la exportación.</p>}
          </div>
          <div id="document-editor" tabIndex={-1}>
            {directMode && directPage && directResult && local.previous && Object.keys(directPage.lines).length > 0 && <LocalInspector
              result={directResult} draft={directPage} rows={local.previous.rows}
              onChange={(value) => change('Ajustar edición localizada', ops => ({
                ...ops, directText: { ...ops.directText, [page]: value },
              }))} />}
            <TemplateEditor value={draft?.typography ?? initialTypography} editing={draft?.editing}
            blocks={blocks} rect={selection} onRect={(rect) => update({ selection: rect, editTouched: true })}
            onChange={(typography) => update({ typography, editTouched: true })} onSave={saveBlock} onEdit={editBlock}
            onDiscard={() => update({ selection: undefined, editing: undefined, typography: initialTypography })}
            onRemove={(index) => change('Quitar bloque', (ops) => ({ ...ops, blocks: ops.blocks.filter((_, n) => n !== index) }),
              { editing: undefined, selection: undefined, typography: initialTypography })} /></div>
          <div id="document-properties" tabIndex={-1}><Inspector info={info} document={document} page={page} onBlock={(rect, text) => {
            const existing = blocks.findIndex((block) => block.page === page && block.rect.every((edge, i) => edge === rect[i]))
            if (existing >= 0) editBlock(existing)
            else update({ selection: rect, typography: { ...initialTypography, text: text.trimEnd() }, editing: undefined, editTouched: false })
            requestAnimationFrame(() => window.document.getElementById('texto-del-bloque')?.focus())
          }} /></div>
          <div id="document-ocr" tabIndex={-1}><OcrPanel key={document.id} id={document.id} page={page} pages={document.pages}
            corrections={draft?.current.corrections ?? {}} onRegions={setRegions}
            exportId={draft?.lastExport} language={draft?.ocrLanguages?.[page] ?? 'es'}
            onLanguage={(language) => update({ ocrLanguages: { ...draft?.ocrLanguages, [page]: language } })}
            recognized={directResult} onCorrect={correctTranscript} /></div>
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
              <HintButton aria-label={'Quitar anotación ' + (index + 1)} hint="Elimina esta anotación del borrador."
                onClick={() => change('Quitar anotación', (ops) => ({ ...ops, annotations: ops.annotations.filter((_, n) => n !== index) }))}>×</HintButton>
              {item.note && <small>{item.note}</small>}
            </div>)}
          </section>
          <section className="annotations" id="document-history" tabIndex={-1}>
            <div className="panel-title"><h2>Historial del borrador</h2></div>
            {draft?.past.length ? <ol className="small">{draft.past.map((entry, index) => <li key={index}>{entry.label}</li>)}</ol>
              : <p className="small muted">Aún no hay operaciones guardadas.</p>}
          </section>
        </> : <><div className="side-heading"><h2>Inspector</h2></div><p className="pane-hint">Importa un documento para consultar sus propiedades y preparar una copia anotada.</p></>}
      </aside>
    </main>

    <ArtifactWorkspace visible={module === 'artifacts'} activePdf={document} activeExport={draft?.lastExport}
      pages={pages} setPages={setPages} sendToVisual={(image) => { setVisualImage({ ...image }); setModule('visual') }}
      restoreImage={(image) => { setRestorationImage({ ...image }); setModule('restoration') }} />
    <main className="artifact-workspace" hidden={module !== 'restoration'}>
      <RestorationPanel documentId={document?.id} page={page} linkedImage={restorationImage}
        addRestored={(id) => { setPages((current) => [...current, { kind: 'restored', id, page: 1, name: 'Copia restaurada' }]); setModule('artifacts') }} />
    </main>
    <VisualStudio visible={module === 'visual'} linkedImage={visualImage} />
    <footer className="status-bar">
      <span title={document?.name}>{module === 'documents' ? (document ? document.name + ' · Original preservado' : 'Sin documento abierto') : 'Almacenamiento local'}</span>
      {module === 'documents' ? (error || saveError ? <span className="error" role="alert">{error || saveError}</span> : <span role="status">{busy || status}</span>) : <span />}
      <ResourceStatus />
    </footer>

    <dialog ref={dialog} onClose={() => { previewRequest.current?.abort(); setPreviewOpen(false); setComparison(''); setPreviewBusy(false) }} onClick={(event) => { if (event.target === event.currentTarget) dialog.current?.close() }}>
      <div className="dialog-content">
        <div className="panel-title"><h2>Previsualización · página {page}</h2><button className="button" onClick={() => dialog.current?.close()}>Cerrar</button></div>
        {id && (!pageHasPreviewChanges || comparison) && <div className={comparison ? 'comparison' : ''}><figure>
          <figcaption>Original</figcaption>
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
        {previewIssue && <p className="error" role="alert">No se pudo generar la copia de trabajo. {previewIssue}</p>}
        {previewError && <p className="error" role="alert">No se pudo generar la previsualización.</p>}
      </div>
    </dialog>
    <dialog ref={exportDialog} aria-labelledby="direct-export-title"
      onCancel={(event) => { if (busy) event.preventDefault() }}
      onClose={() => reviewRequest.current?.abort()}>
      <div className="dialog-content">
        <div className="panel-title"><h2 id="direct-export-title">Revisar la exportación</h2>
          <button className="button" disabled={!!busy} onClick={() => exportDialog.current?.close()}>Volver al borrador</button></div>
        {!copyReview && !reviewError && <p role="status">Revisando las páginas editadas…</p>}
        {reviewError && <><p className="error" role="alert">{reviewError}</p>
          <button className="button" onClick={() => void reviewCopy()}>Reintentar revisión</button></>}
        {copyReview && <ul>
          {Object.entries(copyReview).map(([number, report]) => <li key={number}>
            <strong>Página {number} · {directRoutes[report.route]}</strong>
            {report.losses.map(loss => <p className="small warning" key={loss}>{loss}</p>)}
            {report.issues.length ? <ul>
              {report.issues.map(({ line, area, kind }) => <li className="small warning" key={(line ?? area) + kind}>
                {line ? 'Línea ' + line + ' · ' : ''}{areaIssue[kind]}
              </li>)}
            </ul> : <p className="small muted">Sin incidencias de composición.</p>}
          </li>)}
        </ul>}
        {reviewHasIssues && <p className="warning">Vuelve al borrador y corrige las incidencias indicadas antes de descargar.</p>}
        {copyError && <p className="error" role="alert">{copyError} Puedes reintentar la exportación o volver al borrador para ajustar el cambio.</p>}
        {busy && <p role="status">{busy}</p>}
        <button className="button primary" disabled={!!busy || !copyReview || reviewHasIssues}
          onClick={() => void download()}>{copyError ? 'Reintentar exportación' : 'Descargar copia'}</button>
      </div>
    </dialog>
  </div>
}
