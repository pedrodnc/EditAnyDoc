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
  blocks: { bbox: Rect; text: string }[]
  images: { bbox: Rect; width: number; height: number }[]
  fonts: { name: string; type: string; encoding: string }[]
}

export const kinds: Record<Kind, string> = {
  native: 'Nativo', scanned: 'Escaneado', mixed: 'Mixto', unknown: 'Sin clasificar',
}

export function endpoint(id: string) {
  return '/api/documents/' + id
}

async function json<T>(url: string, init?: RequestInit): Promise<T> {
  const response = await fetch(url, init)
  if (!response.ok) {
    const body = await response.json().catch(() => null)
    throw new Error(typeof body?.detail === 'string' ? body.detail : 'La operación no se pudo completar.')
  }
  return response.json()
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

export function exportPdf(id: string, annotations: Annotation[], authorized: boolean) {
  return json<{ download: string }>(endpoint(id) + '/exports', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'X-Document-Studio': '1' },
    body: JSON.stringify({ annotations, authorized }),
  })
}
