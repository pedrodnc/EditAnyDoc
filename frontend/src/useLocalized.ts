import { useEffect, useState } from 'react'
import { endpoint, json } from './api'
import type { Rect } from './api'
import type { Adjustment, TextPageDraft } from './directText'

export type LocalRow = {
  stops: number[]
  spans: {
    key: string; start: number; end: number; rect: Rect; text: string; ambiguous: boolean
    missingFont?: boolean; overflow?: boolean; advances: number[]; style: Required<Omit<Adjustment, 'left' | 'right' | 'sample'>>
  }[]
}
export type DirectReport = {
  route: 'localized' | 'page' | 'text' | 'stencil'
  losses: string[]
  issues: { line?: number; area?: string; kind: 'overflow' | 'font' | 'occupied' }[]
}

export type AreaMetrics = {
  style: { family: string; size: number; color: string; variant: number }
  baseline: number; leading: number; alignment: 'left' | 'center' | 'right' | 'justify'
  aiPixels: number; maskedPixels: number
}
type LocalizedResponse = DirectReport & { png: string; rows: Record<number, LocalRow>; areas: Record<string, AreaMetrics> }
export type Patch = Omit<LocalizedResponse, 'png'> & { image: HTMLImageElement }
export type PreparedPatch = { draft: TextPageDraft; patch: Patch }

export function reviewDirectPage(id: string, page: number, draft: TextPageDraft, signal: AbortSignal) {
  return json<LocalizedResponse>(endpoint(id) + '/pages/' + page + '/localized', {
    method: 'POST', signal,
    headers: { 'X-Document-Studio': '1', 'Content-Type': 'application/json' },
    body: JSON.stringify(draft),
  })
}

export function useLocalized(id: string | undefined, page: number, draft?: TextPageDraft, prepared?: PreparedPatch) {
  const [retry, setRetry] = useState(0)
  const [state, setState] = useState<{ id: string; page: number; draft: TextPageDraft; patch?: Patch; error?: string }>()
  const preparedPatch = prepared?.draft === draft ? prepared?.patch : undefined
  useEffect(() => {
    if (preparedPatch || !id || !draft || (!Object.keys(draft.lines).length && !draft.additions.length && !draft.areas?.length)) return
    const controller = new AbortController()
    const timer = setTimeout(async () => {
      try {
        const { png, ...report } = await reviewDirectPage(id, page, draft, controller.signal)
        const image = new Image()
        image.src = 'data:image/png;base64,' + png
        await image.decode()
        if (!controller.signal.aborted) setState({ id, page, draft, patch: { image, ...report } })
      } catch (error) {
        if (!controller.signal.aborted) setState({ id, page, draft, error: (error as Error).message })
      }
    }, 170)
    return () => { clearTimeout(timer); controller.abort() }
  }, [id, page, draft, preparedPatch, retry])
  const current = state && state.id === id && state.page === page && state.draft.source === draft?.source ? state : undefined
  return {
    patch: preparedPatch ?? (current?.draft === draft ? current?.patch : undefined),
    previous: preparedPatch ?? current?.patch,
    error: !preparedPatch && current?.draft === draft ? current?.error : undefined,
    retry: () => { setState(undefined); setRetry(value => value + 1) },
  }
}
