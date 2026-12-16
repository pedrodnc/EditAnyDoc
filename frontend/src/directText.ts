import type { OcrLayout, OcrResult, Rect } from './api'

export type Point = [number, number]
export type Piece = { start: number; end: number } | { text: string }
export type Adjustment = {
  family?: string; variant?: number; size?: number; color?: string
  sample?: number; baseline?: number; left?: number; right?: number
}
type LineChange = { adjustments?: Record<string, Adjustment>; pieces: Piece[]; joinNext?: boolean }

export type EditArea = {
  id: string; rect: Rect; action: 'replace' | 'add'; text: string
  style?: Adjustment; sample?: number; leading?: number; align?: 'left' | 'center' | 'right' | 'justify'
  background?: string
}

export type TextPageDraft = {
  source: string
  language: OcrResult['language']
  lines: Record<number, LineChange>
  additions: { id: string; point: Point; text: string }[]
  areas?: EditArea[]
  method?: 'auto' | 'localized' | 'page' | 'text'
}

export type Cursor = { line: string; offset: number }
export type TextSelection = { anchor: Cursor; focus: Cursor }

export type TextLine = {
  id: string
  rect: Rect
  text: string
  separator: string
  confidence?: number
  source?: OcrLayout['lines'][number]
  edited: boolean
}

export function newTextPage(result: OcrResult & { layout: OcrLayout }): TextPageDraft {
  return { source: result.layout.id, language: result.language, lines: {}, additions: [] }
}

export function rotatePoint([x, y]: Point, angle: OcrLayout['rotation']): Point {
  switch (angle) {
    case 90: return [1 - y, x]
    case 180: return [1 - x, 1 - y]
    case 270: return [y, 1 - x]
    default: return [x, y]
  }
}

export function readingPoint(point: Point, angle: OcrLayout['rotation']): Point {
  return rotatePoint(point, ((360 - angle) % 360) as OcrLayout['rotation'])
}

export function rectangle(a: Point, b: Point): Rect {
  return [Math.min(a[0], b[0]), Math.min(a[1], b[1]), Math.max(a[0], b[0]), Math.max(a[1], b[1])]
}

export function paragraphAt(layout: OcrLayout, line: number): number[] {
  const group = layout.regions.flatMap(region => region.paragraphs).find(rows => rows.includes(line)) ?? [line]
  const edges = group.map(index => layout.lines[index].rect)
  const steps = edges.slice(1).map((edge, i) => edge[1] - edges[i][1]).filter(step => step > 0).sort((a, b) => a - b)
  const rhythm = steps[Math.floor((steps.length - 1) / 4)] ?? 0
  const at = group.indexOf(line)
  function breaks(i: number) {
    const [above, below] = edges.slice(i, i + 2)
    if (!above || !below) return true
    const step = below[1] - above[1]
    return step <= 0 || step > Math.max(rhythm * 1.4, (above[3] - above[1]) * 1.46) ||
      below[0] - above[0] > 0.045
  }
  let first = at, last = at
  while (first > 0 && !breaks(first - 1)) first--
  while (last + 1 < group.length && !breaks(last)) last++
  return group.slice(first, last + 1)
}

export function paragraphRect(layout: OcrLayout, group: number[]): Rect {
  const boxes = group.map(index => layout.lines[index].rect)
  const x = Math.max(0, Math.min(...boxes.map(box => box[0])) - 0.005)
  const y = Math.min(...boxes.map(box => box[1]))
  const r = Math.min(1, Math.max(...boxes.map(box => box[2])) + 0.006)
  const b = Math.max(...boxes.map(box => box[3]))
  const beside = layout.lines.filter((line, i) => !group.includes(i) && line.rect[2] > x && line.rect[0] < r)
  const prev = Math.max(0, ...beside.filter(line => line.rect[3] <= y).map(line => line.rect[3]))
  const next = Math.min(1, ...beside.filter(line => line.rect[1] >= b).map(line => line.rect[1]))
  return [x, Math.max(y - 0.0045, (prev + y) / 2), r, Math.min(b + 0.0045, (next + b) / 2)]
}

export function paragraphSelection(layout: OcrLayout, lines: TextLine[], a: Cursor, b: Cursor) {
  const start = lines.findIndex(line => line.id === a.line)
  const end = lines.findIndex(line => line.id === b.line)
  const first = lines[Math.min(start, end)]?.source
  const last = lines[Math.max(start, end)]?.source
  if (!first || !last) return
  const from = lines.findIndex(line => line.source?.index === paragraphAt(layout, first.index)[0])
  const to = lines.findIndex(line => line.source?.index === paragraphAt(layout, last.index).at(-1))
  const group = lines.slice(from, to + 1).flatMap(line => line.source ? [line.source.index] : [])
  if (!group.length) return
  return {
    rect: paragraphRect(layout, group),
    selection: { anchor: { line: lines[from].id, offset: 0 },
      focus: { line: lines[to].id, offset: lines[to].text.length } },
    count: new Set(group.map(index => paragraphAt(layout, index)[0])).size,
  }
}

export function exactMatches(lines: TextLine[], query: string) {
  const positions: { line: string; start: number; end: number }[] = []
  let stream = ''
  for (const line of lines) {
    positions.push({ line: line.id, start: stream.length, end: stream.length + line.text.length })
    stream += line.text + ' '
  }
  const phrase = query.trim()
  const matches: TextSelection[] = []
  if (!phrase) return matches
  for (let at = stream.indexOf(phrase); at >= 0; at = stream.indexOf(phrase, at + 1)) {
    const last = at + phrase.length
    const start = positions.find(pos => at >= pos.start && at < pos.end)
    const end = positions.find(pos => last > pos.start && last <= pos.end)
    if (start && end) matches.push({
      anchor: { line: start.line, offset: at - start.start },
      focus: { line: end.line, offset: last - end.start },
    })
  }
  return matches
}

export function withArea(draft: TextPageDraft, area: EditArea): TextPageDraft {
  const areas = draft.areas ?? []
  return { ...draft, areas: areas.some(old => old.id === area.id)
    ? areas.map(old => old.id === area.id ? area : old) : [...areas, area] }
}

export function interpretAreaInstruction(instruction: string) {
  const normalized = instruction.trim()
  const replacement = /^(?:borra|elimina) .+? y escribe en su lugar\s+([\s\S]+)$/iu.exec(normalized)
  const addition = /^(?:añade|inserta)\s+([\s\S]+)$/iu.exec(normalized)
  const literal = replacement?.[1] ?? addition?.[1]
  if (literal !== undefined) {
    const wrapped = /^\[([\s\S]*)\]$/u.exec(literal) ?? /^«([\s\S]*)»$/u.exec(literal)
    return { action: addition ? 'add' as const : 'replace' as const, text: wrapped?.[1] ?? literal }
  }
  if (/^(?:borra|elimina)(?: (?:el |todo el )?(?:párrafo|texto)(?: seleccionado)?)?\.?$/iu.test(normalized)) {
    return { action: 'replace' as const, text: '' }
  }
  return undefined
}

function length(piece: Piece) {
  return 'text' in piece ? piece.text.length : piece.end - piece.start
}

export function pieceText(pieces: Piece[], original: string): string {
  return pieces.map((piece) => 'text' in piece ? piece.text : original.slice(piece.start, piece.end)).join('')
}

function slicePieces(pieces: Piece[], start: number, end: number) {
  let offset = 0
  const kept: Piece[] = []
  for (const piece of pieces) {
    const last = offset + length(piece)
    const a = Math.max(start, offset) - offset
    const b = Math.min(end, last) - offset
    if (b > a) kept.push('text' in piece ? { text: piece.text.slice(a, b) } : {
      start: piece.start + a, end: piece.start + b,
    })
    offset = last
  }
  return kept
}

export function replacePieces(pieces: Piece[], start: number, end: number, text: string): Piece[] {
  const combined = [...slicePieces(pieces, 0, start), ...(text ? [{ text }] : []),
    ...slicePieces(pieces, end, Infinity)]
  const merged: Piece[] = []
  for (const piece of combined) {
    const last = merged.at(-1)
    if (last && 'text' in last && 'text' in piece) last.text += piece.text
    else if (last && 'end' in last && 'start' in piece && last.end === piece.start) last.end = piece.end
    else merged.push(piece)
  }
  return merged
}

export function additionRect([x, y]: Point): Rect {
  return [x, y, Math.min(1, x + 0.18), Math.min(1, y + 0.023)]
}

export function projectLines(result: OcrResult & { layout: OcrLayout }, draft?: TextPageDraft): TextLine[] {
  const lines = result.layout.regions.flatMap((region) => region.paragraphs.flatMap((paragraph) =>
    paragraph.map((index, pos) => {
      const source = result.layout.lines[index]
      const original = result.regions[index]
      const change = draft?.lines[index]
      const text = change ? pieceText(change.pieces, original.text) : original.text
      return {
        id: String(index), rect: source.rect, source, confidence: original.confidence,
        text,
        separator: change?.joinNext ? '' : pos === paragraph.length - 1 ? '\n\n' : '\n',
        edited: text !== original.text,
      }
    })))
  return [...lines, ...(draft?.additions ?? []).map((item) => ({
    id: item.id, rect: additionRect(item.point), text: item.text, separator: '\n\n', edited: true,
  }))]
}

export function orderedRange(lines: TextLine[], selection: TextSelection) {
  const { anchor, focus } = selection
  const a = lines.findIndex((line) => line.id === anchor.line)
  const b = lines.findIndex((line) => line.id === focus.line)
  if (a < 0 || b < 0) return undefined
  return a < b || (a === b && anchor.offset <= focus.offset)
    ? { first: a, last: b, start: anchor.offset, end: focus.offset }
    : { first: b, last: a, start: focus.offset, end: anchor.offset }
}

export function selectedText(lines: TextLine[], selection: TextSelection): string {
  const range = orderedRange(lines, selection)
  if (!range) return ''
  const { first, last, start, end } = range
  return lines.slice(first, last + 1).map((line, index) => {
    const position = index + first
    return line.text.slice(position === first ? start : 0, position === last ? end : undefined)
      + (position === last ? '' : line.separator)
  }).join('')
}

export function replaceSelection(
  result: OcrResult & { layout: OcrLayout }, draft: TextPageDraft, lines: TextLine[],
  selection: TextSelection, text: string,
): { draft: TextPageDraft; cursor: Cursor } | undefined {
  const range = orderedRange(lines, selection)
  if (!range || selectedText(lines, selection) === text) return undefined
  const { first, last, start, end } = range
  const origin = lines[first]
  const changed = { ...draft.lines }
  const inserted = [...draft.additions]
  for (let position = first; position <= last; position++) {
    const line = lines[position]
    const a = position === first ? start : 0
    const b = position === last ? end : line.text.length
    const replacement = position === first ? text : ''
    if (line.source) {
      const { index } = line.source
      const original = result.regions[index].text
      const pieces = replacePieces(changed[index]?.pieces ?? [{ start: 0, end: original.length }], a, b, replacement)
      const joinNext = changed[index]?.joinNext || position < last
      if (!joinNext && pieceText(pieces, original) === original) delete changed[index]
      else changed[index] = { ...changed[index], pieces, joinNext }
    } else {
      const index = inserted.findIndex((item) => item.id === line.id)
      inserted[index] = { ...inserted[index], text: line.text.slice(0, a) + replacement + line.text.slice(b) }
    }
  }
  return {
    draft: { ...draft, lines: changed, additions: inserted },
    cursor: { line: origin.id, offset: start + text.length },
  }
}

const graphemes = new Intl.Segmenter(undefined, { granularity: 'grapheme' })
const words = new Intl.Segmenter(undefined, { granularity: 'word' })

export function textStops(text: string): number[] {
  return [...Array.from(graphemes.segment(text), (part) => part.index), text.length]
}

export function wordRange(text: string, offset: number): [number, number] {
  const at = Math.max(0, Math.min(text.length - 1, offset))
  const part = words.segment(text).containing(at)
  return part ? [part.index, part.index + part.segment.length] : [0, 0]
}

export function adjacentCursor(lines: TextLine[], cursor: Cursor, direction: -1 | 1, word = false): Cursor {
  const index = lines.findIndex((line) => line.id === cursor.line)
  const line = lines[index]
  if (!line) return cursor
  const offsets = word ? [...Array.from(words.segment(line.text), (part) => part.index), line.text.length]
    : textStops(line.text)
  const offset = direction === -1
    ? offsets.findLast((n) => n < cursor.offset)
    : offsets.find((n) => n > cursor.offset)
  if (offset !== undefined) return { line: cursor.line, offset }
  const other = lines[index + direction]
  return other ? { line: other.id, offset: direction === 1 ? 0 : other.text.length } : cursor
}
