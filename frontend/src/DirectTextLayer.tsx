import type { Patch } from './useLocalized'
import { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import type { ClipboardEvent, KeyboardEvent, MouseEvent, PointerEvent } from 'react'
import { createPortal } from 'react-dom'
import type { OcrLayout, OcrResult, Rect } from './api'
import {
  additionRect, adjacentCursor, exactMatches, interpretAreaInstruction, newTextPage, orderedRange, paragraphSelection,
  projectLines, readingPoint, rectangle, replaceSelection, rotatePoint, selectedText, withArea, wordRange,
} from './directText'
import type { Cursor, EditArea, Point, TextPageDraft, TextSelection } from './directText'
import { closestCursor, intersects, layoutRows, localizedRow, positionOf, trimLineOverlap } from './directTextGeometry'
import type { VisualRow } from './directTextGeometry'
import { AreaAdvanced, AreaStatus } from './AreaEditPanel'
import { useLocalized } from './useLocalized'
import { useAreaAi } from './useAreaAi'
import { HintButton } from './HintButton'
import { LineTranscript, type OcrReview } from './OcrPanel'

type Props = OcrReview & {
  patch?: Patch
  compare: boolean
  result: OcrResult & { layout: OcrLayout }
  draft?: TextPageDraft
  enabled: boolean
  adding: false | 'area' | 'legacy'
  controls: HTMLDivElement | null
  documentId: string
  page: number
  scan: boolean
  ai: boolean
  onAdded: () => void
  onPending: (pending: boolean) => void
  onCommit: (draft: TextPageDraft, label: string, group?: string, patch?: Patch) => void
  onHistory: (undo: boolean) => void
}

const same = (a: Cursor, b: Cursor) => a.line === b.line && a.offset === b.offset
const collapsed = (cursor: Cursor): TextSelection => ({ anchor: cursor, focus: cursor })

export default function DirectTextLayer({ patch, compare, result, draft, enabled, adding, controls,
  documentId, page, scan, ai, onAdded, onPending, onCommit, onHistory, corrections, onCorrect }: Props) {
  const overlay = useRef<HTMLDivElement>(null)
  const canvas = useRef<HTMLCanvasElement>(null)
  const input = useRef<HTMLTextAreaElement>(null)
  const rows = useRef<VisualRow[]>([])
  const drag = useRef<{ pointer: number; anchor: Cursor } | null>(null)
  const drawing = useRef<{ pointer: number; from: Point } | null>(null)
  const highlight = useRef<HTMLDivElement>(null)
  const focusMatch = useRef(false)
  const searchInput = useRef<HTMLInputElement>(null)
  const composing = useRef(false)
  const typing = useRef<{ key: string; cursor: Cursor; time: number } | null>(null)
  const [dimensions, setDimensions] = useState({ width: 0, height: 0 })
  const [selection, setSelection] = useState<TextSelection>()
  const [focused, setFocused] = useState(false)
  const [notice, setNotice] = useState('')
  const [overflow, setOverflow] = useState(false)
  const [pendingAddition, setPendingAddition] = useState<TextPageDraft['additions'][number]>()
  const [query, setQuery] = useState('')
  const [searched, setSearched] = useState('')
  const [searchOpen, setSearchOpen] = useState(false)
  const [choosingParagraph, setChoosingParagraph] = useState(false)
  const [inspecting, setInspecting] = useState(false)
  const [inspected, setInspected] = useState<number>()
  const [paragraphCount, setParagraphCount] = useState(0)
  const [actions, setActions] = useState(false)
  const [marking, setMarking] = useState(false)
  const [drawn, setDrawn] = useState<Rect>()
  const [areaRect, setAreaRect] = useState<Rect>()
  const [existing, setExisting] = useState<EditArea>()
  const [editor, setEditor] = useState<EditArea>()
  const [draftPreview, setDraftPreview] = useState(false)
  const [method, setMethod] = useState<TextPageDraft['method']>()
  const [instruction, setInstruction] = useState<string>()
  const [deleting, setDeleting] = useState(false)
  const [comparing, setComparing] = useState(false)
  const aiJob = useAreaAi(documentId, page)
  const layout = result.layout
  const staged = useMemo(() => editor && draftPreview
    ? withArea({ ...(draft ?? newTextPage(result)), method: method ?? draft?.method }, editor) : undefined,
  [editor, draftPreview, draft, method, result])
  const stage = useLocalized(documentId, page, staged)
  const activePatch = !comparing && stage.patch ? stage.patch : patch
  const lines = useMemo(() => {
    const current = pendingAddition && enabled ? draft ?? newTextPage(result) : undefined
    return projectLines(result, current && pendingAddition
      ? { ...current, additions: [...current.additions, pendingAddition] }
      : draft)
  }, [result, draft, pendingAddition, enabled])
  const protectedAreas = useMemo(() => [...layout.protected, ...layout.tables.flatMap((table) => table.rules)], [layout])

  const active = selection && lines.some((line) => line.id === selection.anchor.line) &&
    lines.some((line) => line.id === selection.focus.line) ? selection : undefined
  const safeSelection = active && {
    anchor: clampCursor(active.anchor),
    focus: clampCursor(active.focus),
  }
  const range = safeSelection && orderedRange(lines, safeSelection)
  const line = range && lines[range.first]
  const matches = exactMatches(lines, searched)
  const inspectedLine = inspected === undefined ? undefined : layout.lines[inspected]
  const target = inspectedLine?.rect ?? drawn ?? editor?.rect ?? existing?.rect ?? areaRect ?? line?.rect
  const displayRect = target && rectangle(rotatePoint([target[0], target[1]], layout.rotation),
    rotatePoint([target[2], target[3]], layout.rotation))

  useLayoutEffect(() => {
    if (focusMatch.current && highlight.current) {
      highlight.current.scrollIntoView({ block: 'center', inline: 'nearest' })
      focusMatch.current = false
    }
  })
  useLayoutEffect(() => {
    if (editor) highlight.current?.scrollIntoView({ block: 'nearest', inline: 'nearest' })
  }, [editor?.id])

  const pending = enabled && !!editor
  useLayoutEffect(() => {
    onPending(pending)
    return () => onPending(false)
  }, [pending, onPending])

  useEffect(() => {
    if (!adding) return
    resetAction()
    setSelection(undefined)
    setNotice('')
  }, [adding])

  useLayoutEffect(() => {
    if (searchOpen) searchInput.current?.focus()
  }, [searchOpen])

  function chooseParagraph(anchor: Cursor, focus = anchor) {
    const expanded = paragraphSelection(layout, lines, anchor, focus)
    if (!expanded) return
    setAreaRect(expanded.rect)
    setSelection(expanded.selection)
    setParagraphCount(expanded.count)
    setActions(true)
  }

  function areaOperation(text: string, rect: Rect, action: EditArea['action'] = 'replace') {
    return { id: crypto.randomUUID(), rect, action, text }
  }

  function startOperation(text: string, deleting = false) {
    if (areaRect && scan) {
      const next = areaOperation(text, areaRect)
      if (deleting && !ai) {
        onCommit(withArea(draft ?? newTextPage(result), next), 'Borrar zona de texto')
        resetAction()
      } else {
        setDeleting(deleting)
        if (ai && !deleting) setInstruction('')
        setEditor(next)
      }
    } else if (deleting) commit('')
    else if (safeSelection) setEditor(areaOperation(text, line?.rect ?? [0, 0, 1, 1]))
  }

  function resetAction() {
    setInspecting(false)
    setInspected(undefined)
    setEditor(undefined)
    setExisting(undefined)
    setDraftPreview(false)
    setMarking(false)
    setDrawn(undefined)
    setAreaRect(undefined)
    setActions(false)
    setInstruction(undefined)
    setDeleting(false)
    setComparing(false)
    setParagraphCount(0)
    setChoosingParagraph(false)
    setNotice('')
  }

  function cancelEdit() {
    if (aiJob.starting) return
    if (!ai) resetAction()
    else void aiJob.discard().then(discarded => { if (discarded) resetAction() })
  }

  useEffect(() => {
    if (!enabled) return
    function escape(event: globalThis.KeyboardEvent) {
      if (event.key !== 'Escape' || event.defaultPrevented || document.querySelector('dialog[open]')) return
      if (editor) cancelEdit()
      else if (adding || marking || choosingParagraph || inspecting || actions) {
        resetAction()
        setSelection(undefined)
        onAdded()
      } else if (searchOpen) {
        setSearchOpen(false)
        setSearched('')
      } else return
      event.preventDefault()
    }
    window.addEventListener('keydown', escape)
    return () => window.removeEventListener('keydown', escape)
  })

  function startAddition(point: Point) {
    const [x, y] = point
    if (x > 0.975 || y > 0.975 || [...protectedAreas, ...lines.map(item => item.rect)]
      .some(rect => x >= rect[0] && x <= rect[2] && y >= rect[1] && y <= rect[3])) {
      setNotice('Elige un espacio libre para situar el texto.')
      return
    }
    const neighbors = layout.lines.map(item => item.rect)
      .filter(rect => Math.abs(rect[0] - x) < 0.045 && Math.abs(rect[1] - y) < 0.17)
    const left = Math.max(0, Math.min(x, ...neighbors.filter(rect => Math.abs(rect[0] - x) < 0.006).map(rect => rect[0])))
    const right = Math.min(0.985, Math.max(left + 0.18, ...neighbors.map(rect => rect[2])))
    const obstacles = [...protectedAreas, ...lines.map(item => item.rect)]
      .filter(rect => rect[1] > y && rect[2] > left && rect[0] < right)
    const bottom = Math.min(y + 0.14, 0.99, ...obstacles.map(rect => rect[1] - 0.002))
    if (bottom - y < 0.006) {
      setNotice('Elige un hueco con espacio entre líneas o marca otra región.')
      return
    }
    const rect: Rect = [left, y, right, bottom]
    resetAction()
    setAreaRect(rect)
    setEditor(areaOperation('', rect, 'add'))
    onAdded()
  }

  function clampCursor(cursor: Cursor): Cursor {
    const text = lines.find((line) => line.id === cursor.line)?.text ?? ''
    return { ...cursor, offset: Math.min(cursor.offset, text.length) }
  }

  useLayoutEffect(() => {
    if (!overlay.current) return
    const observer = new ResizeObserver(([entry]) => {
      const { width, height } = entry.contentRect
      setDimensions({ width, height })
    })
    observer.observe(overlay.current)
    return () => observer.disconnect()
  }, [])

  useLayoutEffect(() => {
    const { width, height } = dimensions
    const layer = canvas.current
    if (!layer || !width || !height) return
    const ratio = Math.min(window.devicePixelRatio || 1, 2)
    layer.width = Math.ceil(width * ratio)
    layer.height = Math.ceil(height * ratio)
    const ctx = layer.getContext('2d')
    if (!ctx) return
    ctx.scale(ratio, ratio)
    if (layout.rotation === 90) ctx.translate(width, 0)
    if (layout.rotation === 180) ctx.translate(width, height)
    if (layout.rotation === 270) ctx.translate(0, height)
    ctx.rotate(layout.rotation * Math.PI / 180)
    const turned = layout.rotation % 180 !== 0
    const w = turned ? height : width
    const h = turned ? width : height
    if (compare) return
    if (activePatch) ctx.drawImage(activePatch.image, 0, 0, w, h)
    const font = (rect: Rect) => Math.max(1, (rect[3] - rect[1]) * h * 0.96) + 'px Arial, sans-serif'
    const range = enabled && !areaRect && (focused || actions) && safeSelection ? orderedRange(lines, safeSelection) : undefined
    const caret = enabled && focused && safeSelection && same(safeSelection.anchor, safeSelection.focus)
      ? safeSelection.focus : undefined
    let hasOverflow = false
    rows.current = lines.flatMap((line, index) => {
      ctx.font = font(line.rect)
      ctx.fontKerning = 'none'
      const obstacles = line.edited ? [...protectedAreas, ...lines.filter((item) => item !== line).map((item) => item.rect)] : []
      const localized = line.source && activePatch?.rows[line.source.index]
      const visual = localized ? [localizedRow(line, result.regions[Number(line.id)].text, localized)] : layoutRows(line, obstacles, (text) => ctx.measureText(text).width / w)
      const caretRow = caret?.line === line.id
        ? visual.findLast((row) => row.stops[0].offset <= caret.offset)
        : undefined
      for (const row of visual) {
        const [left, top, right, bottom] = row.rect
        const x = left * w
        const y = top * h
        const rw = (right - left) * w
        const rh = (bottom - top) * h
        if (row.line.edited && !line.source) {
          ctx.save()
          ctx.beginPath()
          ctx.rect(x, y, rw, rh)
          ctx.clip()
          for (const rect of obstacles.filter((area) => intersects(area, row.rect))) {
            const clear = new Path2D()
            clear.rect(0, 0, w, h)
            clear.rect(rect[0] * w, rect[1] * h, (rect[2] - rect[0]) * w, (rect[3] - rect[1]) * h)
            ctx.clip(clear, 'evenodd')
            hasOverflow = true
          }
          ctx.fillStyle = '#172831'
          ctx.textBaseline = 'alphabetic'
          ctx.fillText(row.text, x, y + rh * 0.81)
          ctx.restore()
        }
        if (enabled && line.confidence !== undefined && line.confidence < 0.85) {
          ctx.fillStyle = '#97600f'
          ctx.fillRect(x, y + rh + 1, rw, 1)
        }
        if (range && index >= range.first && index <= range.last) {
          const first = index === range.first ? range.start : 0
          const last = index === range.last ? range.end : line.text.length
          const a = positionOf(row, first) * w
          const b = positionOf(row, last) * w
          ctx.fillStyle = '#3d92ec66'
          ctx.fillRect(a, y, b - a, rh)
        }
        if (row === caretRow && caret) {
          ctx.fillStyle = '#1460aa'
          ctx.fillRect(positionOf(row, caret.offset) * w, y, 2, rh)
        }
        if (row.overflow) {
          hasOverflow = true
          ctx.fillStyle = '#a74f20'
          ctx.fillRect(Math.max(x, x + rw - 3), y, 3, rh)
        }
      }
      return visual
    })
    setOverflow(hasOverflow)
  }, [dimensions, layout.rotation, lines, enabled, focused, actions, areaRect, safeSelection, protectedAreas, activePatch, compare, result])

  function eventPoint(event: MouseEvent<HTMLDivElement>): Point {
    const { left, top, width, height } = event.currentTarget.getBoundingClientRect()
    const clamp = (n: number) => Math.min(1, Math.max(0, n))
    return readingPoint([clamp((event.clientX - left) / width), clamp((event.clientY - top) / height)], layout.rotation)
  }

  function pointerDown(event: PointerEvent<HTMLDivElement>) {
    // Toolbar portals share React ancestry with the paper, but their pointers are outside it.
    if (compare || !enabled || event.button !== 0 || !event.isPrimary ||
      !event.currentTarget.contains(event.target as Node)) return
    event.preventDefault()
    typing.current = null
    setNotice('')
    const point = eventPoint(event)
    if (inspecting) {
      const cursor = closestCursor(rows.current, point, true)
      const source = cursor && lines.find(item => item.id === cursor.line)?.source
      setInspected(source?.index)
      if (!source) setNotice('No hay una línea OCR en ese punto.')
      return
    }
    if (marking) {
      drawing.current = { from: point, pointer: event.pointerId }
      event.currentTarget.setPointerCapture(event.pointerId)
      setDrawn(undefined)
      return
    }
    if (adding === 'area') {
      startAddition(point)
      return
    }
    if (adding) {
      const rect = additionRect(point)
      if (point[0] > 0.98 || point[1] > 0.97 || [...protectedAreas, ...lines.map((line) => line.rect)]
        .some((area) => intersects(rect, area))) {
        setNotice('Elige un espacio libre para situar el texto.')
        return
      }
      const id = crypto.randomUUID()
      setPendingAddition({ id, point, text: '' })
      input.current?.focus({ preventScroll: true })
      setSelection(collapsed({ line: id, offset: 0 }))
      onAdded()
      return
    }
    if (editor) return
    if (!choosingParagraph) resetAction()
    const found = draft?.areas?.find(({ rect }) =>
      point[0] >= rect[0] && point[0] <= rect[2] && point[1] >= rect[1] && point[1] <= rect[3])
    if (found) {
      setExisting(found)
      setActions(true)
      return
    }
    setPendingAddition(undefined)
    const cursor = closestCursor(rows.current, point, true)
    if (!cursor) {
      setSelection(undefined); setAreaRect(undefined); setActions(false); setParagraphCount(0)
      setNotice('No hay texto seleccionado. Haz clic sobre una línea o usa «Marcar zona».')
      return
    }
    input.current?.focus({ preventScroll: true })
    const anchor = event.shiftKey && safeSelection ? safeSelection.anchor : cursor
    drag.current = { pointer: event.pointerId, anchor }
    event.currentTarget.setPointerCapture(event.pointerId)
    if (choosingParagraph) chooseParagraph(anchor, cursor)
    else setSelection({ anchor, focus: cursor })
    setActions(true)
  }

  function multiClick(event: MouseEvent<HTMLDivElement>) {
    if (compare || !enabled || adding || marking || choosingParagraph || inspecting || editor || event.detail < 2 ||
      !event.currentTarget.contains(event.target as Node)) return
    const cursor = closestCursor(rows.current, eventPoint(event), true, true)
    const line = cursor && lines.find((item) => item.id === cursor.line)
    if (!line || !cursor) return
    if (event.detail >= 3) {
      const paragraph = layout.regions.flatMap((region) => region.paragraphs)
        .find((group) => group.some((index) => String(index) === line.id))
      const first = paragraph ? String(paragraph[0]) : line.id
      const last = paragraph ? String(paragraph.at(-1)) : line.id
      setSelection({ anchor: { line: first, offset: 0 }, focus: clampCursor({ line: last, offset: Infinity }) })
    } else {
      const [start, end] = wordRange(line.text, cursor.offset)
      setSelection({ anchor: { line: cursor.line, offset: start }, focus: { line: cursor.line, offset: end } })
    }
  }

  function commit(text: string, target = safeSelection, insertion = false) {
    if (ai) return
    text = text.replace(/\r\n?/g, '\n')
    if (text.length > 12000 || (text.match(/\n/g)?.length ?? 0) > 100) {
      setNotice('Reduce el fragmento pegado a 12 000 caracteres y 101 líneas.')
      return
    }
    const current = draft ?? newTextPage(result)
    if (pendingAddition) {
      if (!text) return
      const cursor = { line: pendingAddition.id, offset: text.length }
      const group = insertion ? crypto.randomUUID() : undefined
      if (group) typing.current = { key: group, cursor, time: performance.now() }
      setPendingAddition(undefined)
      onCommit({ ...current, additions: [...current.additions, { ...pendingAddition, text }] }, 'Añadir texto sobre la página', group)
      setSelection(collapsed(cursor))
      return
    }
    if (!target) return
    const change = replaceSelection(result, current, lines, target, text)
    if (!change) return
    const simple = insertion && same(target.anchor, target.focus)
    const now = performance.now()
    const previous = typing.current
    const group = simple ? previous && now - previous.time < 900 && same(previous.cursor, target.focus)
      ? previous.key : crypto.randomUUID() : undefined
    typing.current = group ? { key: group, cursor: change.cursor, time: now } : null
    onCommit(change.draft, text ? 'Editar texto sobre la página' : 'Borrar texto sobre la página', group)
    setSelection(collapsed(change.cursor))
    setNotice('')
    resetAction()
  }

  function copy(event: ClipboardEvent<HTMLTextAreaElement>, cut = false) {
    if (!safeSelection || same(safeSelection.anchor, safeSelection.focus)) return
    event.preventDefault()
    event.clipboardData.setData('text/plain', selectedText(lines, safeSelection))
    if (cut) commit('')
  }

  function keyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (composing.current || event.nativeEvent.isComposing) return
    const ctrl = event.ctrlKey || event.metaKey
    const key = event.key.toLowerCase()
    if (ctrl && (key === 'z' || key === 'y')) {
      event.preventDefault()
      typing.current = null
      setPendingAddition(undefined)
      onHistory(key === 'z' && !event.shiftKey)
      return
    }
    if (key === 'escape') {
      setPendingAddition(undefined)
      setSelection(undefined)
      setNotice('')
      onAdded()
      return
    }
    if (key === 'enter' && !ctrl) {
      event.preventDefault()
      commit('\n')
      return
    }
    if (!safeSelection) return
    const { anchor, focus } = safeSelection
    if (ctrl && key === 'a') {
      event.preventDefault()
      const first = lines[0]
      const last = lines.at(-1)
      if (first && last) setSelection({ anchor: { line: first.id, offset: 0 },
        focus: { line: last.id, offset: last.text.length } })
      return
    }
    if (key === 'backspace' || key === 'delete') {
      event.preventDefault()
      const edge = same(anchor, focus) ? adjacentCursor(lines, focus, key === 'backspace' ? -1 : 1, ctrl) : anchor
      commit('', { anchor: edge, focus })
      return
    }
    const direction = key === 'arrowup' || key === 'arrowleft' ? -1 : 1
    let cursor = focus
    const rowIndex = rows.current.findLastIndex((row) => row.line.id === focus.line && row.stops[0].offset <= focus.offset)
    const row = rows.current[rowIndex]
    if (key === 'arrowleft' || key === 'arrowright') {
      const range = orderedRange(lines, safeSelection)
      if (!event.shiftKey && !same(anchor, focus) && range) cursor = direction === -1
        ? { line: lines[range.first].id, offset: range.start } : { line: lines[range.last].id, offset: range.end }
      else cursor = adjacentCursor(lines, focus, direction, ctrl)
    } else if (key === 'arrowup' || key === 'arrowdown') {
      const next = rows.current[rowIndex + direction]
      if (row && next) cursor = closestCursor([next], [positionOf(row, focus.offset), (next.rect[1] + next.rect[3]) / 2], false) ?? focus
    } else if (key === 'home' || key === 'end') {
      const index = key === 'home' ? 0 : -1
      const edge = lines.at(index)
      if (ctrl && edge) cursor = { line: edge.id, offset: index === 0 ? 0 : edge.text.length }
      else if (row) cursor = { line: focus.line, offset: row.stops.at(index)?.offset ?? focus.offset }
    } else return
    event.preventDefault()
    typing.current = null
    setSelection({ anchor: event.shiftKey ? anchor : cursor, focus: cursor })
  }

  const trimmed = marking && drawn && editor?.action !== 'add' && !drawing.current
    ? trimLineOverlap(drawn, layout.lines) : undefined
  const actionsVisible = enabled && !compare && !!displayRect && (actions || drawn || editor) && (!marking || !!drawn)
  const selectedFragment = safeSelection && selectedText(lines, safeSelection)
  const blockEdit = scan && !!editor && (!!areaRect || !!existing || editor.action === 'add')
  const pendingIssues = stage.patch?.issues.filter(issue => !issue.area || issue.area === editor?.id) ?? []
  const aiEditing = ai && blockEdit && editor?.action === 'replace'
  const aiBusy = aiJob.running || aiJob.starting
  const ready = !!stage.patch && !pendingIssues.length
  const hasLiteral = deleting || !!editor?.text.trim()
  const canChoose = !editor && !compare
  function applyInstruction() {
    const operation = interpretAreaInstruction(instruction ?? '')
    if (!operation || !editor || operation.action !== editor.action) {
      setNotice('Usa «Borra el párrafo seleccionado», «Borra el párrafo seleccionado y escribe en su lugar […]» o «Añade […]» tras marcar un hueco.')
      return
    }
    setNotice('')
    setDeleting(operation.action === 'replace' && !operation.text)
    setEditor({ ...editor, text: operation.text })
    setInstruction(undefined)
  }
  function openMatch(match: TextSelection) {
    resetAction()
    setSelection(match)
    setActions(true)
    setSearchOpen(false)
    setSearched('')
    focusMatch.current = true
  }
  return <div data-patch={!!activePatch} ref={overlay} className={'direct-text-layer ' + (enabled ? adding || marking ? 'placing' : 'editing-text' : '')}
    onPointerDown={pointerDown} onClick={multiClick}
    onPointerMove={(event) => {
      if (drawing.current?.pointer === event.pointerId) {
        setDrawn(rectangle(drawing.current.from, eventPoint(event)))
        return
      }
      const current = drag.current
      if (current?.pointer !== event.pointerId) return
      const cursor = closestCursor(rows.current, eventPoint(event), false)
      if (cursor && choosingParagraph) chooseParagraph(current.anchor, cursor)
      else if (cursor) setSelection({ anchor: current.anchor, focus: cursor })
    }}
    onPointerUp={event => {
      if (choosingParagraph && drag.current?.pointer === event.pointerId) setChoosingParagraph(false)
      if (drawing.current?.pointer !== event.pointerId) return
      const rect = rectangle(drawing.current.from, eventPoint(event))
      drawing.current = null
      if (rect[2] - rect[0] < 0.005 || rect[3] - rect[1] < 0.005) {
        setDrawn(undefined)
        setNotice('Arrastra desde una esquina hasta la opuesta para delimitar la zona.')
      }
      else setDrawn(rect)
    }}
    onLostPointerCapture={() => { drag.current = null; drawing.current = null }}>
    <canvas ref={canvas} aria-hidden="true" />
    {enabled && controls && createPortal(<>
      <HintButton className="button" aria-pressed={inspecting} disabled={!canChoose}
        hint="Revisa una línea y corrige su transcripción OCR. Pulsa Esc para salir."
        onClick={() => {
          onAdded()
          resetAction()
          setSelection(undefined)
          setSearchOpen(false)
          setInspecting(!inspecting)
        }}>{inspecting ? 'Salir de revisión de línea' : 'Seleccionar línea OCR'}</HintButton>
      {inspecting && inspectedLine && <LineTranscript key={inspectedLine.index} id={documentId}
        result={result} index={inspectedLine.index} corrections={corrections} onCorrect={onCorrect} />}
      {inspecting && !notice && <span className="small scan-feedback" role="status">
        {inspectedLine
          ? <>Línea OCR {inspectedLine.index + 1} · {result.regions[inspectedLine.index].text}
            {layout.lines.some(other => other !== inspectedLine && intersects(other.rect, inspectedLine.rect))
              && ' · El marco se solapa con otra línea.'}</>
          : 'Haz clic en una línea para revisar su texto y su contorno.'}
      </span>}
      <HintButton className="button" aria-pressed={choosingParagraph} disabled={!canChoose}
        hint="Selecciona todo el párrafo detectado por OCR. Arrastra para abarcar varios."
        onClick={() => {
          if (choosingParagraph) { resetAction(); setSelection(undefined); return }
          onAdded()
          resetAction()
          if (safeSelection && actions && !areaRect) chooseParagraph(safeSelection.anchor, safeSelection.focus)
          else { setSelection(undefined); setChoosingParagraph(true) }
        }}>{choosingParagraph ? 'Salir de selección de párrafos' : 'Seleccionar párrafo'}</HintButton>
      <HintButton className="button" aria-expanded={searchOpen} disabled={!canChoose}
        hint="Busca una frase exacta en el texto reconocido de esta página."
        onClick={() => { setSearchOpen(!searchOpen); setSearched('') }}>Buscar texto</HintButton>
      {scan && <HintButton className="button" aria-pressed={marking} disabled={compare || !!editor}
        hint="Delimita el área que quieres editar si el OCR no encuentra bien el texto." onClick={() => {
          if (marking) { resetAction(); setSelection(undefined) }
          else { resetAction(); setSelection(undefined); onAdded(); setMarking(true) }
        }}>{marking ? 'Cancelar marcado' : 'Marcar zona'}</HintButton>}
      {searchOpen && <form className="scan-search" onSubmit={event => { event.preventDefault(); setSearched(query.trim()) }}>
        <input ref={searchInput} aria-label="Frase exacta en esta página" placeholder="Escribe una frase exacta"
          value={query} onChange={event => setQuery(event.target.value)} />
        <button type="submit" className="button" disabled={!query.trim()}>Buscar</button>
      </form>}
      {searchOpen && searched && <div className="scan-matches">
        {matches.length ? matches.map((match, i) => <button key={i} className="button" onClick={() => openMatch(match)}>
          Coincidencia {i + 1} · pág. {page}, línea {Number(match.anchor.line) + 1}, carácter {match.anchor.offset + 1}
        </button>) : <span role="status">Sin coincidencias. Prueba una frase más corta o usa «Marcar zona».</span>}
      </div>}
      {(notice || marking || choosingParagraph || (!editor && actions && areaRect)) && <span className="small scan-feedback" role="status">
        {notice || (marking ? 'Arrastra sobre el texto, revisa el contorno y pulsa «Confirmar zona».'
          : choosingParagraph ? 'Haz clic en un párrafo o arrastra sobre varios. Pulsa Esc para salir.'
            : paragraphCount ? (paragraphCount === 1 ? '1 párrafo seleccionado' : paragraphCount + ' párrafos seleccionados') : 'Zona confirmada')}
      </span>}
    </>, controls)}
    {(actionsVisible || (enabled && !compare && inspectedLine)) && displayRect && <>
      <div ref={highlight} className="scan-target" aria-hidden="true" style={{
        left: displayRect[0] * 100 + '%', top: displayRect[1] * 100 + '%',
        width: (displayRect[2] - displayRect[0]) * 100 + '%', height: (displayRect[3] - displayRect[1]) * 100 + '%',
      }} />
      {!inspecting && (!marking || drawn) && <div className="scan-actions" style={{
        left: Math.min(displayRect[0] * 100, 38) + '%',
        ...(displayRect[3] > 0.67 ? { bottom: (1 - displayRect[1]) * 100 + '%' } : { top: displayRect[3] * 100 + '%' }),
      }} onPointerDown={event => event.stopPropagation()} onClick={event => event.stopPropagation()}>
        {trimmed && <button className="button" disabled={!trimmed.rect} onClick={() => {
          setDrawn(trimmed.rect)
          setNotice('Revisa el nuevo contorno y pulsa «Confirmar zona» o vuelve a dibujarlo.')
        }}>Ajustar a líneas completas</button>}
        {marking && drawn ? <button className="button primary" onClick={() => {
          setAreaRect(drawn)
          if (editor) {
            setEditor({ ...editor, rect: drawn, background: undefined })
            if (ai) { void aiJob.discard(); setDraftPreview(false) }
          }
          setDrawn(undefined); setMarking(false); setActions(true); setNotice('')
        }}>Confirmar zona</button>
        : editor ? controls && createPortal(<form className={'scan-editor' + (aiEditing ? ' ai-proposal' : '')} noValidate onSubmit={event => {
          event.preventDefault()
          if (instruction?.trim()) return
          if (!blockEdit) {
            if (editor.action === 'add') {
              const current = draft ?? newTextPage(result)
              const [x, y] = editor.rect
              onCommit({ ...current, additions: [...current.additions, { id: editor.id, point: [x, y], text: editor.text }] },
                'Añadir párrafo')
              resetAction()
            } else commit(editor.text)
            return
          }
          if (staged && stage.patch && ready) {
            onCommit(staged, editor.action === 'add' ? 'Añadir párrafo' :
              deleting ? 'Borrar párrafo' : 'Reemplazar párrafo', undefined, stage.patch)
            if (ai) void aiJob.discard()
            resetAction()
          } else if (aiEditing && !editor.background) {
            if (aiJob.job?.status === 'completed') {
              setEditor({ ...editor, background: aiJob.job.id })
              setDraftPreview(true)
            } else if (!aiBusy) void aiJob.start(result.layout.id, result.language, editor.rect)
          } else setDraftPreview(true)
        }}>
          <strong>{aiEditing ? aiBusy ? 'IA local · generando propuesta' : ready ? 'Propuesta de IA · lista para aplicar'
            : aiJob.job?.status === 'completed' ? 'IA local · fondo listo para revisar'
              : 'IA local · indica el cambio' : editor.action === 'add' ? 'Añadir texto' : 'Reemplazar texto'}</strong>
          {ai && instruction !== undefined && <p className="small">Describe el cambio y pulsa «Interpretar instrucción», o escribe directamente el literal que debe quedar.</p>}
          {ai && instruction !== undefined && <>
            <label>Instrucción de edición<textarea autoFocus placeholder="Borra el texto seleccionado y escribe en su lugar [texto nuevo]"
              value={instruction} disabled={aiBusy}
              onChange={event => setInstruction(event.target.value)} rows={2} maxLength={4200} /></label>
            <button type="button" className="button" disabled={!instruction.trim() || aiBusy} onClick={applyInstruction}>
              Interpretar instrucción
            </button>
          </>}
          {!deleting && <label>{editor.action === 'add' ? 'Texto nuevo' : 'Texto de reemplazo'}
            <textarea autoFocus={instruction === undefined} rows={2} maxLength={4000} value={editor.text} onChange={event => {
              setEditor({ ...editor, text: event.target.value })
            }} disabled={aiBusy} />
          </label>}
          {ai && !aiBusy && instruction === undefined && <button type="button" className="button"
            onClick={() => setInstruction('')}>Escribir una instrucción</button>}
          {blockEdit && !aiBusy && <AreaAdvanced area={editor} result={result} metrics={stage.previous?.areas[editor.id]}
            method={method ?? draft?.method} editable update={setEditor} setMethod={setMethod}
            redraw={() => { setMarking(true); setNotice('Arrastra sobre la página y confirma la zona de edición.') }} />}
          {(stage.error || aiJob.job?.error || aiJob.error) && <p role="alert" className="small warning">
            {stage.error || aiJob.job?.error || aiJob.error}
            {stage.error ? ' Reintenta la vista o cancela para delimitar otra zona.' :
              aiJob.running ? ' Revisa el estado de la ejecución.' : ' Puedes volver a ejecutar la IA o cancelar la edición.'}
          </p>}
          {stage.error && <button type="button" className="button" onClick={stage.retry}>Reintentar vista</button>}
          {aiJob.error && aiJob.running && <button type="button" className="button" onClick={aiJob.retryStatus}>Revisar estado</button>}
          {aiBusy && <p role="status" className="small">Qwen-Image-Edit 2511 · {aiJob.job?.progress ?? 0} %</p>}
          {aiJob.job?.status === 'completed' && <details>
            <summary>Comparar recortes de fondo</summary>
            <figure><img alt="Zona antes de la IA" src={aiJob.image('before')} /><figcaption>Antes</figcaption></figure>
            <figure><img alt="Fondo propuesto por Qwen" src={aiJob.image('after')} /><figcaption>Fondo de IA</figcaption></figure>
          </details>}
          {staged && !stage.patch && !stage.error && <p role="status" className="small">Componiendo la vista…</p>}
          <AreaStatus metrics={stage.patch?.areas[editor.id]} issues={pendingIssues} />
          {aiEditing && stage.patch?.areas[editor.id] && <p className="small" role="status">
            {stage.patch.areas[editor.id].aiPixels > 0
              ? 'Fondo de IA en la máscara · literal compuesto por Studio.'
              : 'Studio ha recuperado el fondo local. La propuesta IA quedó fuera de tolerancia.'}
          </p>}
          {stage.patch?.losses.map(loss => <p className="small warning" key={loss}>{loss}</p>)}
          <div className="scan-buttons">
            <button type="submit" className="button primary" disabled={!hasLiteral || !!instruction?.trim() || aiBusy || (!!staged && !ready)}>
              {aiEditing && !draftPreview && !editor.background ? aiJob.job?.status === 'completed'
                ? 'Ver resultado en la página' : 'Confirmar y ejecutar IA'
                : blockEdit && !draftPreview ? 'Previsualizar cambio' : 'Aplicar cambio'}
            </button>
            {ai && stage.patch && <button type="button" className="button" aria-pressed={comparing}
              onClick={() => setComparing(!comparing)}>{comparing ? 'Ver después' : 'Ver antes'}</button>}
            <button type="button" className="button" disabled={aiJob.starting} onClick={cancelEdit}>
              {aiBusy ? 'Cancelar IA' : aiJob.job?.status === 'completed' ? 'Descartar propuesta' : 'Cancelar'}</button>
          </div>
        </form>, controls) : <div className="scan-buttons">
          {existing ? <button className="button" onClick={() => {
            setAreaRect(existing.rect); setEditor(existing)
          }}>Ajustar edición</button> : (areaRect || (!ai && selectedFragment)) && <>
            <button className="button" onClick={() => startOperation('', true)}>Borrar</button>
            <button className="button primary" onClick={() => startOperation('')}>Reemplazar</button>
          </>}
        </div>}
        {trimmed?.reason && <div role="status" className="small scan-buttons">{trimmed.reason}</div>}
      </div>}
    </>}
    {enabled && !compare && <textarea ref={input} className="direct-text-input" aria-label="Edición de texto en la página"
      rows={1} spellCheck={false} onKeyDown={keyDown} onFocus={() => {
        setFocused(true)
        if (!safeSelection && lines.length) setSelection(collapsed({ line: lines[0].id, offset: 0 }))
      }} onBlur={() => { setFocused(false); setPendingAddition(undefined) }}
      onCompositionStart={() => { composing.current = true }}
      onCompositionEnd={(event) => {
        composing.current = false
        const value = event.currentTarget.value
        event.currentTarget.value = ''
        if (value) commit(value)
      }}
      onChange={(event) => {
        if (composing.current) return
        const value = event.currentTarget.value
        event.currentTarget.value = ''
        if (value) commit(value, safeSelection, true)
      }}
      onCopy={(event) => copy(event)}
      onCut={(event) => copy(event, true)}
      onPaste={(event) => { event.preventDefault(); commit(event.clipboardData.getData('text/plain')) }} />}
    {((notice && !controls) || overflow) && <span className="direct-text-message" role="status">
      {notice || 'Parte del texto rebasa el espacio de la vista provisional.'}
    </span>}
  </div>
}
