export type Kind = 'native' | 'scanned' | 'mixed' | 'unknown'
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
  blocks: { bbox: Rect; rect: Rect; text: string; lines: number; typography: { font: string; size: number; color: string }[] }[]
  images: { bbox: Rect; width: number; height: number }[]
  fonts: { name: string; type: string; encoding: string }[]
}

export const kinds: Record<Kind, string> = {
  native: 'Nativo', scanned: 'Escaneado', mixed: 'Mixto', unknown: 'Sin clasificar',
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
  family: 'sans' | 'serif' | 'mono'
  size: number
  color: string
  line_height: number
  align: 'left' | 'center' | 'right'
  indent: number
  paragraph_gap: number
}

export type Block = Typography & { page: number; rect: Rect }

export type OcrResult = {
  language: 'es' | 'en'
  page: number
  engine: string
  cached: boolean
  total_ms: number
  regions: { text: string; confidence: number; rect: Rect; pdf_text: string | null; matches_pdf: boolean | null }[]
}

export function getDocument(id: string) {
  return json<DocumentInfo>(endpoint(id))
}

export function getOcr(id: string, page: number, language: OcrResult['language'], run: boolean, signal: AbortSignal, exportId?: string) {
  const query = new URLSearchParams({ language })
  if (exportId) query.set('export_id', exportId)
  return json<OcrResult | null>(endpoint(id) + '/pages/' + page + '/ocr?' + query, {
    method: run ? 'POST' : 'GET', signal, headers: { 'X-Document-Studio': '1' },
  })
}

export type CopyOptions = {
  annotations: Annotation[]
  blocks: Block[]
  authorized: boolean
  template_authorized: boolean
}

function copyRequest(options: CopyOptions): RequestInit {
  return {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'X-Document-Studio': '1' },
    body: JSON.stringify(options),
  }
}

export async function workingPreview(id: string, page: number, options: CopyOptions) {
  const response = await fetch(endpoint(id) + '/pages/' + page + '/working-preview', copyRequest(options))
  await ensureOk(response)
  return response.blob()
}

export function exportPdf(id: string, options: CopyOptions) {
  return json<{ id: string; download: string }>(endpoint(id) + '/exports', copyRequest(options))
}
