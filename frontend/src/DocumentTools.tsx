import { useEffect, useState } from 'react'
import { HintButton } from './HintButton'
import { json } from './api'
import type { Block, FontFamily, FontVariant, Rect, Typography } from './api'

export function TemplateEditor({ value, editing, blocks, rect, onRect, onChange, onSave, onEdit, onRemove, onDiscard }:
  { value: Typography; editing?: number; blocks: Block[]; rect?: Rect; onRect: (rect: Rect) => void
    onChange: (value: Typography) => void; onSave: () => void
    onEdit: (index: number) => void; onRemove: (index: number) => void; onDiscard: () => void }) {
  const [fonts, setFonts] = useState<FontFamily[]>([])
  const [fontError, setFontError] = useState('')
  useEffect(() => {
    const controller = new AbortController()
    void json<FontFamily[]>('/api/document-fonts', { signal: controller.signal }).then(setFonts).catch(() => {
      if (!controller.signal.aborted) setFontError('No se pudo consultar el inventario de fuentes.')
    })
    return () => controller.abort()
  }, [])
  const face = fonts.find((font) => font.id === value.family)
  const variant: FontVariant = value.bold ? value.italic ? 'bold_italic' : 'bold' : value.italic ? 'italic' : 'regular'
  const unavailable = !!fonts.length && !face?.variants.includes(variant)
  const number = (label: string, key: 'size' | 'line_height' | 'indent' | 'paragraph_gap',
    min: number, max: number, step = 1) =>
    <label>{label}<input type="number" min={min} max={max} step={step} value={value[key]}
      onChange={(event) => onChange({ ...value, [key]: Number(event.target.value) })} /></label>
  const valid = value.size >= 5 && value.size <= 96 && value.line_height >= 1 && value.line_height <= 3 &&
    value.indent >= 0 && value.indent <= 72 && value.paragraph_gap >= 0 && value.paragraph_gap <= 72
  return <section className="annotations">
    <div className="panel-title"><h2>Editar texto</h2><span className="pill">{blocks.length}</span></div>
    {rect ? <div className="annotation-form">
      <label>Texto del bloque<textarea id="texto-del-bloque" rows={7} maxLength={4000} value={value.text}
        onKeyDown={(event) => {
          if (event.ctrlKey && event.key === 'Enter' && valid && !unavailable && value.text.trim() &&
              (editing !== undefined || blocks.length < 50)) { event.preventDefault(); onSave() }
        }}
        onChange={(event) => onChange({ ...value, text: event.target.value })} /></label>
      <div className="typography-grid">
        <label>Familia<select value={value.family}
          onChange={(event) => onChange({ ...value, family: event.target.value as Typography['family'] })}>
          {!fonts.length && <><option value="sans">Helvetica</option><option value="serif">Times</option><option value="mono">Courier</option></>}
          {!!fonts.length && !face && <option value={value.family}>{value.family} · no disponible</option>}
          {fonts.map((font) => <option key={font.id} value={font.id} disabled={!font.variants.length}>
            {font.name}{font.source === 'windows' ? ' · Windows' : ''}{!font.variants.length ? ' · no disponible' : ''}
          </option>) }
        </select></label>
        {number('Tamaño (pt)', 'size', 5, 96, 0.5)}
        <label>Color<input type="color" value={value.color}
          onChange={(event) => onChange({ ...value, color: event.target.value })} /></label>
        {number('Interlineado', 'line_height', 1, 3, 0.05)}
        <label>Alineación<select value={value.align}
          onChange={(event) => onChange({ ...value, align: event.target.value as Typography['align'] })}>
          <option value="left">Izquierda</option><option value="center">Centro</option><option value="right">Derecha</option>
          <option value="justify">Justificada</option>
        </select></label>
        {number('Sangría (pt)', 'indent', 0, 72)}
        {number('Entre párrafos (pt)', 'paragraph_gap', 0, 72)}
        <label className="check"><input type="checkbox" checked={!!value.bold}
          onChange={(event) => onChange({ ...value, bold: event.target.checked })} /> Negrita</label>
        <label className="check"><input type="checkbox" checked={!!value.italic}
          onChange={(event) => onChange({ ...value, italic: event.target.checked })} /> Cursiva</label>
      </div>
      <label>Separación de párrafos<select value={value.paragraph_break ?? 'newline'}
        onChange={(event) => onChange({ ...value, paragraph_break: event.target.value as Typography['paragraph_break'] })}>
        <option value="blank_line">Línea en blanco</option><option value="newline">Cada salto de línea</option>
      </select></label>
      {fontError && <p className="small error">{fontError}</p>}
      {unavailable && <p className="small error" role="alert">Variante no disponible. Elige otra familia o desactiva el estilo.</p>}
      {face && <div className="font-sample" aria-label="Muestra tipográfica"
        style={{ fontFamily: face.source === 'windows' ? '"' + face.name + '"' :
          face.id === 'mono' ? 'monospace' : face.id === 'serif' ? 'serif' : 'sans-serif',
          fontWeight: value.bold ? 'bold' : 'normal', fontStyle: value.italic ? 'italic' : 'normal', color: value.color }}>
        Águila · pingüino · ñ · ¿Qué? · 0123 €
      </div>}
      <details><summary>Límites del bloque (%)</summary>
        <div className="typography-grid">
          {['Izquierda', 'Superior', 'Derecha', 'Inferior'].map((label, index) =>
            <label key={label}>{label}<input type="number" step="0.5" min="0" max="100"
              onBlur={(event) => {
                if (!event.currentTarget.value) return
                const next = rect.map((edge, i) => index === i ? Number(event.currentTarget.value) / 100 : edge) as Rect
                if (next.every((edge) => edge >= 0 && edge <= 1) &&
                    next[2] - next[0] >= 0.005 && next[3] - next[1] >= 0.005) onRect(next)
                else event.currentTarget.value = String(Number((rect[index] * 100).toFixed(2)))
              }} key={rect[index]} defaultValue={Number((rect[index] * 100).toFixed(2))} /></label>)}
        </div>
      </details>
      <div className="history-buttons">
        <HintButton className="button primary" disabled={!valid || unavailable || !value.text.trim() || (editing === undefined && blocks.length >= 50)}
          hint="Guarda el bloque de plantilla en el borrador · Ctrl+Intro"
          onClick={onSave}>{editing === undefined ? 'Añadir bloque' : 'Guardar bloque'}</HintButton>
        <button className="button" onClick={onDiscard}>Cerrar edición</button>
      </div>
    </div> : <p className="small muted">Selecciona un bloque o una línea extraída en Página, o delimita una región.</p>}
    {blocks.map((block, index) => <div className="annotation-row" key={index}>
      <button className="annotation-jump" onClick={() => onEdit(index)}>Bloque {index + 1} · pág. {block.page}</button>
      <HintButton aria-label={'Quitar bloque ' + (index + 1)} hint="Elimina este bloque de plantilla del borrador."
        onClick={() => onRemove(index)}>×</HintButton>
      <small>{block.text}</small>
    </div>)}
  </section>
}
