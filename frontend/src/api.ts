import type { TextPageDraft } from './directText'

export type Kind = 'native' | 'scanned' | 'ocr_layer' | 'mixed' | 'unknown'
export type Rect = [number, number, number, number]
export type Annotation = {
  page: number
  rect: Rect
  style: 'outline' | 'highlight'
  note: string
}

export type DocumentInfo = {
  id: string
  name: string
  size: number
  sha256: string
  pages: number
  kind: Kind
  page_types: Kind[]
  metadata: Record<string, string>
  signature_flags: number
}

export type PageInfo = {
  width: number
  height: number
  rotation: number
  blocks: { bbox: Rect; rect: Rect; text: string; lines: number; contains_hidden: boolean; text_lines: { rect: Rect; text: string; contains_hidden: boolean }[]; typography: { font: string; size: number; color: string }[] }[]
  images: { bbox: Rect; width: number; height: number }[]
  fonts: { name: string; type: string; encoding: string }[]
}

export const kinds: Record<Kind, string> = {
  native: 'Nativo', scanned: 'Escaneado', ocr_layer: 'Escaneado con capa de texto', mixed: 'Mixto', unknown: 'Sin clasificar',
}

export function endpoint(id: string) {
  return '/api/documents/' + id
}

export async function json<T>(url: string, init?: RequestInit): Promise<T> {
  const response = await fetch(url, init)
  await ensureOk(response)
  return response.json()
}

export async function ensureOk(response: Response) {
  if (!response.ok) {
    const body = await response.json().catch(() => null)
    throw new Error(typeof body?.detail === 'string' ? body.detail : 'La operación no se pudo completar.')
  }
}

export function importPdf(file: File) {
  return json<DocumentInfo>('/api/documents', {
    method: 'POST',
    headers: {
      'Content-Type': 'application/pdf',
      'X-Document-Name': encodeURIComponent(file.name),
      'X-Document-Studio': '1',
    },
    body: file,
  })
}

export function getPage(id: string, page: number, signal: AbortSignal) {
  return json<PageInfo>(endpoint(id) + '/pages/' + page, { signal })
}

export type Typography = {
  text: string
  family: string
  bold?: boolean
  italic?: boolean
  paragraph_break?: 'newline' | 'blank_line'
  size: number
  color: string
  line_height: number
  align: 'left' | 'center' | 'right' | 'justify'
  indent: number
  paragraph_gap: number
}

export type FontVariant = 'regular' | 'bold' | 'italic' | 'bold_italic'
export type FontFamily = { id: string; name: string; source: 'pdf' | 'windows'; variants: FontVariant[] }

export type Block = Typography & { page: number; rect: Rect }

export type OcrLayout = {
  version: 1
  id: string
  rotation: 0 | 90 | 180 | 270
  lines: {
    index: number
    rect: Rect
    words: { range: [number, number]; rect: Rect; geometry: 'ocr' | 'estimated' }[]
  }[]
  regions: { rect: Rect; paragraphs: number[][] }[]
  tables: { rect: Rect; rules: Rect[] }[]
  protected: Rect[]
}

export type OcrResult = {
  language: 'es' | 'en'
  page: number
  engine: string
  cached: boolean
  total_ms: number
  blocks?: number[][]
  layout?: OcrLayout
  regions: { differences?: [number, number][]; words?: { text: string; rect: Rect }[]; text: string; confidence: number; rect: Rect; pdf_text: string | null; matches_pdf: boolean | null }[]
}

export function getDocument(id: string) {
  return json<DocumentInfo>(endpoint(id))
}

export function getOcr(id: string, page: number, language: OcrResult['language'], run: boolean, signal: AbortSignal, exportId?: string, image = false) {
  const query = new URLSearchParams({ language })
  if (exportId) query.set('export_id', exportId)
  const path = image ? '/api/artifacts/image/' + id : endpoint(id) + '/pages/' + page
  return json<OcrResult | null>(path + '/ocr?' + query, {
    method: run ? 'POST' : 'GET', signal, headers: { 'X-Document-Studio': '1' },
  })
}

export type CopyOptions = {
  annotations: Annotation[]
  blocks: Block[]
  directText?: Record<number, TextPageDraft>
}

function copyRequest({ directText, ...options }: CopyOptions): RequestInit {
  return {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'X-Document-Studio': '1' },
    body: JSON.stringify({ ...options, direct_text: directText }),
  }
}

export async function workingPreview(id: string, page: number, options: CopyOptions, signal?: AbortSignal) {
  const scope = signal ? '?scope=page' : ''
  const response = await fetch(endpoint(id) + '/pages/' + page + '/working-preview' + scope,
    { ...copyRequest(options), signal })
  await ensureOk(response)
  return response.blob()
}

export function exportPdf(id: string, options: CopyOptions) {
  return json<{ id: string; download: string }>(endpoint(id) + '/exports', copyRequest(options))
}
