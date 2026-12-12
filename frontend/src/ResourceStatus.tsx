import { useEffect, useState } from 'react'
import { json } from './api'

type Resources = {
  gpu_owner: string | null
  admission_floor_mib: { comfyui: number; swinir: number }
  gpus: { index: number; total_mib: number | null; used_mib: number | null; free_mib: number | null }[]
  processes: { pid: number; studio_engine: string | null; ram_working_set_mib: number | null; vram_mib: Record<string, number | null> }[]
  compute_inventory_available: boolean
  external_compute_detected: boolean
  ram: { available_mib: number; total_mib: number }
  comfyui_ready: boolean
  restoration: { id: string; available: boolean }[]
  ocr_ready: boolean
}

export function ResourceStatus() {
  const [open, setOpen] = useState(false)
  const [data, setData] = useState<Resources>()

  useEffect(() => {
    const controller = new AbortController()
    async function refresh() {
      try { setData(await json<Resources>('/api/resources', { signal: controller.signal })) }
      catch { if (!controller.signal.aborted) setData(undefined) }
    }
    void refresh()
    const timer = window.setInterval(() => void refresh(), open ? 6000 : 20000)
    return () => { controller.abort(); window.clearInterval(timer) }
  }, [open])

  const free = data?.gpus.length === 1 ? data.gpus[0].free_mib : null
  return <details className="resource-status" onToggle={(event) => setOpen(event.currentTarget.open)}>
    <summary>Servicios IA · {data?.gpu_owner ? 'GPU en uso' : data?.comfyui_ready ? 'ComfyUI listo' : data ? 'Ver estado' : 'Sin lectura'}</summary>
    <div className="resource-details">
      {data ? <>
        <p>OCR {data.ocr_ready ? 'disponible' : 'no disponible'} · ComfyUI {data.comfyui_ready ? 'disponible' : 'no disponible'}</p>
        <p>{data.restoration.map((item) => (item.id === 'swinir' ? 'SwinIR' : 'OpenCV') + (item.available ? ' instalado' : ' no disponible')).join(' · ')}</p>
        {data.gpus.map((gpu) => <p key={gpu.index}>GPU {gpu.index} · {gpu.free_mib ?? '—'} MiB libres · {gpu.used_mib ?? '—'} de {gpu.total_mib ?? '—'} MiB en uso global</p>)}
        {!data.gpus.length && <p>Telemetría global NVIDIA no disponible.</p>}
        {free !== null && free < Math.max(data.admission_floor_mib.comfyui, data.admission_floor_mib.swinir) && <p className="warning">VRAM libre por debajo del umbral de {free < data.admission_floor_mib.swinir ? 'SwinIR y ComfyUI' : 'ComfyUI'}.</p>}
        <p>RAM global disponible · {data.ram.available_mib} de {data.ram.total_mib} MiB</p>
        <p>{data.external_compute_detected ? 'Se detectaron procesos de cómputo ajenos a Studio.' :
          data.compute_inventory_available ? 'Sin procesos externos visibles en el inventario de cómputo.' : 'Inventario de cómputo no disponible.'}</p>
        {!!data.processes.length && <div className="table-scroll"><table>
          <thead><tr><th>PID</th><th>Proceso</th><th>VRAM de cómputo</th><th>RAM residente</th></tr></thead>
          <tbody>{data.processes.map((item) => <tr key={item.pid}><td>{item.pid}</td><td>{item.studio_engine ?? 'Externo'}</td>
            <td>{Object.values(item.vram_mib).map((value) => value === null ? '—' : value + ' MiB').join(' / ') || '—'}</td>
            <td>{item.ram_working_set_mib === null ? '—' : item.ram_working_set_mib + ' MiB'}</td>
          </tr>)}</tbody>
        </table></div>}
        <p className="small muted">El controlador puede omitir el desglose de VRAM por PID.</p>
      </> : <p>Los servicios todavía no han devuelto un estado.</p>}
    </div>
  </details>
}
