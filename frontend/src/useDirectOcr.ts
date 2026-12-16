import { useEffect, useRef, useState } from 'react'
import { getOcr } from './api'
import type { OcrResult } from './api'

export function useDirectOcr(id: string | undefined, page: number, language: OcrResult['language'], active: boolean) {
  const key = active && id ? [id, page, language].join(':') : ''
  const controller = useRef<AbortController>(null)
  const [state, setState] = useState<{ key: string; result?: OcrResult | null; error?: string; running?: boolean }>()

  async function fetchOcr(run: boolean) {
    if (!id || !key) return
    controller.current?.abort()
    const request = new AbortController()
    controller.current = request
    setState({ key, running: run })
    try {
      const result = await getOcr(id, page, language, run, request.signal)
      if (!request.signal.aborted) setState({ key, result })
    } catch (error) {
      if (!request.signal.aborted) {
        setState({ key, result: null, error: error instanceof Error ? error.message : 'El OCR no pudo completarse.' })
      }
    }
  }

  useEffect(() => {
    if (key) void fetchOcr(false)
    return () => controller.current?.abort()
  }, [key])

  return { result: state?.key === key ? state.result : undefined,
    running: state?.key === key && state.running,
    error: state?.key === key ? state.error : undefined, run: () => void fetchOcr(true) }
}
