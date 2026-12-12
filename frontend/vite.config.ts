import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

const local = {
  host: '127.0.0.1',
  strictPort: true,
  allowedHosts: ['localhost', '127.0.0.1'],
  proxy: { '/api': 'http://127.0.0.1:8000' },
}

export default defineConfig({
  plugins: [react()],
  server: { ...local, port: 5173 },
  preview: { ...local, port: 4173 },
})
