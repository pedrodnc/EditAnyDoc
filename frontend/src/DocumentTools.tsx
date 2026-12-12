import { useEffect, useRef, useState } from 'react'
import { getOcr } from './api'
import type { Block, OcrResult, Rect, Typography } from './api'

export function TemplateEditor({ value, editing, allowed, blocks, active, onChange, onSave, onEdit, onRemove }:
  { value: Typography; editing?: number; allowed: boolean; blocks: Block[]; active: boolean
    onChange: (value: Typography) => void; onSave: () => void
    onEdit: (index: number) => void; onRemove: (index: number) => void }) {
  const number = (label: string, key: 'size' | 'line_height' | 'indent' | 'paragraph_gap',
    min: number, max: number, step = 1) =>
    <label>{label}<input type="number" min={min} max={max} step={step} value={value[key]}
      onChange={(event) => onChange({ ...value, [key]: Number(event.target.value) })} /></label>
  const valid = value.size >= 5 && value.size <= 96 && value.line_height >= 1 && value.line_height <= 3 &&
    value.indent >= 0 && value.indent <= 72 && value.paragraph_gap >= 0 && value.paragraph_gap <= 72
  return <section className="annotations">
    <div className="panel-title"><h2>Plantilla</h2><span className="pill">{blocks.length}</span></div>
    {active ? <div className="annotation-form">
      <label>Texto del bloque<textarea rows={4} maxLength={4000} value={value.text}
        onChange={(event) => onChange({ ...value, text: event.target.value })} /></label>
      <div className="typography-grid">
        <label>Familia<select value={value.family}
          onChange={(event) => onChange({ ...value, family: event.target.value as Typography['family'] })}>
          <option value="sans">Helvetica</option><option value="serif">Times</option><option value="mono">Courier</option>
        </select></label>
        {number('Tamaño (pt)', 'size', 5, 96, 0.5)}
        <label>Color<input type="color" value={value.color}
          onChange={(event) => onChange({ ...value, color: event.target.value })} /></label>
        {number('Interlineado', 'line_height', 1, 3, 0.05)}
        <label>Alineación<select value={value.align}
          onChange={(event) => onChange({ ...value, align: event.target.value as Typography['align'] })}>
          <option value="left">Izquierda</option><option value="center">Centro</option><option value="right">Derecha</option>
        </select></label>
        {number('Sangría (pt)', 'indent', 0, 72)}
        {number('Entre párrafos (pt)', 'paragraph_gap', 0, 72)}
      </div>
      <button className="button" disabled={!allowed || !valid || !value.text.trim() || (editing === undefined && blocks.length >= 50)}
        onClick={onSave}>{editing === undefined ? 'Añadir bloque' : 'Guardar bloque'}</button>
      {!allowed && <p className="small muted">Confirma la autorización de plantilla para editar el bloque.</p>}
    </div> : <p className="small muted">Elige un bloque detectado en Página o delimita una región.</p>}
    {blocks.map((block, index) => <div className="annotation-row" key={index}>
      <button className="annotation-jump" onClick={() => onEdit(index)}>Bloque {index + 1} · pág. {block.page}</button>
      <button aria-label={'Quitar bloque ' + (index + 1)} onClick={() => onRemove(index)}>×</button>
      <small>{block.text}</small>
    </div>)}
  </section>
}

export function OcrPanel({ id, page, corrections, onCorrect, onRegions, exportId, language, onLanguage }:
  { id: string; page: number; corrections: Record<string, string>
    onCorrect: (key: string, text: string) => void; onRegions: (regions: Rect[]) => void
    exportId?: string; language: OcrResult['language']; onLanguage: (language: OcrResult['language']) => void }) {
  const [source, setSource] = useState<'original' | 'copy'>('original')
  const copy = source === 'copy' ? exportId : undefined
  const [result, setResult] = useState<OcrResult | null>(null)
  const [selected, setSelected] = useState(0)
  const [text, setText] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const controller = useRef<AbortController>(null)
  const key = [copy ?? id, result?.engine, page, language, selected].join(':')
  const region = result?.regions[selected]
  const current = corrections[key] ?? region?.text ?? ''

  useEffect(() => {
    const active = new AbortController()
    controller.current = active
    setResult(null)
    setSelected(0)
    setError('')
    setBusy(false)
    onRegions([])
    void getOcr(id, page, language, false, active.signal, copy).then((value) => {
      if (!active.signal.aborted) {
        setResult(value)
        onRegions(copy ? [] : value?.regions.map((item) => item.rect) ?? [])
      }
    }).catch((failure) => {
      if (!active.signal.aborted) setError(failure.message)
    })
    return () => controller.current?.abort()
  }, [id, page, language, onRegions, copy])

  useEffect(() => setText(current), [current, key])

  async function run() {
    controller.current?.abort()
    const active = new AbortController()
    controller.current = active
    setBusy(true)
    setError('')
    try {
      const value = await getOcr(id, page, language, true, active.signal, copy)
      if (!active.signal.aborted) {
        setResult(value)
        setSelected(0)
        onRegions(copy ? [] : value?.regions.map((item) => item.rect) ?? [])
      }
    } catch (failure) {
      if (!active.signal.aborted) setError(failure instanceof Error ? failure.message : String(failure))
    } finally {
      if (!active.signal.aborted) setBusy(false)
    }
  }

  return <section className="annotations">
    <div className="panel-title"><h2>OCR</h2>{result && <span className="pill">{result.regions.length} regiones</span>}</div>
    <div className="annotation-form">
      {exportId && <label>Fuente OCR<select value={source} disabled={busy}
        onChange={(event) => setSource(event.target.value as 'original' | 'copy')}>
        <option value="original">Original</option><option value="copy">Última copia exportada</option>
      </select></label>}
      <label>Idioma<select value={language} disabled={busy}
        onChange={(event) => onLanguage(event.target.value as OcrResult['language'])}>
        <option value="es">Español</option><option value="en">Inglés</option>
      </select></label>
      <button className="button" disabled={busy} onClick={() => void run()}>{busy ? 'Reconociendo…' : 'Reconocer página'}</button>
      {error && <p className="small error" role="alert">{error}</p>}
      {result?.regions.length === 0 && <p className="small muted">No se detectó texto.</p>}
      {result && region && <div className="annotation-form">
        <label>Región reconocida<select value={selected} onChange={(event) => {
          const index = Number(event.target.value)
          setSelected(index)
          if (!copy) onRegions([result.regions[index].rect])
        }}>
          {result.regions.map((item, index) => <option key={index} value={index}>{index + 1} · {item.text.slice(0, 50)}</option>)}
        </select></label>
        <div className="small">Confianza OCR {Math.round(100 * region.confidence)} %
          {result.cached && <span className="muted"> · En caché</span>}</div>
        <p className="small extracted">{region.text}</p>
        <p className="small muted">{region.pdf_text === null ? 'Región sin referencia de texto PDF. Contrasta el OCR con la imagen.'
          : region.matches_pdf ? 'El OCR coincide con el texto extraíble del PDF.'
          : 'El OCR difiere del texto PDF: ' + region.pdf_text}</p>
        <label>Transcripción revisada<textarea rows={2} maxLength={2000}
          value={text} onChange={(event) => setText(event.target.value)} /></label>
        <button className="button" disabled={text === current} onClick={() => onCorrect(key, text)}>Guardar transcripción</button>
        {corrections[key] !== undefined && <small className="muted">Revisión guardada en el borrador.</small>}
      </div>}
    </div>
  </section>
}
