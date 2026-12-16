import { useEffect, useRef, useState } from 'react'
import { getOcr } from './api'
import type { OcrResult, Rect } from './api'

const noRegions = () => {}

function comparedText(text: string, differences: [number, number][] = []) {
  const characters = Array.from(text)
  let offset = 0
  const pieces = differences.map(([start, end]) => {
    const piece = <span key={start}>{characters.slice(offset, start).join('')}
      <mark title="Diferencia con el texto extraíble del PDF">{characters.slice(start, end).join('')}</mark></span>
    offset = end
    return piece
  })
  return <>{pieces}{characters.slice(offset).join('')}</>
}

function lineKey(id: string, result: OcrResult, index: number) {
  return [id, result.engine, result.page, result.language, index].join(':')
}

export type OcrReview = {
  corrections: Record<string, string>
  onCorrect: (key: string, text: string) => void
}

export function LineTranscript({ id, result, index, corrections, onCorrect }: OcrReview & {
  id: string; result: OcrResult; index: number
}) {
  const key = lineKey(id, result, index)
  const saved = corrections[key] ?? result.regions[index].text
  const [text, setText] = useState(saved)
  useEffect(() => setText(saved), [key, saved])
  return <div className="scan-editor">
    <label>Transcripción de la línea {index + 1}
      <textarea rows={2} maxLength={2000} value={text} onChange={event => setText(event.target.value)} />
    </label>
    <div className="scan-buttons">
      <button type="button" className="button primary" disabled={text === saved}
        onClick={() => onCorrect(key, text)}>Guardar corrección OCR</button>
      {text !== saved && <button type="button" className="button" onClick={() => setText(saved)}>Descartar</button>}
    </div>
    <small role="status">{text === saved && corrections[key] !== undefined && 'Corrección guardada. '}
      Solo se actualizan la transcripción y el TXT. El PDF se conserva.</small>
  </div>
}

function blocksOf(result: OcrResult) {
  return result.blocks ?? result.regions.map((_, index) => [index])
}

export function OcrPanel({ id, page, pages = 1, image = false, corrections, onCorrect, onRegions = noRegions,
  exportId, language, onLanguage, recognized }:
  { id: string; page: number; pages?: number; image?: boolean; corrections: Record<string, string>
    onCorrect: (key: string, text: string) => void; onRegions?: (regions: Rect[]) => void
    recognized?: OcrResult; exportId?: string; language: OcrResult['language']; onLanguage: (language: OcrResult['language']) => void }) {
  const [source, setSource] = useState<'original' | 'copy'>('original')
  const copy = source === 'copy' ? exportId : undefined
  const [result, setResult] = useState<OcrResult | null>(null)
  const [batch, setBatch] = useState<OcrResult[]>([])
  const [endPage, setEndPage] = useState(page)
  const [selected, setSelected] = useState(0)
  const [text, setText] = useState('')
  const [error, setError] = useState('')
  const [message, setMessage] = useState('')
  const [busy, setBusy] = useState('')
  const controller = useRef<AbortController>(null)
  const identity = copy ?? id
  const key = result ? lineKey(identity, result, selected) : ''
  const region = result?.regions[selected]
  const current = corrections[key] ?? region?.text ?? ''
  const blocks = result ? blocksOf(result) : []
  const activeBlock = blocks.findIndex((indices) => indices.includes(selected))
  const lowConfidence = region && region.confidence < 0.85

  useEffect(() => setBatch([]), [id, language, copy])
  useEffect(() => {
    const active = new AbortController()
    controller.current = active
    setResult(null)
    setSelected(0)
    setEndPage(page)
    setError('')
    setMessage('')
    setBusy('')
    onRegions([])
    void getOcr(id, page, language, false, active.signal, copy, image).then((value) => {
      if (!active.signal.aborted) {
        setResult(value)
        onRegions(copy ? [] : value?.regions.map((item) => item.rect) ?? [])
      }
    }).catch((failure) => {
      if (!active.signal.aborted) setError(failure.message)
    })
    return () => controller.current?.abort()
  }, [id, page, language, onRegions, copy, image])

  useEffect(() => setText(current), [current, key])
  useEffect(() => {
    if (!copy && !result && !busy && recognized?.page === page && recognized.language === language) {
      setResult(recognized)
    }
  }, [copy, result, busy, recognized, page, language])

  function select(index: number) {
    setSelected(index)
    if (!copy && result) onRegions([result.regions[index].rect])
  }

  async function run(last: number) {
    controller.current?.abort()
    const active = new AbortController()
    controller.current = active
    setError('')
    setMessage('')
    if (last > page) setBatch([])
    try {
      for (let number = page; number <= last; number++) {
        setBusy(last === page ? 'Reconociendo…' : `Reconociendo página ${number} de ${last}…`)
        const value = await getOcr(id, number, language, true, active.signal, copy, image)
        if (active.signal.aborted) return
        if (!value) continue
        if (number === page) {
          setResult(value)
          setSelected(0)
          onRegions(copy ? [] : value.regions.map((item) => item.rect))
        }
        if (last > page) setBatch((previous) => [...previous, value])
      }
    } catch (failure) {
      if (!active.signal.aborted) setError(failure instanceof Error ? failure.message : String(failure))
    } finally {
      if (!active.signal.aborted) setBusy('')
    }
  }

  const transcript = (value: OcrResult) => blocksOf(value).map((indices) => indices.map((index) =>
    corrections[lineKey(identity, value, index)] ?? value.regions[index].text).join('\n')).join('\n\n')

  function exportText(values: OcrResult[]) {
    const content = values.map((value) => (values.length > 1 ? 'Página ' + value.page + '\n' : '') + transcript(value)).join('\n\n')
    const url = URL.createObjectURL(new Blob([content], { type: 'text/plain;charset=utf-8' }))
    const link = document.createElement('a')
    link.href = url
    link.download = values.length > 1 ? 'transcripcion-ocr.txt' : `transcripcion-${values[0].page}.txt`
    link.click()
    window.setTimeout(() => URL.revokeObjectURL(url), 1000)
  }

  return <section className="annotations">
    <div className="panel-title"><h2>OCR</h2>{result && <span className="pill">{result.regions.length} líneas</span>}</div>
    <p className="small muted">La revisión guarda una transcripción. {image ? 'La imagen original se conserva.' : 'El PDF visible y su capa de texto se conservan.'}</p>
    <div className="annotation-form">
      {exportId && <label>Fuente OCR<select value={source} disabled={!!busy}
        onChange={(event) => setSource(event.target.value as 'original' | 'copy')}>
        <option value="original">Original</option><option value="copy">Última copia exportada</option>
      </select></label>}
      <label>Idioma<select value={language} disabled={!!busy}
        onChange={(event) => onLanguage(event.target.value as OcrResult['language'])}>
        <option value="es">Español</option><option value="en">Inglés</option>
      </select></label>
      <button className="button" disabled={!!busy} onClick={() => void run(page)}>{image ? 'Reconocer imagen' : 'Reconocer página'}</button>
      {!image && pages > page && <details><summary>OCR de varias páginas</summary>
        <label>Hasta la página<input type="number" min={page + 1} max={Math.min(page + 24, pages)}
          value={endPage} onChange={(event) => setEndPage(Number(event.target.value))} disabled={!!busy} /></label>
        <button className="button" disabled={!!busy || !Number.isInteger(endPage) || endPage <= page || endPage > Math.min(page + 24, pages)}
          onClick={() => void run(endPage)}>Reconocer intervalo</button>
      </details>}
      {busy && <p className="small" role="status">{busy}</p>}
      {busy.startsWith('Reconociendo página') && <button className="button" onClick={() => {
        controller.current?.abort()
        setBusy('')
        setMessage('Lote detenido. La página en curso puede terminar y quedar en caché.')
      }}>Detener lote</button>}
      {batch.length > 0 && <button className="button" disabled={!!busy} onClick={() => exportText(batch)}>Descargar lote TXT ({batch.length})</button>}
      {error && <p className="small error" role="alert">{error}</p>}
      {message && <p className="small" role="status">{message}</p>}
      {result?.regions.length === 0 && <p className="small muted">No se detectó texto.</p>}
      {result && region && <div className="annotation-form">
        <label>Bloque reconocido<select value={activeBlock} onChange={(event) => select(blocks[Number(event.target.value)][0])}>
          {blocks.map((indices, index) => <option key={index} value={index}>{index + 1} · {indices.length} líneas</option>)}
        </select></label>
        <label>Región reconocida<select value={selected} onChange={(event) => select(Number(event.target.value))}>
          {result.regions.map((item, index) => <option key={index} value={index}>{index + 1} · {item.text.slice(0, 50)}</option>)}
        </select></label>
        <div className="history-buttons">
          <button className="button" disabled={!selected} onClick={() => select(selected - 1)}>Línea anterior</button>
          <button className="button" disabled={selected + 1 >= result.regions.length} onClick={() => select(selected + 1)}>Línea siguiente</button>
        </div>
        <div className="small">Confianza OCR {Math.round(100 * region.confidence)} %
          {result.cached && <span className="muted"> · En caché</span>}</div>
        {(lowConfidence || region.text.includes('\uFFFD')) && <p className="small warning">
          {lowConfidence ? 'Línea dudosa. Comprueba los caracteres en la imagen.' : 'La línea contiene un carácter de sustitución.'}
        </p>}
        <p className="small extracted">{comparedText(region.text, region.differences)}</p>
        {region.words?.length ? <details><summary>Palabras detectadas</summary>
          <div className="ocr-words">{region.words.map((word, index) => <button key={index} className="button"
            onClick={() => { if (!copy) onRegions([word.rect]) }} disabled={image || !!copy}>{word.text}</button>)}</div>
        </details> : !result.blocks && <p className="small muted">Caché anterior. Reconoce la página para obtener palabras y bloques.</p>}
        {!image && <p className="small muted">{region.pdf_text === null ? 'Región sin referencia de texto PDF. Contrasta el OCR con la imagen.'
          : region.matches_pdf ? 'El OCR coincide con el texto extraíble del PDF.'
          : 'El OCR difiere del texto PDF: ' + region.pdf_text}</p>}
        <label>Transcripción revisada<textarea rows={2} maxLength={2000}
          value={text} onChange={(event) => setText(event.target.value)} /></label>
        <button className="button" disabled={text === current} onClick={() => onCorrect(key, text)}>Guardar transcripción</button>
        {corrections[key] !== undefined && <small className="muted">Revisión guardada en el borrador.</small>}
        <div className="history-buttons">
          <button className="button" onClick={() => void navigator.clipboard.writeText(transcript(result))
            .then(() => setMessage('Transcripción copiada.'))
            .catch(() => setMessage('No se pudo copiar. Puedes descargar el TXT.'))}>Copiar texto</button>
          <button className="button" onClick={() => exportText([result])}>Descargar TXT</button>
        </div>
      </div>}
    </div>
  </section>
}
