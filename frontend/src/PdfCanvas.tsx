import type { PDFDocumentLoadingTask, PDFDocumentProxy, RenderTask } from 'pdfjs-dist'
import workerUrl from 'pdfjs-dist/build/pdf.worker.min.mjs?url'
import { useEffect, useRef, useState } from 'react'
import type { PointerEvent, ReactNode } from 'react'
import type { Annotation, Rect } from './api'

export function usePdf(url: string) {
  const [pdf, setPdf] = useState<PDFDocumentProxy>()
  const [error, setError] = useState('')
  useEffect(() => {
    setPdf(undefined)
    setError('')
    if (!url) return
    let active = true
    let task: PDFDocumentLoadingTask | undefined
    void import('pdfjs-dist').then(({ getDocument, GlobalWorkerOptions }) => {
      if (!active) return
      GlobalWorkerOptions.workerSrc = workerUrl
      task = getDocument({
        url,
        cMapUrl: '/pdfjs/cmaps/',
        cMapPacked: true,
        standardFontDataUrl: '/pdfjs/standard_fonts/',
        wasmUrl: '/pdfjs/wasm/',
        iccUrl: '/pdfjs/iccs/',
      })
      return task.promise
    }).then((value) => {
      if (active && value) setPdf(value)
    }).catch(() => {
      if (active) setError('PDF.js no pudo abrir el documento.')
    })
    return () => {
      active = false
      void task?.destroy().catch(() => undefined)
    }
  }, [url])
  return { pdf, error }
}

type Point = [number, number]

function box(start: Point, end: Point): Rect {
  return [
    Math.min(start[0], end[0]), Math.min(start[1], end[1]),
    Math.max(start[0], end[0]), Math.max(start[1], end[1]),
  ]
}

export function RegionLayer({ annotations, selection, ocr = [], blocks = [] }: { annotations: Annotation[]; selection?: Rect; ocr?: Rect[]; blocks?: Rect[] }) {
  const region = (rect: Rect, style: string, key: number | string): ReactNode => (
    <span key={key} className={'region ' + style} style={{
      left: rect[0] * 100 + '%', top: rect[1] * 100 + '%',
      width: (rect[2] - rect[0]) * 100 + '%', height: (rect[3] - rect[1]) * 100 + '%',
    }} />
  )
  return <div className="region-layer" aria-hidden="true">
    {annotations.map((item, index) => region(item.rect, item.style, index))}
    {ocr.map((rect, index) => region(rect, 'ocr', 'ocr-' + index))}
    {blocks.map((rect, index) => region(rect, 'template', 'block-' + index))}
    {selection && region(selection, 'selection', 'selection')}
  </div>
}

type Props = {
  pdf: PDFDocumentProxy
  page: number
  width: number
  selecting: boolean
  selection?: Rect
  annotations: Annotation[]
  ocr: Rect[]
  blocks: Rect[]
  liveImage?: string
  children?: ReactNode
  onSelect: (rect?: Rect) => void
}

export default function PdfCanvas({ pdf, page, width, selecting, selection, annotations, ocr, blocks, liveImage, children, onSelect }: Props) {
  const canvas = useRef<HTMLCanvasElement>(null)
  const drag = useRef<{ start: Point; pointer: number } | null>(null)
  const [pending, setPending] = useState<Rect>()
  const [error, setError] = useState('')
  const [rendered, setRendered] = useState(false)

  useEffect(() => {
    let active = true
    let render: RenderTask | undefined
    setRendered(false)
    setError('')
    void pdf.getPage(page).then((value) => {
      const element = canvas.current
      if (!element || !active) return
      const natural = value.getViewport({ scale: 1 })
      const viewport = value.getViewport({ scale: Math.min(width / natural.width, 3600 / natural.height) })
      const ratio = Math.min(window.devicePixelRatio || 1, 2)
      element.width = Math.ceil(viewport.width * ratio)
      element.height = Math.ceil(viewport.height * ratio)
      element.style.width = viewport.width + 'px'
      element.style.height = viewport.height + 'px'
      render = value.render({ canvas: element, viewport, transform: [ratio, 0, 0, ratio, 0, 0] })
      return render.promise.then(() => { if (active) setRendered(true) })
    }).catch(() => { if (active) setError('No se pudo dibujar la página.') })
    return () => { active = false; render?.cancel() }
  }, [pdf, page, width])

  function locate(event: PointerEvent<HTMLDivElement>): Point {
    const rect = event.currentTarget.getBoundingClientRect()
    const clamp = (n: number) => Math.min(1, Math.max(0, n))
    return [clamp((event.clientX - rect.left) / rect.width), clamp((event.clientY - rect.top) / rect.height)]
  }

  return <>
    {error && <p className="error" role="alert">{error}</p>}
    <div
      className={'paper ' + (selecting ? 'is-selecting' : '')}
      aria-label={'Página ' + page + ' del PDF'}
      data-rendered={rendered}
      onPointerDown={(event) => {
        if (!selecting || !rendered || event.button !== 0 || !event.isPrimary) return
        event.currentTarget.setPointerCapture(event.pointerId)
        drag.current = { start: locate(event), pointer: event.pointerId }
        onSelect(undefined)
      }}
      onPointerMove={(event) => {
        if (drag.current?.pointer === event.pointerId) setPending(box(drag.current.start, locate(event)))
      }}
      onPointerUp={(event) => {
        if (drag.current?.pointer !== event.pointerId) return
        const rect = box(drag.current.start, locate(event))
        drag.current = null
        setPending(undefined)
        if (rect[2] - rect[0] >= 0.005 && rect[3] - rect[1] >= 0.005) onSelect(rect)
      }}
      onLostPointerCapture={() => { drag.current = null; setPending(undefined) }}
    >
      <canvas ref={canvas} />
      {rendered && liveImage && <img className="live-paper" alt="Previsualización en directo" src={liveImage} />}
      {rendered && <RegionLayer annotations={liveImage ? [] : annotations} selection={pending ?? selection} ocr={ocr} blocks={blocks} />}
      {children}
    </div>
  </>
}
