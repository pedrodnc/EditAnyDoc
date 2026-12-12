import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'
declare const process: { env: Record<string, string | undefined> }

const local = {
  host: '127.0.0.1',
  strictPort: true,
  allowedHosts: ['localhost', '127.0.0.1'],
  proxy: { '/api': 'http://127.0.0.1:' + (process.env.LDS_API_PORT || '8000') },
}

export default defineConfig({
  plugins: [react()],
  server: { ...local, port: Number(process.env.LDS_VITE_PORT || 5173) },
  preview: { ...local, port: 4173 },
})
