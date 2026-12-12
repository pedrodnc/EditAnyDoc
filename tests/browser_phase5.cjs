const assert = require('node:assert/strict')
const { createHash } = require('node:crypto')
const { execFileSync } = require('node:child_process')
const fs = require('node:fs/promises')
const path = require('node:path')
const { chromium } = require(process.env.LDS_PLAYWRIGHT_MODULE || 'playwright-core')

const repo = path.resolve(__dirname, '..')
const python = path.join(repo, '.venv', 'Scripts', 'python.exe')
const fixture = (code) => execFileSync(python, ['-c', code], { cwd: repo, maxBuffer: 8 * 1024 * 1024 })
const url = process.env.LDS_URL || 'http://127.0.0.1:5173'
const docxMime = 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'
const docx = fixture('from tests.test_phase5 import sample_docx; import sys; sys.stdout.buffer.write(sample_docx())')
const pdf = fixture("from tests.synthetic import sample_pdf; import sys; sys.stdout.buffer.write(sample_pdf('native','scanned','rotated'))")
const webp = fixture("from tests.test_phase5 import image_bytes; import sys; sys.stdout.buffer.write(image_bytes('WEBP'))")
const sha = (data) => createHash('sha256').update(data).digest('hex')

async function verify() {
  const browser = await chromium.launch({ channel: 'chrome' })
  try {
    console.log('Chrome', browser.version())
    const context = await browser.newContext({ viewport: { width: 1440, height: 1000 } })
    const page = await context.newPage()
    const external = []
    const errors = []
    page.on('pageerror', (error) => errors.push(error.message))
    await context.route(/^https?:/, async (route) => {
      if (new URL(route.request().url()).origin === url) await route.continue()
      else { external.push(route.request().url()); await route.abort() }
    })
    await page.goto(url)
    const button = (name) => page.getByRole('button', { name, exact: true })
    const upload = async (label, file, route, expected) => {
      const queued = page.waitForResponse((response) =>
        response.url().endsWith(route) && response.request().method() === 'POST')
      await page.getByLabel(label, { exact: true }).setInputFiles(file)
      const reply = await queued
      assert.equal(reply.status(), expected, await reply.text())
      return reply.json()
    }
    const saveCopy = async (title, extension) => {
      const link = page.getByRole('link', { name: new RegExp('^Descargar .*\\.' + extension + '$') })
      await button(title).click()
      await link.waitFor()
      const pending = page.waitForEvent('download')
      await link.click()
      const download = await pending
      assert.equal(await download.failure(), null)
      const bytes = await fs.readFile(await download.path())
      if (process.env.LDS_BROWSER_EVIDENCE) {
        await download.saveAs(path.join(process.env.LDS_BROWSER_EVIDENCE, download.suggestedFilename()))
      }
      return bytes
    }

    const record = await upload('Archivo PDF', { name: 'Atlas PDF.pdf', mimeType: 'application/pdf', buffer: pdf },
      '/api/documents', 201)
    await page.getByRole('region', { name: 'Visor PDF' }).waitFor()
    await page.getByRole('button', { name: /Página 2 Escaneado/ }).click()
    await page.locator('.paper[data-rendered=true]').waitFor()
    const pendingCleanPdf = page.waitForEvent('download')
    await button('Exportar copia').click()
    const cleanPdf = await pendingCleanPdf
    const savedPdf = await fs.readFile(await cleanPdf.path())
    execFileSync(python, ['-c', [
      'import sys,pymupdf; from tests.synthetic import sample_pdf',
      'before=pymupdf.open(stream=sample_pdf("native","scanned","rotated"))',
      'after=pymupdf.open(stream=sys.stdin.buffer.read())',
      'assert all(a.get_pixmap().samples == b.get_pixmap().samples for a,b in zip(before,after,strict=True))',
    ].join('; ')], { cwd: repo, input: savedPdf })
    const reopened = await upload('Archivo PDF', {
      name: 'Atlas PDF exportado.pdf', mimeType: 'application/pdf', buffer: savedPdf,
    }, '/api/documents', 201)
    assert.equal(reopened.sha256, sha(savedPdf))
    await page.getByRole('button', { name: /Página 2 Escaneado/ }).click()
    await page.locator('.paper[data-rendered=true]').waitFor()
    if (process.env.LDS_BROWSER_EVIDENCE) {
      await page.screenshot({ path: path.join(process.env.LDS_BROWSER_EVIDENCE, 'escaneo-exportado-chrome.png') })
    }
    await button('Archivos').click()
    await upload('Importar archivo DOCX', { name: 'Atlas falso.docx', mimeType: docxMime, buffer: Buffer.from('Texto') },
      '/api/artifacts/docx', 422)
    await page.getByRole('alert').getByText(/DOCX válido/).waitFor()
    const original = await upload('Importar archivo DOCX', { name: 'Atlas sintético.docx', mimeType: docxMime, buffer: docx },
      '/api/artifacts/docx', 201)
    assert.equal(original.sha256, sha(docx))
    await page.getByText('Celda sintética', { exact: true }).waitFor()
    await page.getByText('Inspector de estilos y tipografía').click()
    await page.getByText('Arial · 19 pt · negrita').waitFor()
    assert.equal(await button('Exportar copia DOCX').isEnabled(), false)
    await page.getByLabel('Fragmento editable').selectOption('0-0')
    await page.getByLabel('Texto del fragmento').fill('Revisión del atlas')
    const word = await saveCopy('Exportar copia DOCX', 'docx')
    assert.equal(word.subarray(0, 2).toString(), 'PK')
    const readWord = execFileSync(python, ['-c', [
      'import sys,io; from docx import Document',
      'd=Document(io.BytesIO(sys.stdin.buffer.read()))',
      'assert d.paragraphs[0].runs[0].text == "Revisión del atlas"',
      'assert d.paragraphs[0].runs[0].bold',
      'assert "Cabecera" in d.sections[0].header.paragraphs[0].text',
    ].join('; ')], { cwd: repo, input: word })
    assert.equal(readWord.length, 0)
    if (process.env.LDS_BROWSER_EVIDENCE) {
      await page.screenshot({ path: path.join(process.env.LDS_BROWSER_EVIDENCE, 'docx-chrome.png') })
    }

    await button('Imágenes').click()
    const image = await upload('Importar imagen', { name: 'Atlas.webp', mimeType: 'image/webp', buffer: webp },
      '/api/artifacts/image', 201)
    assert.equal(image.sha256, sha(webp))
    await page.getByRole('img', { name: 'Vista previa de la imagen' }).waitFor()
    await page.getByLabel('Recorte', { exact: true }).fill('10, 10, 90, 90')
    await page.getByLabel(/Redacción opaca/).fill('20, 20, 60, 60')
    await page.getByLabel('Rotación en sentido horario').selectOption('90')
    await button('Actualizar vista de imagen').click()
    await page.getByLabel('Formato de exportación').selectOption('TIFF')
    const pixels = await saveCopy('Exportar copia de imagen', 'tiff')
    assert.equal(pixels.subarray(0, 2).toString(), 'II')
    await button('Usar imagen original en Estudio IA').click()
    await page.getByRole('img', { name: 'Imagen importada' }).waitFor()
    await button('Archivos').click()
    await button('Añadir copia editada a la composición').click()
    await button('Añadir PDF abierto').click()
    await page.getByRole('button', { name: 'Subir elemento 4' }).click()
    await page.getByRole('button', { name: 'Quitar elemento 4' }).click()
    const combined = await saveCopy('Exportar PDF con 3 páginas', 'pdf')
    execFileSync(python, ['-c',
      'import sys,pymupdf; d=pymupdf.open(stream=sys.stdin.buffer.read()); assert d.page_count==3; assert d[0].get_images(); assert d[2].rotation==90; assert all("COPIA MODIFICADA" not in p.get_text() for p in d)'],
      { cwd: repo, input: combined })
    await button('Exportaciones').click()
    await page.getByRole('link', { name: /^exportacion-.*\.docx$/ }).waitFor()
    await page.getByRole('link', { name: /^exportacion-.*\.tiff$/ }).waitFor()
    assert.equal(sha(await (await context.request.get(url + '/api/documents/' + record.id + '/original')).body()), record.sha256)
    await page.getByText(/^Servicios IA ·/).click()
    await page.getByText(/RAM global disponible/).waitFor()
    if (process.env.LDS_BROWSER_EVIDENCE) {
      await page.screenshot({ path: path.join(process.env.LDS_BROWSER_EVIDENCE, 'recursos-chrome.png') })
    }
    assert.deepEqual(external, [])
    assert.deepEqual(errors, [])
    console.log('DOCX inválido y válido, estilos, edición, originales, WebP/TIFF, orden y extracción PDF, exportaciones y recursos verificados.')
  } finally { await browser.close() }
}

verify().catch((error) => { console.error(error); process.exitCode = 1 })
