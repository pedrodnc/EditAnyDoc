import type { Rect } from './api'
import { textStops } from './directText'
import type { Cursor, Point, TextLine } from './directText'

type Stop = { offset: number; x: number }
export type VisualRow = {
  line: TextLine
  rect: Rect
  stops: Stop[]
  text: string
  overflow: boolean
}

export function intersects(a: Rect, b: Rect): boolean {
  return a[0] < b[2] && a[2] > b[0] && a[1] < b[3] && a[3] > b[1]
}

export function trimLineOverlap(zone: Rect, lines: { rect: Rect }[]): { rect?: Rect; reason?: string } {
  const [left, top, right, bottom] = zone
  const touched = lines.filter(line => intersects(zone, line.rect))
  const whole = touched.filter(({ rect }) =>
    rect[0] >= left && rect[1] >= top && rect[2] <= right && rect[3] <= bottom)
  if (!touched.length) return { reason: 'El OCR no detectó texto en esta zona.' }
  if (!whole.length) return { reason: 'El marco no incluye ninguna línea OCR completa.' }
  if (whole.length === touched.length) return { reason: 'La zona ya contiene solo líneas completas.' }

  const first = Math.min(...whole.map(line => line.rect[1]))
  const last = Math.max(...whole.map(line => line.rect[3]))
  let start = top
  let end = bottom
  for (const line of touched) {
    if (whole.includes(line)) continue
    const rect = line.rect
    if (rect[3] < first) start = Math.max(start, (rect[3] + first) / 2)
    else if (rect[1] > last) end = Math.min(end, (last + rect[1]) / 2)
    else return { reason: 'El OCR no separa las líneas con un margen vertical libre.' }
  }
  return { rect: [left, start, right, end] }
}

export function ocrStops(line: TextLine): Stop[] {
  const [left, , right] = line.rect
  let utf16 = 0
  const codePoints = Array.from(line.text, (character) => {
    const offset = utf16
    utf16 += character.length
    return offset
  })
  codePoints.push(utf16)
  const anchors = new Map<number, number>([[0, left], [line.text.length, right]])
  for (const word of line.source?.words ?? []) {
    const [start, end] = word.range.map((offset) => codePoints[offset])
    if (start === undefined || end === undefined) continue
    anchors.set(start, Math.max(left, word.rect[0]))
    anchors.set(end, Math.min(right, word.rect[2]))
  }
  const ordered = Array.from(anchors, ([offset, x]) => ({ offset, x }))
    .sort((a, b) => a.offset - b.offset)
  for (let index = 1; index < ordered.length; index++) {
    ordered[index].x = Math.max(ordered[index - 1].x, ordered[index].x)
  }
  const offsets = textStops(line.text)
  let index = 0
  return offsets.map((offset) => {
    while (index < ordered.length - 1 && ordered[index + 1].offset <= offset) index++
    const a = ordered[index]
    const b = ordered[index + 1]
    return { offset, x: b ? a.x + (b.x - a.x) * (offset - a.offset) / (b.offset - a.offset) : a.x }
  })
}

export function layoutRows(line: TextLine, obstacles: Rect[], measure: (text: string) => number): VisualRow[] {
  if (!line.edited) return [{ line, rect: line.rect, stops: ocrStops(line), text: line.text, overflow: false }]
  const [left, top, originalRight, bottom] = line.rect
  const height = Math.max(0.001, bottom - top)
  const result: VisualRow[] = []
  let offset = 0
  for (const text of line.text.split('\n')) {
    const y = top + result.length * height * 1.18
    if (y + height > 1 + Number.EPSILON || (result.length && obstacles.some((rect) =>
      intersects(rect, [left, y, Math.max(originalRight, left + measure(text)), y + height])))) {
      if (result.length) result[result.length - 1].overflow = true
      break
    }
    const crop = obstacles.reduce((edge, rect) => rect[0] >= left && rect[3] > y && rect[1] < y + height
      ? Math.min(edge, rect[0]) : edge, 1)
    const stops = textStops(text)
    let x = left
    const positions = stops.map((start, index) => {
      const position = { offset: offset + start, x }
      if (index + 1 < stops.length) x += measure(text.slice(start, stops[index + 1]))
      return position
    })
    const right = Math.min(crop, Math.max(x, result.length ? left : originalRight))
    result.push({
      line, rect: [left, y, right, Math.min(1, y + height)], text,
      stops: positions.map((stop) => ({ ...stop, x: Math.min(right, stop.x) })),
      overflow: x > crop || (!result.length && originalRight > crop),
    })
    offset += text.length + 1
  }
  return result
}

export function closestCursor(rows: VisualRow[], [x, y]: Point, strict: boolean, insideGlyph = false): Cursor | undefined {
  let distance = Infinity
  let closest: VisualRow | undefined
  for (const row of rows) {
    const [left, top, right, bottom] = row.rect
    const margin = (bottom - top) * 0.35
    const dx = Math.max(left - x, 0, x - Math.max(left + 0.004, right))
    const dy = Math.max(top - y, 0, y - bottom)
    const score = Math.hypot(dx, dy) + Math.abs(y - (top + bottom) / 2) * 0.01
    if ((!strict || (dx <= margin && dy <= margin)) && score < distance) {
      closest = row
      distance = score
    }
  }
  if (!closest) return undefined
  const { stops, line } = closest
  const found = stops.find((stop, index) => index === stops.length - 1 ||
    x < (insideGlyph ? stops[index + 1].x : (stop.x + stops[index + 1].x) / 2))
  return { line: line.id, offset: found?.offset ?? 0 }
}

export function positionOf(row: VisualRow, offset: number): number {
  return row.stops.find((stop) => stop.offset >= offset)?.x ?? row.stops.at(-1)?.x ?? row.rect[0]
}

export function localizedRow(line: TextLine, original: string, local: import('./useLocalized').LocalRow): VisualRow {
  const characters = Array.from(original)
  const positions: number[] = []
  let source = 0
  function retain(end: number) {
    while (source < end) {
      for (let i = 0; i < characters[source].length; i++) positions.push(local.stops[source])
      source++
    }
  }
  for (const span of local.spans) {
    retain(span.start)
    Array.from(span.text).forEach((character, i) => {
      const advance = span.advances[i] ?? span.advances.at(-1) ?? 0
      for (let unit = 0; unit < character.length; unit++) positions.push(span.rect[0] + advance)
    })
    source = span.end
  }
  retain(characters.length)
  const last = local.spans.at(-1)
  positions.push(last && last.end === characters.length
    ? last.rect[0] + (last.advances.at(-1) ?? 0) : local.stops.at(-1)!)
  const stops = textStops(line.text).map(offset => ({ offset, x: positions[offset] ?? line.rect[2] }))
  return { line, rect: line.rect, text: line.text, stops, overflow: local.spans.some(span => span.overflow) }
}
