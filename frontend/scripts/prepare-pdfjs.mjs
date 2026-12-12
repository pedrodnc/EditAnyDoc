import { cpSync, existsSync, mkdirSync } from 'node:fs'

const output = new URL('../public/pdfjs/', import.meta.url)
mkdirSync(output, { recursive: true })
for (const name of ['cmaps', 'standard_fonts', 'wasm', 'iccs']) {
  const source = new URL('../node_modules/pdfjs-dist/' + name + '/', import.meta.url)
  if (existsSync(source)) {
    cpSync(source, new URL(name + '/', output), { recursive: true })
  }
}
