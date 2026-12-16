import { useEffect, useState } from 'react'
import { endpoint, json } from './api'
import type { OcrResult, Rect } from './api'

type Job = {
  id: string; status: 'queued' | 'running' | 'completed' | 'failed' | 'cancelling' | 'cancelled'
  progress: number; execution_ms?: number; error?: string
}
const active = (job?: Job) => job && ['queued', 'running', 'cancelling'].includes(job.status)
const headers = { 'X-Document-Studio': '1', 'Content-Type': 'application/json' }

export function useAreaAi(documentId: string, page: number) {
  const path = endpoint(documentId) + '/pages/' + page + '/area-ai'
  const [job, setJob] = useState<Job>()
  const [starting, setStarting] = useState(false)
  const [error, setError] = useState('')
  const jobId = job?.id
  const running = !!active(job)
  useEffect(() => {
    if (!jobId || !running || error) return
    const request = new AbortController()
    let timer: ReturnType<typeof setTimeout>
    async function poll() {
      try {
        const result = await json<Job>(path + '/' + jobId, { signal: request.signal })
        if (request.signal.aborted) return
        setJob(result)
        if (active(result)) timer = setTimeout(poll, 1200)
      } catch (failure) {
        if (!request.signal.aborted) setError((failure as Error).message)
      }
    }
    timer = setTimeout(poll, 600)
    return () => { clearTimeout(timer); request.abort() }
  }, [jobId, path, running, error])

  async function start(source: string, language: OcrResult['language'], rect: Rect) {
    setStarting(true)
    setJob(undefined)
    setError('')
    try {
      setJob(await json<Job>(path, { method: 'POST', headers, body: JSON.stringify({ source, language, rect }) }))
    } catch (failure) {
      setError((failure as Error).message)
    } finally { setStarting(false) }
  }

  async function discard() {
    if (job?.id && active(job)) {
      try { await json<Job>(path + '/' + job.id, { method: 'DELETE', headers }) }
      catch (failure) { setError((failure as Error).message); return false }
    }
    setJob(undefined)
    setError('')
    return true
  }

  return {
    job, running, starting, error, start, discard,
    image: (version: 'before' | 'after') => path + '/' + job?.id + '/' + version,
    retryStatus: () => setError(''),
  }
}
