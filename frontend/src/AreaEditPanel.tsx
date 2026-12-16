import type { EditArea, TextPageDraft } from './directText'
import type { OcrResult } from './api'
import type { AreaMetrics, DirectReport } from './useLocalized'

export const areaIssue = {
  overflow: 'El texto no cabe. Acórtalo o abre «Avanzado» para ajustar la zona, el tamaño o el interlineado.',
  font: 'La fuente elegida no está disponible. Elige otra en «Avanzado».',
  occupied: 'Hay contenido en el hueco. Ajusta la zona de inserción.',
}

type Props = {
  area: EditArea
  result: OcrResult
  metrics?: AreaMetrics
  method?: TextPageDraft['method']
  editable: boolean
  update: (area: EditArea) => void
  setMethod: (method: TextPageDraft['method']) => void
  redraw: () => void
}

export function AreaAdvanced({ area, result, metrics, method, editable, update, setMethod, redraw }: Props) {
  const style = area.style ?? {}
  function number(name: 'size' | 'baseline' | 'leading' | 'left' | 'right', label: string, value: number | undefined, min: number, max: number) {
    return <label>{label}<input type="number" step="any" min={min} max={max} key={value} defaultValue={value}
      onKeyDown={event => {
        if (event.key === 'Enter') { event.preventDefault(); event.currentTarget.blur() }
      }}
      onBlur={event => {
        const n = event.currentTarget.valueAsNumber
        if (n >= min && n <= max && n !== value) update(name === 'leading'
          ? { ...area, leading: n } : { ...area, style: { ...style, [name]: n } })
      }} /></label>
  }
  return <details>
    <summary>Avanzado</summary>
    {editable && <button type="button" className="button" onClick={redraw}>Ajustar región</button>}
    <div className="local-fields">
      <label className="wide">Método de PDF<select value={method ?? 'auto'}
        onChange={event => setMethod(event.target.value as TextPageDraft['method'])}>
        <option value="auto">Automático</option><option value="localized">Escaneo por región</option>
        <option value="page">Página como imagen</option>
      </select></label>
      <label className="wide">Muestra de estilo<select value={area.sample ?? ''}
        onChange={event => update({ ...area, sample: event.target.value ? Number(event.target.value) : undefined })}>
        <option value="">Estilo cercano</option>
        {result.regions.map(({ text }, i) => <option key={i} value={i}>{i + 1} · {text.slice(0, 35)}</option>)}
      </select></label>
      <label className="wide">Familia<select aria-label="Familia" value={style.family ?? ''} onChange={event =>
        update({ ...area, style: { ...style, family: event.target.value || undefined } })}>
        <option value="">{metrics?.style.family ?? 'Estimada'}</option>
        {['Arial', 'Arial Narrow', 'Calibri', 'Times New Roman', 'Georgia', 'Courier New'].map(name => <option key={name}>{name}</option>)}
      </select></label>
      <label>Variante<select aria-label="Variante" value={style.variant ?? metrics?.style.variant ?? 0}
        onChange={event => update({ ...area, style: { ...style, variant: +event.target.value } })}>
        {['Regular', 'Negrita', 'Cursiva', 'Negrita cursiva'].map((name, i) => <option key={i} value={i}>{name}</option>)}
      </select></label>
      <label>Color<input type="color" value={style.color ?? metrics?.style.color ?? '#222222'}
        onChange={event => update({ ...area, style: { ...style, color: event.target.value } })} /></label>
      {number('size', 'Tamaño (pt)', style.size ?? metrics?.style.size, 1, 144)}
      {number('leading', 'Interlineado (pt)', area.leading ?? metrics?.leading, 3, 180)}
      {number('baseline', 'Línea base ± (pt)', style.baseline ?? 0, -24, 24)}
      <label>Alineación<select value={area.align ?? metrics?.alignment ?? 'left'}
        onChange={event => update({ ...area, align: event.target.value as EditArea['align'] })}>
        <option value="left">Izquierda</option><option value="right">Derecha</option>
        <option value="center">Centrada</option><option value="justify">Justificada</option>
      </select></label>
      {number('left', 'Margen izquierdo ± (pt)', style.left ?? 0, -24, 24)}
      {number('right', 'Margen derecho ± (pt)', style.right ?? 0, -24, 24)}
    </div>
  </details>
}

export function AreaStatus({ metrics, issues }: { metrics?: AreaMetrics; issues: DirectReport['issues'] }) {
  return <>
    {metrics && <p className="small muted">
      Estilo estimado del escaneo · {metrics.style.family} · {metrics.style.size} pt · Interlineado {metrics.leading} pt. Puedes ajustarlo en «Avanzado».
    </p>}
    {issues.map(({ kind }) => <p role="alert" key={kind} className="small warning">{areaIssue[kind]}</p>)}
  </>
}
