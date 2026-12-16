import assert from 'node:assert/strict'
import { mkdtemp, rm } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { after, test } from 'node:test'
import { fileURLToPath } from 'node:url'
import { createServer } from '../frontend/node_modules/vite/dist/node/index.js'

const root = fileURLToPath(new URL('../frontend/', import.meta.url))
const cacheDir = await mkdtemp(join(tmpdir(), 'lds-test-vite-'))
const server = await createServer({ root, cacheDir, configFile: false,
  optimizeDeps: { noDiscovery: true }, server: { middlewareMode: true, ws: false } })
after(async () => {
  await server.close()
  await rm(cacheDir, { recursive: true, force: true })
})
const {
  adjacentCursor, exactMatches, interpretAreaInstruction, newTextPage, paragraphAt, paragraphRect, paragraphSelection,
  pieceText, projectLines, readingPoint, replacePieces, replaceSelection, rotatePoint, selectedText,
  textStops, withArea,
} = await server.ssrLoadModule('/src/directText.ts')
const { closestCursor, layoutRows, ocrStops, trimLineOverlap } = await server.ssrLoadModule('/src/directTextGeometry.ts')

const { move, newDraft, record } = await server.ssrLoadModule('/src/drafts.ts')

test('trim only the margins around fully selected OCR lines', () => {
  const { lines } = fixture().layout
  const rect = [0.09, 0.24, 0.48, 0.32]
  assert.deepEqual(trimLineOverlap(rect, lines).rect, [0.09, 0.255, 0.48, 0.32])
  assert.deepEqual(trimLineOverlap([0.09, 0.18, 0.51, 0.27], lines).rect, [0.09, 0.18, 0.51, 0.255])
  assert.match(trimLineOverlap([0.09, 0.18, 0.51, 0.32], lines).reason, /ya contiene/)
  assert.match(trimLineOverlap([0.2, 0.24, 0.3, 0.32], lines).reason, /ninguna línea/)
  assert.match(trimLineOverlap([0.6, 0.24, 0.7, 0.32], lines).reason, /no detectó/)
  lines[0].rect[3] = 0.28
  assert.match(trimLineOverlap(rect, lines).reason, /margen vertical/)
})

function fixture() {
  const first = [0.1, 0.2, 0.5, 0.25]
  const second = [0.1, 0.26, 0.45, 0.31]
  return {
    layout: {
      id: 'test-layout', version: 1, rotation: 0, tables: [], protected: [],
      regions: [{ rect: [0.1, 0.2, 0.5, 0.31], paragraphs: [[0, 1]] }],
      lines: [
        { index: 0, rect: first, words: [{ range: [4, 8], rect: [0.22, 0.2, 0.5, 0.25], geometry: 'ocr' }] },
        { index: 1, rect: second, words: [] },
      ],
    },
    language: 'es',
    regions: [{ text: 'Una línea', confidence: 0.98 }, { text: 'Otra línea', confidence: 0.93 }],
  }
}

test('overlapping OCR rows use the nearest line centre within the shared band', () => {
  const result = fixture()
  result.layout.lines[0].rect[3] = 0.28
  const rows = projectLines(result).flatMap(line => layoutRows(line, [], () => 0))
  assert.equal(closestCursor(rows, [0.3, 0.261], true).line, '0')
  assert.equal(closestCursor(rows, [0.3, 0.279], true).line, '1')
  assert.equal(closestCursor(rows, [0.9, 0.8], true), undefined)
})

test('a visual paragraph does not include nearby lines grouped by OCR', () => {
  const result = fixture()
  const boxes = [[0.2, 0.1, 0.9, 0.113], [0.2, 0.116, 0.6, 0.129],
    [0.2, 0.148, 0.9, 0.161], [0.2, 0.164, 0.7, 0.177], [0.2, 0.196, 0.8, 0.209]]
  result.layout.lines = boxes.map((rect, index) => ({ index, rect, words: [] }))
  result.layout.regions[0].paragraphs = [[0, 1, 2, 3, 4]]
  const paragraph = paragraphAt(result.layout, 1)
  assert.deepEqual(paragraph, [0, 1])
  const zone = paragraphRect(result.layout, paragraph)
  assert.ok(zone[0] < 0.2 && zone[2] > 0.9)
  assert.ok(zone[3] > 0.129 && zone[3] < 0.148)
  assert.deepEqual(paragraphAt(result.layout, 2), [2, 3])
  result.regions = boxes.map((rect, index) => ({ rect, text: 'Línea ' + index, confidence: 1 }))
  const lines = projectLines(result)
  const first = { line: '1', offset: 2 }
  const last = { line: '2', offset: 1 }
  const selected = paragraphSelection(result.layout, lines, first, last)
  assert.equal(selected.count, 2)
  assert.deepEqual(selected.selection, { anchor: { line: '0', offset: 0 }, focus: { line: '3', offset: 7 } })
  assert.deepEqual(selected.rect, paragraphRect(result.layout, [0, 1, 2, 3]))
  assert.deepEqual(paragraphSelection(result.layout, lines, last, first), selected)
})

test('exact search distinguishes repetitions and can select a phrase across rows', () => {
  const lines = [{ id: '0', text: 'día día' }, { id: '1', text: 'claro' }]
  assert.deepEqual(exactMatches(lines, 'día').map(match => match.anchor.offset), [0, 4])
  assert.deepEqual(exactMatches(lines, 'día claro'), [{
    anchor: { line: '0', offset: 4 }, focus: { line: '1', offset: 5 },
  }])
  assert.deepEqual(exactMatches(lines, 'dia'), [])
})

test('interpretation preserves the literal and confirmed areas keep history', () => {
  const literal = 'Árbol, ñ y café.\n ¿Qué más?'
  assert.deepEqual(interpretAreaInstruction('Borra el párrafo seleccionado y escribe en su lugar [' + literal + ']'),
    { action: 'replace', text: literal })
  assert.deepEqual(interpretAreaInstruction('Añade «Música.»'), { action: 'add', text: 'Música.' })
  assert.deepEqual(interpretAreaInstruction('Borra el párrafo seleccionado'), { action: 'replace', text: '' })
  assert.equal(interpretAreaInstruction('Cambia lo que quieras'), undefined)
  const draft = newTextPage(fixture())
  const first = { id: 'first', rect: [0.1, 0.2, 0.5, 0.3], action: 'replace', text: literal }
  const revision = withArea(withArea(draft, first), { ...first, text: '' })
  assert.equal(revision.areas.length, 1)
  assert.equal(revision.areas[0].text, '')
  const initial = newDraft({ id: 'pdf', name: 'Ficticio.pdf' })
  const edited = record(initial, 'Borrar', { ...initial.current, directText: { 1: revision } })
  assert.deepEqual(move(edited, true).current, initial.current)
  assert.deepEqual(move(move(edited, true), false).current, edited.current)
})

test('pieces retain original offsets after independent edits and editing inserted text', () => {
  const original = 'abcdef'
  const first = replacePieces([{ start: 0, end: 6 }], 1, 2, 'XY')
  const second = replacePieces(first, 2, 3, '!')
  const third = replacePieces(second, 5, 6, '')
  assert.equal(pieceText(third, original), 'aX!cdf')
  assert.deepEqual(third, [{ start: 0, end: 1 }, { text: 'X!' }, { start: 2, end: 4 }, { start: 5, end: 6 }])
})

test('backward multiline selection removes only selected pieces and joins logically', () => {
  const result = fixture()
  const draft = newTextPage(result)
  const lines = projectLines(result)
  const selection = { anchor: { line: '1', offset: 5 }, focus: { line: '0', offset: 4 } }
  assert.equal(selectedText(lines, selection), 'línea\nOtra ')
  const change = replaceSelection(result, draft, lines, selection, 'nueva ')
  assert.deepEqual(change.cursor, { line: '0', offset: 10 })
  const projected = projectLines(result, change.draft)
  assert.deepEqual(projected.map((line) => [line.text, line.separator]),
    [['Una nueva ', ''], ['línea', '\n\n']])
  assert.deepEqual(change.draft.lines[1].pieces, [{ start: 5, end: 10 }])
})

test('caret snaps to graphemes and rotation preserves pointer coordinates', () => {
  assert.deepEqual(textStops('n\u0303🙂x'), [0, 2, 4, 5])
  const line = { id: '0', text: 'n\u0303🙂x' }
  assert.deepEqual(adjacentCursor([line], { line: '0', offset: 4 }, -1), { line: '0', offset: 2 })
  for (const angle of [0, 90, 180, 270]) {
    assert.deepEqual(readingPoint(rotatePoint([0.125, 0.75], angle), angle), [0.125, 0.75])
  }
})

test('hit testing uses the OCR word pixels and stops outside protected space', () => {
  const [line] = projectLines(fixture())
  assert.equal(ocrStops(line).find((stop) => stop.offset === 4).x, 0.22)
  const row = layoutRows(line, [], () => 0)
  assert.equal(closestCursor(row, [0.22, 0.23], true).offset, 4)
  assert.equal(closestCursor(row, [0.7, 0.23], true), undefined)
  const [edit] = layoutRows({ ...line, edited: true }, [[0.35, 0.2, 0.36, 0.25]], () => 0.05)
  assert.equal(edit.rect[2], 0.35)
  assert.equal(edit.overflow, true)
})

test('old drafts accept direct edits and undo a typing group as one change', () => {
  const old = newDraft({ id: 'old', name: 'Ficticio.pdf' })
  const page = newTextPage(fixture())
  const first = record(old, 'Primera letra', { ...old.current, directText: { 1: page } }, 'typing')
  const second = record(first, 'Segunda letra', { ...first.current, directText: { 1: { ...page,
    lines: { 0: { pieces: [{ text: 'dos' }] } } } } }, 'typing')
  assert.equal(second.past.length, 1)
  assert.deepEqual(move(second, true).current, old.current)
  assert.deepEqual(move(move(second, true), false).current, second.current)
})

test('localized stops keep the original suffix anchored after astral Unicode and a deletion', async () => {
  const { localizedRow } = await server.ssrLoadModule('/src/directTextGeometry.ts')
  const line = { id: '0', rect: [0,0,1,1], text: '😀ñD', edited: true }
  const span = { start: 1, end: 3, text: 'ñ', rect: [.2,0,.8,1], advances: [0,.1] }
  const row = localizedRow(line, '😀BCD', { stops: [0,.2,.4,.8,1], spans: [span] })
  assert.deepEqual(row.stops, [{offset:0,x:0}, {offset:2,x:.2}, {offset:3,x:.8}, {offset:4,x:1}])
  const deleted = localizedRow({ ...line, text: '😀' }, '😀BCD', {
    stops: [0,.2,.4,.8,1], spans: [{ ...span, end: 4, text: '', advances: [0] }],
  })
  assert.deepEqual(deleted.stops.at(-1), {offset:2,x:.2})
})

test('localized adjustments survive typing and restoring a history entry', () => {
  const result = fixture()
  const draft = newTextPage(result)
  draft.lines[0] = { pieces: [{text:'A'},{start:3,end:9}], adjustments: {'0-3':{size:12}} }
  const cursor = {line:'0',offset:1}
  const change = replaceSelection(result,draft,projectLines(result,draft),{anchor:cursor,focus:cursor},'B')
  assert.deepEqual(change.draft.lines[0].adjustments,draft.lines[0].adjustments)
})
