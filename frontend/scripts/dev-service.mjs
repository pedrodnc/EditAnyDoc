import { createServer } from 'vite'
import './prepare-pdfjs.mjs'

const server = await createServer()
process.stdin.resume()
process.stdin.once('end', async () => {
  await server.close()
  process.exit(0)
})
await server.listen()
