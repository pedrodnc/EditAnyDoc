import { OcrPanel } from './OcrPanel'
import { HintButton } from './HintButton'
import { useEffect, useState } from 'react'
import { ensureOk, importPdf, json } from './api'
import type { Rect } from './api'

const base = '/api/artifacts'
const docxMime = 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'
const local = { 'X-Document-Studio': '1' }
const media: Record<string, string> = {
  png: 'image/png', jpg: 'image/jpeg', jpeg: 'image/jpeg', webp: 'image/webp',
  tif: 'image/tiff', tiff: 'image/tiff', docx: docxMime,
}
export const imageAccept = '.png,.jpg,.jpeg,.webp,.tif,.tiff'
export const imageMedia = (file: File) => media[file.name.split('.').pop()?.toLowerCase() ?? ''] || file.type
const post = (body: object): RequestInit => ({
  method: 'POST', headers: { ...local, 'Content-Type': 'application/json' }, body: JSON.stringify(body),
})

type Original = { id: string; name: string; sha256: string }
export type ImageSource = Original & { width: number; height: number; alpha: boolean }
export type PageChoice = { kind: 'pdf' | 'image' | 'restored'; id: string; page: number; name: string; export_id?: string }
type Typography = { font: string | null; size_pt: number | null; bold: boolean | null; italic: boolean | null; underline: boolean | null; color: string | null }
type TextRun = Typography & { id: string | null; text: string; style: string }
type Docx = Original & {
  blocks: ({ kind: 'paragraph'; text: string; style: string; runs: TextRun[] } |
    { kind: 'table'; rows: string[][]; style: string; limited: boolean })[]
  sections: number; images: number; limitations: string[]; limited: boolean
  styles: (Typography & { name: string; type: string })[]
}
type Export = { id: string; name: string; download: string; kind: string }
type Format = 'PNG' | 'JPEG' | 'WEBP' | 'TIFF'
type ImageSettings = { rotation: number; crop: Rect | null; redact: Rect[]; size: [number, number] | null; contrast: number; brightness: number; background: string }
const defaults: ImageSettings = { rotation: 0, crop: null, redact: [], size: null, contrast: 1, brightness: 1, background: 'preserve' }

function upload<T>(file: File, section: 'docx' | 'image') {
  return json<T>(base + '/' + section, {
    method: 'POST', headers: { ...local, 'Content-Type': imageMedia(file), 'X-Document-Name': encodeURIComponent(file.name) }, body: file,
  })
}

function typeLabel(value: Typography) {
  return [
    value.font, value.size_pt === null ? null : value.size_pt + ' pt',
    value.bold && 'negrita', value.italic && 'cursiva', value.underline && 'subrayado',
    value.color && '#' + value.color,
  ].filter(Boolean).join(' · ') || 'Formato heredado'
}

function Words({ file, busy, onExport }: {
  file: Docx; busy: boolean; onExport: (changes: Record<string, string>) => void
}) {
  const [changes, setChanges] = useState<Record<string, string>>({})
  const [target, setTarget] = useState<string>()
  const runs = file.blocks.flatMap((block) => block.kind === 'paragraph' ? block.runs : [])
  const editable = runs.filter((run) => run.id !== null)
  const selected = editable.find((run) => run.id === target)
  return <>
    <p className="small">{file.name} · {file.sections} secciones · {file.images} imágenes</p>
    <p className="small muted">Vista estructural. Abre la copia en Word para revisar paginación, fuentes efectivas e imágenes.</p>
    {!!file.limitations.length && <p className="small">Funciones con soporte limitado: {file.limitations.join(', ')}.</p>}
    {file.limited && <p className="small">La vista se ha abreviado por tamaño.</p>}
    <div className="word-preview">
      {file.blocks.map((block, index) => block.kind === 'table' ?
        <div className="table-scroll" key={index}><table><caption>{block.style}{block.limited && ' · tabla abreviada'}</caption><tbody>
          {block.rows.map((row, i) => <tr key={i}>{row.map((cell, j) => <td key={j}>{cell}</td>)}</tr>)}
        </tbody></table></div> :
        <p key={index} className={block.style.toLowerCase().startsWith('heading') ? 'word-heading' : undefined}>
          {block.runs.some((run) => run.id && run.id in changes) ?
            block.runs.map((run) => run.id === null ? run.text : changes[run.id] ?? run.text).join('') :
            block.text || (block.runs.length ? '[Elemento gráfico]' : ' ')}
        </p>)}
    </div>
    <details><summary>Inspector de estilos y tipografía</summary>
      <dl className="artifact-inspector">
        {file.styles.map((style) => <div key={style.type + style.name}><dt>{style.name} · {style.type}</dt><dd>{typeLabel(style)}</dd></div>)}
        {runs.filter((run) => run.text.trim()).slice(0, 100).map((run, i) =>
          <div key={i}><dt>{run.text.slice(0, 75)}</dt><dd>{run.style} · {typeLabel(run)}</dd></div>)}
      </dl>
    </details>
    {editable.length > 0 && <fieldset className="artifact-form" disabled={busy}>
      <legend>Editar texto de la copia</legend>
      <label>Fragmento editable <select value={target ?? ''} onChange={(e) => setTarget(e.target.value)}>
        <option value="">Selecciona un fragmento</option>
        {editable.map((run) => <option key={run.id!} value={run.id!}>{run.id} · {run.text.slice(0, 85)}</option>)}
      </select></label>
      {selected && <label>Texto del fragmento<input maxLength={4000} value={changes[selected.id!] ?? selected.text}
        onChange={(e) => {
          const value = e.target.value
          setChanges((prev) => Object.fromEntries([...Object.entries(prev).filter(([id]) => id !== selected.id),
            ...(value !== selected.text ? [[selected.id!, value]] : [])]))
        }} /></label>}
      <button className="button primary" disabled={!Object.keys(changes).length} onClick={() => onExport(changes)}>Exportar copia DOCX</button>
    </fieldset>}
  </>
}

function region(value: string): Rect {
  const parsed = value.split(',').map((part) => part.trim() === '' ? NaN : Number(part))
  if (parsed.length !== 4 || parsed.some((v) => !Number.isFinite(v) || v < 0 || v > 100) || parsed[0] >= parsed[2] || parsed[1] >= parsed[3]) {
    throw new Error('Cada región requiere cuatro porcentajes de 0 a 100 y un área positiva.')
  }
  return parsed.map((v) => v / 100) as Rect
}

function Picture({ image, busy, run, register, addPage, sendToVisual }: {
  image: ImageSource; busy: boolean; run: (task: () => Promise<void>) => void; register: (item: Export) => void
  addPage: (page: PageChoice) => void; sendToVisual: (image: ImageSource) => void
}) {
  const [settings, setSettings] = useState(defaults)
  const [crop, setCrop] = useState('')
  const [redactions, setRedactions] = useState('')
  const [width, setWidth] = useState('')
  const [height, setHeight] = useState('')
  const [preview, setPreview] = useState('')
  const [format, setFormat] = useState<Format>('PNG')
  const [lastCopy, setLastCopy] = useState<Export>()
  const url = base + '/image/' + image.id

  useEffect(() => {
    const controller = new AbortController()
    let objectUrl = ''
    async function initial() {
      const response = await fetch(url + '/preview', { ...post(defaults), signal: controller.signal })
      if (!response.ok) return
      const blob = await response.blob()
      if (controller.signal.aborted) return
      objectUrl = URL.createObjectURL(blob)
      setPreview((current) => { if (current) URL.revokeObjectURL(current); return objectUrl })
    }
    void initial().catch(() => undefined)
    return () => { controller.abort(); if (objectUrl) URL.revokeObjectURL(objectUrl) }
  }, [url])
  useEffect(() => () => { if (preview) URL.revokeObjectURL(preview) }, [preview])

  function working(): ImageSettings {
    if ((!width) !== (!height)) throw new Error('Introduce anchura y altura para cambiar el tamaño.')
    return {
      ...settings, crop: crop.trim() ? region(crop) : null,
      redact: redactions.split('\n').filter((line) => line.trim()).map(region),
      size: width && height ? [Number(width), Number(height)] : null,
    }
  }

  return <>
    <p className="small">{image.name} · {image.width} × {image.height} px{image.alpha && ' · con transparencia'}</p>
    {preview && <img className="artifact-image" alt="Vista previa de la imagen" src={preview} />}
    <fieldset className="artifact-form" disabled={busy}>
      <legend>Ajustes de imagen</legend>
      <p className="small muted">Recorte y redacción usan porcentajes del original orientado: izquierda, arriba, derecha y abajo.</p>
      <label>Recorte <input value={crop} onChange={(e) => setCrop(e.target.value)} placeholder="10, 10, 90, 90" /></label>
      <label>Redacción opaca · una región por línea <textarea value={redactions} onChange={(e) => setRedactions(e.target.value)} /></label>
      <div className="artifact-grid">
        <label>Rotación en sentido horario<select value={settings.rotation} onChange={(e) => setSettings({ ...settings, rotation: +e.target.value })}>
          {[0, 90, 180, 270].map((angle) => <option key={angle} value={angle}>{angle}°</option>)}
        </select></label>
        <label>Anchura en píxeles<input type="number" min="1" max="8192" value={width} onChange={(e) => setWidth(e.target.value)} /></label>
        <label>Altura en píxeles<input type="number" min="1" max="8192" value={height} onChange={(e) => setHeight(e.target.value)} /></label>
        <label>Brillo · {settings.brightness}<input type="range" min="0" max="3" step="0.05" value={settings.brightness} onChange={(e) => setSettings({ ...settings, brightness: +e.target.value })} /></label>
        <label>Contraste · {settings.contrast}<input type="range" min="0" max="3" step="0.05" value={settings.contrast} onChange={(e) => setSettings({ ...settings, contrast: +e.target.value })} /></label>
        <label>Transparencia<select value={settings.background} onChange={(e) => setSettings({ ...settings, background: e.target.value })}>
          <option value="preserve">Conservar cuando el formato lo admita</option><option value="white">Fondo blanco</option><option value="black">Fondo negro</option>
        </select></label>
      </div>
      <button className="button" onClick={() => run(async () => {
        const response = await fetch(url + '/preview', post(working()))
        await ensureOk(response)
        setPreview(URL.createObjectURL(await response.blob()))
      })}>Actualizar vista de imagen</button>
      <label>Formato de exportación<select value={format} onChange={(e) => setFormat(e.target.value as Format)}>
        {['PNG', 'JPEG', 'WEBP', 'TIFF'].map((value) => <option key={value}>{value}</option>)}
      </select></label>
      <button className="button primary" onClick={() => run(async () => {
        const copy = await json<Export>(url + '/exports', post({ ...working(), format }))
        setLastCopy(copy)
        register(copy)
      })}>Exportar copia de imagen</button>
    </fieldset>
    <div className="artifact-actions">
      <button className="button" disabled={busy} onClick={() => addPage({ kind: 'image', id: image.id, page: 1, name: image.name })}>Añadir imagen original a la composición</button>
      {lastCopy && <button className="button" disabled={busy} onClick={() => addPage({ kind: 'image', id: image.id, page: 1, name: image.name, export_id: lastCopy.id })}>Añadir copia editada a la composición</button>}
      <button className="button" disabled={busy} onClick={() => sendToVisual(image)}>Usar imagen original en Estudio IA</button>
    </div>
  </>
}

const activeImageKey = 'lds.active-image.v1'

function ImageTranscription({ id }: { id: string }) {
  const storageKey = 'lds.image-ocr.' + id
  const [language, setLanguage] = useState<'es' | 'en'>(() => {
    try { return localStorage.getItem(storageKey + '.language') === 'en' ? 'en' : 'es' }
    catch { return 'es' }
  })
  const [storageError, setStorageError] = useState(false)
  const [corrections, setCorrections] = useState<Record<string, string>>(() => {
    try { return JSON.parse(localStorage.getItem(storageKey) ?? '{}') }
    catch { return {} }
  })
  return <>
    <OcrPanel id={id} page={1} image language={language} onLanguage={(value) => {
      try { localStorage.setItem(storageKey + '.language', value); setStorageError(false) }
      catch { setStorageError(true) }
      setLanguage(value)
    }} corrections={corrections}
      onCorrect={(key, text) => {
        const next = { ...corrections, [key]: text }
        try { localStorage.setItem(storageKey, JSON.stringify(next)); setStorageError(false) }
        catch { setStorageError(true) }
        setCorrections(next)
      }} />
    {storageError && <p className="error" role="alert">No se pudo persistir la transcripción localmente.</p>}
  </>
}

export function ArtifactWorkspace({ visible, activePdf, pages, setPages, sendToVisual, restoreImage, activeExport }: {
  visible: boolean
  activePdf?: { id: string; name: string; pages: number }
  activeExport?: string
  pages: PageChoice[]
  setPages: (update: (pages: PageChoice[]) => PageChoice[]) => void
  sendToVisual: (image: ImageSource) => void
  restoreImage: (image: ImageSource) => void
}) {
  const [section, setSection] = useState<'docx' | 'image' | 'pdf' | 'exports'>('docx')
  const [docx, setDocx] = useState<Docx>()
  const [image, setImage] = useState<ImageSource>()
  const [exports, setExports] = useState<Export[]>([])
  const [latest, setLatest] = useState<Export>()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [reviewed, setReviewed] = useState(false)
  const latestRestored = pages.at(-1)?.kind === 'restored' ? pages.at(-1)?.id : undefined
  useEffect(() => {
    if (latestRestored) { setSection('pdf'); setReviewed(false) }
  }, [latestRestored])

  useEffect(() => {
    if (!visible || section !== 'exports') return
    const controller = new AbortController()
    void json<Export[]>(base + '/exports', { signal: controller.signal }).then(setExports).catch((cause) => {
      if (!controller.signal.aborted) setError(cause.message)
    })
    return () => controller.abort()
  }, [visible, section])

  useEffect(() => {
    if (!visible || section !== 'image' || image) return
    const active = new AbortController()
    try {
      const id = localStorage.getItem(activeImageKey)
      if (id) void json<ImageSource>(base + '/image/' + encodeURIComponent(id), { signal: active.signal })
        .then((value) => { if (!active.signal.aborted) setImage((current) => current ?? value) })
        .catch(() => { if (!active.signal.aborted) setError('No se pudo recuperar la última imagen local.') })
    } catch { setError('No se pudo leer el borrador local de imagen.') }
    return () => active.abort()
  }, [visible, section, image])

  function run(task: () => Promise<void>) {
    setError('')
    setBusy(true)
    void task().catch((cause: unknown) => setError(cause instanceof Error ? cause.message : 'La operación falló.')).finally(() => setBusy(false))
  }

  function register(item: Export) {
    setLatest(item)
    setExports((prev) => [item, ...prev.filter((entry) => entry.id !== item.id)])
  }

  function addPdf(file: { id: string; name: string; pages: number }, exportId?: string) {
    const items = Array.from({ length: file.pages }, (_, index): PageChoice => ({
      kind: 'pdf', id: file.id, page: index + 1, name: file.name, export_id: exportId,
    }))
    setPages((prev) => [...prev, ...items])
  }

  function move(index: number, offset: number) {
    setPages((prev) => {
      const copy = [...prev]
      const other = index + offset
      const item = copy[index]
      copy[index] = copy[other]
      copy[other] = item
      return copy
    })
  }

  const sections = { docx: 'DOCX', image: 'Imágenes', pdf: 'Componer PDF', exports: 'Exportaciones' } as const
  return <main className="artifact-workspace" hidden={!visible}>
    <nav className="artifact-actions" aria-label="Herramientas de archivos">
      {Object.entries(sections).map(([key, label]) => <button key={key} className="button" aria-pressed={section === key} disabled={busy}
        onClick={() => { setSection(key as keyof typeof sections); setError('') }}>{label}</button>)}
    </nav>
    {error && <p role="alert" className="error">{error}</p>}
    {busy && <p role="status">Procesando archivo…</p>}
    {latest && <p role="status"><a href={latest.download} download={latest.name}>Descargar {latest.name}</a></p>}
    {section === 'docx' && <section>
      <label>Importar archivo DOCX <input type="file" accept=".docx" disabled={busy}
        onChange={(e) => { const file = e.currentTarget.files?.[0]; e.currentTarget.value = ''; if (file) run(async () => setDocx(await upload<Docx>(file, 'docx'))) }} /></label>
      {docx && <Words key={docx.id} file={docx} busy={busy} onExport={(changes) => run(async () => {
        register(await json<Export>(base + '/docx/' + docx.id + '/exports', post({ changes })))
      })} />}
    </section>}
    {section === 'image' && <section>
      <label>Importar imagen <input type="file" accept={imageAccept} disabled={busy}
        onChange={(e) => {
          const file = e.currentTarget.files?.[0]
          e.currentTarget.value = ''
          if (file) run(async () => {
            const imported = await upload<ImageSource>(file, 'image')
            setImage(imported)
            try { localStorage.setItem(activeImageKey, imported.id) }
            catch { setError('No se pudo guardar el acceso local a la imagen.') }
          })
        }} /></label>
      {image && <>
        <Picture key={image.id} image={image} busy={busy} run={run} register={register} sendToVisual={sendToVisual}
          addPage={(page) => { setPages((prev) => [...prev, page]); setSection('pdf') }} />
        <button className="button" disabled={busy} onClick={() => restoreImage(image)}>Restaurar imagen original</button>
        {visible && <ImageTranscription key={image.id} id={image.id} />}
      </>}
    </section>}
    {section === 'pdf' && <section>
      <div className="artifact-actions">
        <label>Importar PDF a la composición <input type="file" accept=".pdf" disabled={busy} onChange={(e) => {
          const file = e.currentTarget.files?.[0]; e.currentTarget.value = ''
          if (file) run(async () => addPdf(await importPdf(file)))
        }} /></label>
        {activePdf && <button className="button" disabled={busy} onClick={() => addPdf(activePdf)}>Añadir PDF abierto</button>}
        {activePdf && activeExport && <button className="button" disabled={busy} onClick={() => addPdf(activePdf, activeExport)}>Añadir última copia del PDF abierto</button>}
      </div>
      <p className="small muted">Quita páginas para extraer un subconjunto o cambia el orden antes de exportar.</p>
      <ol className="artifact-pages">
        {pages.map((item, index) => <li key={index}>
          <span>{item.name} · página {item.page}{item.export_id && ' · copia'}</span>
          <div className="artifact-actions">
            <HintButton className="button" hint="Mueve este elemento una posición hacia el inicio del PDF."
              aria-label={`Subir elemento ${index + 1}`} disabled={busy || index === 0} onClick={() => move(index, -1)}>↑</HintButton>
            <HintButton className="button" hint="Mueve este elemento una posición hacia el final del PDF."
              aria-label={`Bajar elemento ${index + 1}`} disabled={busy || index === pages.length - 1} onClick={() => move(index, 1)}>↓</HintButton>
            <button className="button" aria-label={`Quitar elemento ${index + 1}`} disabled={busy} onClick={() => setPages((prev) => prev.filter((_, i) => i !== index))}>Quitar</button>
          </div>
        </li>)}
      </ol>
      {pages.some((page) => page.kind === 'restored') && <label className="check"><input type="checkbox" checked={reviewed} onChange={(e) => setReviewed(e.target.checked)} /> He revisado las restauraciones incluidas</label>}
      <button className="button primary" disabled={busy || !pages.length || (pages.some((page) => page.kind === 'restored') && !reviewed)}
        onClick={() => run(async () => {
          register(await json<Export>(base + '/assemble', post({
            reviewed_restoration: reviewed, pages: pages.map(({ kind, id, page, export_id }) => ({ kind, id, page, export_id })),
          })))
        })}>Exportar PDF con {pages.length} {pages.length === 1 ? 'página' : 'páginas'}</button>
    </section>}
    {section === 'exports' && <section>
      {exports.length ? <ul className="artifact-downloads">{exports.map((entry) =>
        <li key={entry.id}><a href={entry.download} download={entry.name}>{entry.name}</a></li>)}</ul> : <p>Aún no hay copias exportadas.</p>}
    </section>}
  </main>
}
