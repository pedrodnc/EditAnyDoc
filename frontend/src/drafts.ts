import type { Annotation, Block, DocumentInfo, OcrResult, Rect, Typography } from './api'
import type { TextPageDraft } from './directText'

export const initialTypography: Typography = {
  text: '', family: 'sans', size: 12, color: '#182532', line_height: 1.15,
  align: 'left', indent: 0, paragraph_gap: 4, paragraph_break: 'blank_line',
}

export type Operations = {
  annotations: Annotation[]
  blocks: Block[]
  corrections: Record<string, string>
  directText?: Record<number, TextPageDraft>
}

export type Entry = { label: string; operations: Operations; group?: string }
export type Draft = {
  id: string
  name: string
  page: number
  zoom: number
  selection?: Rect
  note: string
  style: Annotation['style']
  typography: Typography
  editing?: number
  editTouched?: boolean
  lastExport?: string
  pending?: Record<number, { selection: Rect; typography: Typography; replaces?: Rect }>
  ocrLanguages?: Record<number, OcrResult['language']>
  directMode?: boolean
  current: Operations
  past: Entry[]
  future: Entry[]
}

export function newDraft(document: DocumentInfo): Draft {
  return {
    id: document.id, name: document.name, page: 1, zoom: 100, note: '', style: 'outline',
    typography: initialTypography, current: { annotations: [], blocks: [], corrections: {} },
    past: [], future: [],
  }
}

const indexKey = 'lds.drafts.v1'
export const activeKey = 'lds.active.v1'

export function listDrafts(): { id: string; name: string }[] {
  return JSON.parse(localStorage.getItem(indexKey) ?? '[]')
}

export function loadDraft(id: string): Draft | null {
  return JSON.parse(localStorage.getItem(indexKey + '.' + id) ?? 'null')
}

export function saveDraft(draft: Draft) {
  localStorage.setItem(indexKey + '.' + draft.id, JSON.stringify(draft))
  const list = listDrafts().filter((item) => item.id !== draft.id)
  localStorage.setItem(indexKey, JSON.stringify([{ id: draft.id, name: draft.name }, ...list]))
  localStorage.setItem(activeKey, draft.id)
}

export function record(draft: Draft, label: string, current: Operations, group?: string): Draft {
  const past = group && !draft.future.length && draft.past.at(-1)?.group === group ? draft.past
    : [...draft.past, { label, operations: draft.current, group }].slice(-30)
  return {
    ...draft, current, past, future: [],
  }
}

export function move(draft: Draft, undo: boolean): Draft {
  const stack = undo ? draft.past : draft.future
  const entry = stack.at(-1)
  if (!entry) return draft
  const snapshot = { label: entry.label, operations: draft.current }
  return {
    ...draft, editing: undefined, selection: undefined, current: entry.operations,
    past: undo ? stack.slice(0, -1) : [...draft.past, snapshot],
    future: undo ? [...draft.future, snapshot] : stack.slice(0, -1),
  }
}
