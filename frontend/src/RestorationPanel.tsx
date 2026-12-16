import { useEffect, useRef, useState } from 'react'
import { HintButton } from './HintButton'
import { ensureOk, json } from './api'
import { imageAccept, imageMedia } from './ArtifactWorkspace'
import type { ImageSource } from './ArtifactWorkspace'

type Engine = { id: string; name: string; available: boolean }
type Comparison = {
  state: 'match' | 'changed' | 'unverified'
  differences: { before: string[]; after: string[] }[]
  reason?: string
}
type Job = {
  id: string
  state: 'running' | 'completed' | 'cancelled' | 'failed'
  progress: number
  stage: string
  error?: string
  comparison?: Comparison
  metrics?: {
    elapsed_ms: number
    width: number
    height: number
    peak_ram_mib: number
    vram_reserved_mib: number
  }
}

const root = '/api/restoration'
const localHeader = { 'X-Document-Studio': '1' }
const jsonHeaders = { ...localHeader, 'Content-Type': 'application/json' }
const messages = {
  match: 'El texto detectado por OCR coincide. Revisa también los detalles y gráficos.',
  changed: 'El OCR detectó diferencias. Revisa ambas imágenes. La exportación está bloqueada.',
  unverified: 'El OCR no pudo verificar la coincidencia. La exportación está bloqueada.',
}

function description(cause: unknown) {
  return cause instanceof Error ? cause.message : 'La operación no se pudo completar.'
}

export function RestorationPanel({ documentId, page, linkedImage, addRestored }: {
  documentId?: string; page: number; linkedImage?: ImageSource; addRestored: (id: string) => void
}) {
  const [engines, setEngines] = useState<Engine[]>([])
  const [engine, setEngine] = useState('opencv')
  const [file, setFile] = useState<File>()
  const [existingImage, setExistingImage] = useState<ImageSource>()
  const [scale, setScale] = useState(1)
  const [language, setLanguage] = useState('es')
  const [denoise, setDenoise] = useState(false)
  const [illumination, setIllumination] = useState(true)
  const [contrast, setContrast] = useState(true)
  const [strength, setStrength] = useState(60)
  const [submitting, setSubmitting] = useState(false)
  const [job, setJob] = useState<Job>()
  const [sourceLabel, setSourceLabel] = useState('')
  const [cancelling, setCancelling] = useState(false)
  const [reviewed, setReviewed] = useState(false)
  const [exporting, setExporting] = useState(false)
  const [zoom, setZoom] = useState('fit')
  const [error, setError] = useState('')
  const dialog = useRef<HTMLDialogElement>(null)
  const imageInput = useRef<HTMLInputElement>(null)
  const imported = useRef<{ file: File; id: string } | null>(null)
  const running = job?.state === 'running'
  const jobId = job?.id
  const jobUrl = root + '/jobs/' + jobId

  useEffect(() => {
    if (linkedImage) {
      setFile(undefined)
      setExistingImage(linkedImage)
      if (imageInput.current) imageInput.current.value = ''
    }
  }, [linkedImage])

  useEffect(() => {
    const controller = new AbortController()
    void json<Engine[]>(root + '/engines', { signal: controller.signal }).then((list) => {
      setEngines(list)
      setEngine(list.find((item) => item.available)?.id ?? 'opencv')
    }).catch((cause) => { if (!controller.signal.aborted) setError(description(cause)) })
    return () => controller.abort()
  }, [])

  useEffect(() => {
    if (!running || !jobId) return
    const controller = new AbortController()
    let timer: ReturnType<typeof setTimeout>
    async function poll() {
      try {
        const response = await fetch(jobUrl, { signal: controller.signal })
        if (response.status === 404) {
          setJob((previous) => previous && {
            ...previous, state: 'failed', stage: 'Restauración no disponible',
          })
          return
        }
        await ensureOk(response)
        const next: Job = await response.json()
        setJob(next)
        if (next.state !== 'running') return
      } catch (cause) {
        if (controller.signal.aborted) return
        setError(description(cause))
      }
      timer = setTimeout(() => void poll(), 650)
    }
    void poll()
    return () => { controller.abort(); clearTimeout(timer) }
  }, [running, jobId, jobUrl])

  async function restore() {
    setSubmitting(true)
    setCancelling(false)
    setError('')
    setReviewed(false)
    setZoom('fit')
    try {
      const imageSource = file || existingImage
      let sourceId = existingImage?.id ?? documentId
      if (file) {
        const cached = imported.current?.file === file ? imported.current : null
        sourceId = cached?.id ?? (await json<{ id: string }>(root + '/images', {
          method: 'POST',
          headers: { ...localHeader, 'Content-Type': imageMedia(file) },
          body: file,
        })).id
        imported.current = { file, id: sourceId }
      }
      const result = await json<Job>(root + '/jobs', {
        method: 'POST', headers: jsonHeaders,
        body: JSON.stringify({
          source: imageSource ? 'image' : 'document', source_id: sourceId, page: imageSource ? 1 : page,
          engine, scale, denoise, illumination, contrast, strength, language,
        }),
      })
      setJob(result)
      setSourceLabel(existingImage?.name ?? (file ? 'Imagen seleccionada' : 'Página ' + page))
    } catch (cause) {
      setError(description(cause))
    } finally {
      setSubmitting(false)
    }
  }

  async function cancel() {
    setCancelling(true)
    try {
      await json<Job>(jobUrl, { method: 'DELETE', headers: localHeader })
    } catch (cause) {
      setCancelling(false)
      setError(description(cause))
    }
  }

  async function exportImage() {
    setExporting(true)
    setError('')
    try {
      const response = await fetch(jobUrl + '/export', {
        method: 'POST', headers: jsonHeaders, body: JSON.stringify({ reviewed }),
      })
      await ensureOk(response)
      const url = URL.createObjectURL(await response.blob())
      const link = window.document.createElement('a')
      link.href = url
      link.download = 'copia-restaurada-' + jobId?.replaceAll('-', '').slice(0, 8) + '.png'
      link.click()
      setTimeout(() => URL.revokeObjectURL(url), 1000)
    } catch (cause) {
      setError(description(cause))
    } finally {
      setExporting(false)
    }
  }

  return <section className="annotations restoration-panel" aria-label="Restauración visual">
    <div className="panel-title"><h2>Restauración visual</h2></div>
    <fieldset disabled={running || submitting || exporting}>
      <div className="annotation-form">
        <p className="small muted">{(file ?? existingImage)?.name ?? (documentId ? 'Origen · Página ' + page : 'Selecciona una imagen o abre un PDF.')}</p>
        <label>Imagen PNG, JPEG, WebP o TIFF <input ref={imageInput} type="file" accept={imageAccept}
          onChange={(event) => { setFile(event.target.files?.[0]); setExistingImage(undefined) }} /></label>
        {(file || existingImage) && <button className="button" onClick={() => {
          setFile(undefined)
          setExistingImage(undefined)
          imported.current = null
          if (imageInput.current) imageInput.current.value = ''
        }}>Quitar selección de imagen</button>}
        <label>Motor de restauración<select value={engine} onChange={(event) => setEngine(event.target.value)}>
          {engines.map((item) => <option key={item.id} value={item.id} disabled={!item.available}>
            {item.name}{item.available ? '' : ' · requiere instalación'}
          </option>)}
        </select></label>
        {engine === 'opencv' ? <>
          <label className="check"><input type="checkbox" checked={denoise} onChange={(event) => setDenoise(event.target.checked)} /> Reducir ruido</label>
          <label className="check"><input type="checkbox" checked={illumination} onChange={(event) => setIllumination(event.target.checked)} /> Corregir iluminación</label>
          <label className="check"><input type="checkbox" checked={contrast} onChange={(event) => setContrast(event.target.checked)} /> Mejorar contraste</label>
        </> : <label>Intensidad · {strength} %
          <input type="range" min="10" max="100" step="5" value={strength} onChange={(event) => setStrength(+event.target.value)} />
        </label>}
        <label>Escala de salida<select value={scale} onChange={(event) => setScale(+event.target.value)}>
          <option value="1">1× · misma escala</option><option value="2">2× · interpolación bicúbica</option>
        </select></label>
        <label>Verificar texto en<select value={language} onChange={(event) => setLanguage(event.target.value)}>
          <option value="es">Español</option><option value="en">Inglés</option>
        </select></label>
        <HintButton className="button primary" hint="Genera una propuesta de restauración para comparar con la imagen de origen."
          disabled={(!documentId && !file && !existingImage) || !engines.some((item) => item.id === engine && item.available)}
          onClick={() => void restore()}>{submitting ? 'Preparando…' : 'Restaurar'}</HintButton>
      </div>
    </fieldset>
    {job && <div className="restoration-result">
      <p className="small" role="status">{sourceLabel} · {cancelling && running ? 'Cancelando…' : job.stage}</p>
      {running && <>
        <progress aria-label="Progreso de restauración" value={job.progress} max={100} />
        <button className="button" disabled={cancelling} onClick={() => void cancel()}>Cancelar restauración</button>
      </>}
      {job.error && <p className="error small" role="alert">{job.error}</p>}
      {job.comparison && <>
        <p className="small">{job.comparison.reason || messages[job.comparison.state]}</p>
        <button className="button" onClick={() => dialog.current?.showModal()}>Comparar restauración</button>
      </>}
    </div>}
    {error && <p className="error small" role="alert">{error}</p>}
    <dialog ref={dialog} onClick={(event) => { if (event.target === event.currentTarget) dialog.current?.close() }}>
      {job?.comparison && <div className="dialog-content restoration-dialog">
        <div className="panel-title"><h2>Restauración · {sourceLabel}</h2><button className="button" onClick={() => dialog.current?.close()}>Cerrar</button></div>
        <label className="restoration-zoom">Vista de comparación
          <select value={zoom} onChange={(event) => setZoom(event.target.value)}>
            <option value="fit">Ajustar al panel</option>
            <option value="pixels">Píxeles al 100 %</option>
          </select>
        </label>
        <div className={zoom === 'fit' ? 'comparison' : 'comparison restoration-native-size'}>
          <figure><figcaption>Original</figcaption><div className="preview-paper">
            <img loading="lazy" src={jobUrl + '/preview/source'} alt="Imagen original para comparar" />
          </div></figure>
          <figure><figcaption>Restaurada</figcaption><div className="preview-paper">
            <img loading="lazy" src={jobUrl + '/preview/result'} alt="Imagen restaurada para comparar" />
          </div></figure>
        </div>
        <p className="small">{messages[job.comparison.state]}</p>
        {job.comparison.differences.length > 0 && <div className="restoration-diffs">
          {job.comparison.differences.map((difference, index) => <div key={index} className="comparison">
            <p><strong>Original</strong><br />{difference.before.join('\n') || 'Sin texto detectado'}</p>
            <p><strong>Restaurada</strong><br />{difference.after.join('\n') || 'Sin texto detectado'}</p>
          </div>)}
        </div>}
        {job.metrics && <p className="muted small">{job.metrics.width} × {job.metrics.height} px · Motor {(job.metrics.elapsed_ms / 1000).toFixed(2)} s · RAM {job.metrics.peak_ram_mib} MiB · VRAM reservada {job.metrics.vram_reserved_mib} MiB</p>}
        {job.comparison.state === 'match' && <div className="annotation-form">
          <label className="check"><input type="checkbox" checked={reviewed} onChange={(event) => setReviewed(event.target.checked)} /> He comparado el texto y los gráficos de ambas imágenes.</label>
          <button className="button primary" disabled={!reviewed || exporting} onClick={() => void exportImage()}>
            {exporting ? 'Preparando copia…' : 'Exportar PNG derivado'}
          </button>
          <button className="button" disabled={!reviewed || !jobId} onClick={() => {
            if (jobId) { dialog.current?.close(); addRestored(jobId) }
          }}>Añadir restauración a la composición</button>
        </div>}
        {error && <p className="error small" role="alert">{error}</p>}
      </div>}
    </dialog>
  </section>
}
