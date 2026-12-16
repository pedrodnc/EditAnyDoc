import { useEffect, useState } from 'react'
import { HintButton } from './HintButton'
import { ensureOk, json } from './api'
import { imageAccept, imageMedia } from './ArtifactWorkspace'

type Workflow = 'generate' | 'edit'
type Source = { id: string; sha256: string }
type Profile = { id: string; label: string; steps: number; cfg: number; available: boolean; missing: Record<string, string> }
type Model = {
  id: string; label: string; quantization: string; capabilities: string; workflows: Workflow[]
  references: number; installed: boolean; ready: boolean; profiles: Profile[]
}
type Status = {
  available: boolean
  ready: boolean
  version: string | null
  models: Model[]
  dimensions: number[]
}
type Job = {
  id: string
  status: 'queued' | 'running' | 'cancelling' | 'completed' | 'failed' | 'cancelled'
  progress: number
  source: Source | null
  references?: Source[]
  settings: { model?: string; profile?: string; workflow: Workflow; prompt: string; width: number; height: number; seed: number }
  parameters?: { steps: number; cfg: number }
  created_at: string
  total_ms?: number
  error?: string
}
const base = '/api/visual'
const mutation = { 'X-Document-Studio': '1' }
const defaultModel = 'flux2-klein-4b'
const defaultLabel = 'FLUX.2 [klein] 4B · FP8'
const defaultWorkflows: Workflow[] = ['generate', 'edit']
const workflows = { generate: 'Generar imagen', edit: 'Editar imagen' }
const states = {
  queued: 'En cola', running: 'Procesando', cancelling: 'Cancelando',
  completed: 'Completado', failed: 'Error', cancelled: 'Cancelado',
}
const isActive = (job: Job) => ['queued', 'running', 'cancelling'].includes(job.status)
const jobUrl = (job: Job) => base + '/jobs/' + job.id
const sourceUrl = (source: Source) => base + '/images/' + source.id + '/preview'
const errorText = (error: unknown) => error instanceof Error ? error.message : 'La operación no se pudo completar.'

export function VisualStudio({ visible, linkedImage }: { visible: boolean; linkedImage?: Source }) {
  const [status, setStatus] = useState<Status>()
  const [jobs, setJobs] = useState<Job[]>([])
  const [selected, setSelected] = useState<string>()
  const [model, setModel] = useState(defaultModel)
  const [profile, setProfile] = useState('default')
  const [workflow, setWorkflow] = useState<Workflow>('generate')
  const [prompt, setPrompt] = useState('')
  const [width, setWidth] = useState(1024)
  const [height, setHeight] = useState(1024)
  const [seed, setSeed] = useState('')
  const [source, setSource] = useState<Source>()
  const [references, setReferences] = useState<Source[]>([])
  const [comparison, setComparison] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [hasMore, setHasMore] = useState(false)
  const [onDemand, setOnDemand] = useState(false)
  const [starting, setStarting] = useState(false)
  const active = jobs.find(isActive)
  const job = jobs.find((entry) => entry.id === selected)
  const otherResults = jobs.filter((entry) => entry.id !== selected && entry.status === 'completed')
  const other = otherResults.find((entry) => entry.id === comparison)
  const modelEntry = status?.models.find((entry) => entry.id === model)
  const modelProfile = modelEntry?.profiles.find((entry) => entry.id === profile)
  const allowed = modelEntry?.workflows ?? defaultWorkflows
  const referenceLimit = modelEntry?.references ?? 3
  const labelFor = (id = defaultModel) => status?.models.find((entry) => entry.id === id)?.label ?? (id === defaultModel ? defaultLabel : id)

  useEffect(() => {
    if (linkedImage) {
      setWorkflow('edit')
      setSource(linkedImage)
      setReferences([])
    }
  }, [linkedImage])

  useEffect(() => {
    if (!visible) return
    const controller = new AbortController()
    const refresh = async () => {
      try { setStatus(await json<Status>(base + '/status', { signal: controller.signal })) }
      catch { if (!controller.signal.aborted) setStatus(undefined) }
    }
    void refresh()
    void json<{ comfy_on_demand: boolean }>('/api/runtime', { signal: controller.signal })
      .then((runtime) => setOnDemand(runtime.comfy_on_demand)).catch(() => undefined)
    const timer = window.setInterval(() => void refresh(), 5000)
    void json<Job[]>(base + '/jobs', { signal: controller.signal }).then((items) => {
      setJobs(items)
      setHasMore(items.length === 50)
      setSelected((previous) => items.some((item) => item.id === previous) ? previous : items[0]?.id)
    }).catch((failure) => { if (!controller.signal.aborted) setError(errorText(failure)) })
    return () => { controller.abort(); window.clearInterval(timer) }
  }, [visible])

  const activeId = active?.id
  useEffect(() => {
    if (!visible || !activeId) return
    const controller = new AbortController()
    let timer: number
    const tick = async () => {
      try {
        const updated = await json<Job>(base + '/jobs/' + activeId, { signal: controller.signal })
        setJobs((items) => items.map((item) => item.id === activeId ? updated : item))
        if (!isActive(updated)) return
      } catch (failure) {
        if (!controller.signal.aborted) setError(errorText(failure))
      }
      if (!controller.signal.aborted) timer = window.setTimeout(() => void tick(), 750)
    }
    timer = window.setTimeout(() => void tick(), 400)
    return () => { controller.abort(); window.clearTimeout(timer) }
  }, [activeId, visible])

  async function perform(action: () => Promise<void>) {
    setError('')
    setBusy(true)
    try { await action() }
    catch (failure) { setError(errorText(failure)) }
    finally { setBusy(false) }
  }

  function chooseModel(id: string) {
    const entry = status?.models.find((item) => item.id === id)
    if (!entry) return
    setModel(id)
    setProfile(entry.profiles.find((item) => item.available)?.id ?? entry.profiles[0].id)
    if (!entry.workflows.includes(workflow)) setWorkflow(entry.workflows[0])
    setReferences((items) => items.slice(0, entry.references - 1))
  }

  function importImage(file?: File, additional = false) {
    if (!file) return
    void perform(async () => {
      const media = imageMedia(file)
      const imported = await json<Source>(base + '/images', {
        method: 'POST', headers: { ...mutation, 'Content-Type': media }, body: file,
      })
      if (additional) setReferences((items) => [...items, imported].slice(0, referenceLimit - 1))
      else setSource(imported)
    })
  }

  async function startComfy() {
    setError('')
    setStarting(true)
    try {
      await json('/api/runtime/comfyui', { method: 'POST', headers: mutation })
      setStatus(await json<Status>(base + '/status'))
    } catch (failure) { setError(errorText(failure)) }
    finally { setStarting(false) }
  }

  async function cancelComfyStart() {
    try { await json('/api/runtime/comfyui', { method: 'DELETE', headers: mutation }) }
    catch (failure) { setError(errorText(failure)) }
  }

  async function start() {
    const created = await json<Job>(base + '/jobs', {
      method: 'POST', headers: { ...mutation, 'Content-Type': 'application/json' },
      body: JSON.stringify({ model, profile, workflow, prompt, width, height,
        seed: seed === '' ? null : Number(seed), source_id: workflow === 'edit' ? source?.id : null,
        reference_ids: workflow === 'edit' ? references.map((item) => item.id) : [] }),
    })
    setSelected(created.id)
    setJobs((items) => [created, ...items])
  }

  async function cancel(current: Job) {
    const updated = await json<Job>(jobUrl(current), { method: 'DELETE', headers: mutation })
    setJobs((items) => items.map((item) => item.id === current.id ? updated : item))
  }

  async function download(current: Job) {
    const response = await fetch(jobUrl(current) + '/export', { method: 'POST', headers: mutation })
    await ensureOk(response)
    const href = URL.createObjectURL(await response.blob())
    const anchor = window.document.createElement('a')
    anchor.href = href
    anchor.download = 'estudio-ia-' + current.id.replaceAll('-', '').slice(0, 12) + '.png'
    anchor.click()
    window.setTimeout(() => URL.revokeObjectURL(href), 1000)
  }

  async function more() {
    const items = await json<Job[]>(base + '/jobs?offset=' + jobs.length)
    setHasMore(items.length === 50)
    setJobs((previous) => [...previous, ...items.filter((item) => !previous.some((entry) => entry.id === item.id))])
  }

  return <main className="visual-workspace" hidden={!visible} aria-labelledby="visual-title">
    <div className="visual-heading">
      <h2 id="visual-title">Estudio IA</h2>
      <span className={status?.ready ? 'local' : 'warning'} role="status">
        {status?.ready ? 'ComfyUI ' + (status.version ?? 'local') : status?.available ? 'Faltan pesos del modelo' : 'ComfyUI no disponible'}
      </span>
    </div>
    <div className="visual-layout">
      <form className="visual-card visual-form" onSubmit={(event) => { event.preventDefault(); void perform(start) }}>
        {onDemand && !status?.available && <div className="visual-task">
          {starting ? <>
            <span role="status">Iniciando ComfyUI…</span>
            <button type="button" className="button" onClick={() => void cancelComfyStart()}>Cancelar arranque</button>
          </> : <HintButton type="button" className="button" hint="Inicia el motor local que genera y edita imágenes en Estudio IA."
            onClick={() => void startComfy()}>Iniciar ComfyUI</HintButton>}
        </div>}
        <label>Modelo<select value={model} disabled={busy} onChange={(event) => chooseModel(event.target.value)}>
          {status?.models.length ? status.models.map((entry) => <option key={entry.id} value={entry.id}>
            {entry.label}{entry.installed ? '' : ' · faltan pesos'}
          </option>) : <option value={defaultModel}>{defaultLabel}</option>}
        </select></label>
        {modelEntry && <p className="muted small">{modelEntry.capabilities} {modelEntry.quantization}.</p>}
        <label>Workflow<select value={workflow} onChange={(event) => { setWorkflow(event.target.value as Workflow) }}>
          {allowed.map((id) => <option key={id} value={id}>{workflows[id]}</option>)}
        </select></label>
        {modelEntry && modelEntry.profiles.length > 1 && <label>Perfil<select value={profile} onChange={(event) => setProfile(event.target.value)}>
          {modelEntry.profiles.map((item) => <option key={item.id} value={item.id}>
            {item.label} · {item.steps} pasos · CFG {item.cfg}{item.available ? '' : ' · faltan pesos'}
          </option>)}
        </select></label>}
        {modelProfile && !modelProfile.available && <p className="muted small">
          Archivos pendientes: {Object.values(modelProfile.missing).join(', ')}
        </p>}
        {workflow === 'edit' && <div className="visual-input">
          <label>Imagen de referencia<input type="file" accept={imageAccept} disabled={busy}
            onChange={(event) => { importImage(event.currentTarget.files?.[0]); event.currentTarget.value = '' }} /></label>
          {source && <img src={sourceUrl(source)} alt="Imagen importada" />}
          {source && references.length < referenceLimit - 1 && <label>Añadir referencia<input type="file" accept={imageAccept} disabled={busy}
            onChange={(event) => { importImage(event.currentTarget.files?.[0], true); event.currentTarget.value = '' }} /></label>}
          {references.map((item, index) => <div key={item.id}>
            <img src={sourceUrl(item)} alt={`Referencia ${index + 2}`} />
            <button type="button" className="button" disabled={busy} onClick={() => setReferences((items) => items.filter((ref) => ref.id !== item.id))}>
              Quitar referencia {index + 2}
            </button>
          </div>)}
        </div>}
        <label>Instrucción<textarea rows={5} value={prompt} maxLength={4000} required
          onChange={(event) => setPrompt(event.target.value)}
          placeholder={workflow === 'generate' ? 'Un cartel de dos tintas con el título «ATLAS»…' : 'Cambia el fondo a verde y conserva el motivo central…'} /></label>
        <div className="visual-dimensions">
          {([['Ancho', width, setWidth], ['Alto', height, setHeight]] as const).map(([label, value, set]) =>
            <label key={label}>{label}<select value={value} onChange={(event) => set(Number(event.target.value))}>
              {(status?.dimensions ?? [512, 768, 1024, 1280, 1536]).map((n) => <option key={n} value={n}>{n} px</option>)}
            </select></label>)}
        </div>
        <label>Semilla <span className="muted small">opcional</span>
          <input type="number" min={0} max={4294967295} step={1} placeholder="Aleatoria" value={seed} onChange={(event) => setSeed(event.target.value)} />
        </label>
        <button className="button primary" disabled={!modelEntry?.ready || !modelProfile?.available || !!active || busy || !prompt.trim() || (workflow === 'edit' && !source)}>
          {workflows[workflow]}
        </button>
        {active && <div className="visual-task">
          <progress aria-label="Progreso de Estudio IA" max={100} value={active.progress || undefined} />
          <span>{states[active.status]}</span>
          <button type="button" className="button" disabled={busy || active.status === 'cancelling'} onClick={() => void perform(() => cancel(active))}>
            Cancelar trabajo
          </button>
        </div>}
        {error && <p className="error" role="alert">{error}</p>}
      </form>
      <section className="visual-card visual-result" aria-label="Previsualización">
        <div className="panel-title">
          <h2>{job?.source ? 'Comparación' : 'Previsualización'}</h2>
          {job?.status === 'completed' && <button className="button" disabled={busy} onClick={() => void perform(() => download(job))}>Exportar PNG</button>}
        </div>
        {job && <div className="visual-meta">
          <span>{labelFor(job.settings.model)}{job.parameters && ` · ${job.parameters.steps} pasos · CFG ${job.parameters.cfg}`}</span>
          <span>{states[job.status]} · {job.settings.width} × {job.settings.height} · semilla {job.settings.seed}</span>
          {job.total_ms !== undefined && <span>{(job.total_ms / 1000).toLocaleString('es-ES')} s</span>}
        </div>}
        {job?.error && <p className="error" role="alert">{job.error}</p>}
        {job && <p className="visual-instruction">{job.settings.prompt}</p>}
        {job?.status === 'completed' && otherResults.length > 0 && <label>Comparar con<select value={other?.id ?? ''} onChange={(event) => setComparison(event.target.value)}>
          <option value="">{job.source ? 'Imagen original' : 'Elegir del historial'}</option>
          {otherResults.map((item) => <option key={item.id} value={item.id}>{labelFor(item.settings.model)} · {item.settings.prompt.slice(0, 60)}</option>)}
        </select></label>}
        {job?.status === 'completed' ? <div className={'visual-comparison' + (job.source || other ? ' has-original' : '')}>
          {other ? <figure><figcaption>{labelFor(other.settings.model)}</figcaption>
            <img src={jobUrl(other) + '/result'} alt="Resultado de comparación" />
          </figure> : job.source && <figure><figcaption>Original</figcaption><img src={sourceUrl(job.source)} alt="Imagen original" /></figure>}
          <figure><figcaption>{other ? labelFor(job.settings.model) : job.source ? 'Editada con IA' : 'Generada con IA'}</figcaption>
            <img src={jobUrl(job) + '/result'} alt="Resultado de Estudio IA" /></figure>
        </div> : !job && <p className="muted visual-empty">El resultado aparecerá aquí cuando termine el trabajo.</p>}
      </section>
      <section className="visual-card visual-history" aria-label="Historial local">
        <h2>Historial local</h2>
        {!jobs.length && <p className="muted">Aún no hay trabajos.</p>}
        {jobs.map((item) => <button key={item.id} className="visual-history-item" aria-pressed={item.id === selected}
          onClick={() => { setSelected(item.id); setComparison('') }}>
          <span>{item.settings.prompt}</span><small>{labelFor(item.settings.model)} · {states[item.status]} · {new Date(item.created_at).toLocaleString('es-ES')}</small>
        </button>)}
        {hasMore && <button className="button" disabled={busy} onClick={() => void perform(more)}>Cargar más</button>}
      </section>
    </div>
  </main>
}
