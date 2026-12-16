import type { OcrResult } from './api'
import type { Adjustment, TextPageDraft } from './directText'
import type { Patch } from './useLocalized'

type Props = {
  draft: TextPageDraft
  result: OcrResult
  rows: Patch['rows']
  onChange: (draft: TextPageDraft) => void
}

export default function LocalInspector({ draft, result, rows, onChange }: Props) {
  return <section className="local-editor">
    <h2>Edición localizada</h2>
    <p className="small">Estilo aproximado · ajustes en puntos</p>
    {Object.entries(rows).map(([id, row]) => {
      const index = Number(id)
      const line = draft.lines[index]
      if (!line) return null
      return row.spans.map(({ style, key, text, ambiguous, missingFont, overflow }) => {
        const options = line.adjustments?.[key] ?? {}
        function set(next: Adjustment) {
          const adjustments = { ...line.adjustments, [key]: next }
          onChange({ ...draft, lines: { ...draft.lines, [index]: { ...line, adjustments } } })
        }
        const field = (name: 'left' | 'right' | 'size' | 'baseline', label: string) => {
          const value = options[name] ?? (name === 'size' ? style.size : 0)
          return <label>{label}<input type="number" step="0.25" min={name === 'size' ? 1 : -24}
            max={name === 'size' ? 144 : 24} key={value} defaultValue={value}
            onKeyDown={event => { if (event.key === 'Enter') event.currentTarget.blur() }}
            onBlur={event => {
              const input = event.currentTarget
              const number = input.valueAsNumber
              if (!Number.isFinite(number) || number < Number(input.min) || number > Number(input.max)) input.value = String(value)
              else if (number !== value) set({ ...options, [name]: number })
            }} /></label>
        }
        return <details key={id + ':' + key} open>
          <summary>Línea {index + 1} · {text ? text.slice(0, 30) : 'Borrado'}</summary>
          {ambiguous && <p className="warning">Límites estimados. Revisa los extremos y ajusta los bordes.</p>}
          {missingFont && <p className="warning" role="status">Fuente local no disponible. Elige otra familia o variante.</p>}
          {overflow && !missingFont && <p className="warning" role="status">No cabe el texto completo. Revisa el tamaño, la fuente y el espacio disponible.</p>}
          <div className="local-fields">
            {field('left', 'Borde izquierdo')}{field('right', 'Borde derecho')}
            {text && <>
              <label className="wide">Copiar estilo de
                <select value={options.sample ?? ''} onChange={event => set({
                  left: options.left, right: options.right,
                  sample: event.target.value === '' ? undefined : Number(event.target.value),
                })}>
                  <option value="">Línea original</option>
                  {result.regions.map((region, i) => i !== index && <option key={i} value={i}>
                    {i + 1} · {region.text.slice(0, 32)}
                  </option>)}
                </select>
              </label>
              <label className="wide">Familia
                <select value={options.family ?? style.family} onChange={event => set({ ...options, family: event.target.value })}>
                  {['Arial', 'Times New Roman', 'Georgia', 'Courier New', 'Calibri'].map(name => <option key={name}>{name}</option>)}
                </select>
              </label>
              <label>Variante<select value={options.variant ?? style.variant} onChange={event => set({ ...options, variant: Number(event.target.value) })}>
                {['Regular', 'Negrita', 'Cursiva', 'Ambas'].map((name, i) => <option key={i} value={i}>{name}</option>)}
              </select></label>
              <label>Color<input type="color" value={options.color ?? style.color}
                onChange={event => set({ ...options, color: event.target.value })} /></label>
              {field('size', 'Tamaño')}{field('baseline', 'Línea base ±')}
            </>}
          </div>
          <button className="button" onClick={() => set({})}>Restablecer ajustes</button>
        </details>
      })
    })}
  </section>
}
