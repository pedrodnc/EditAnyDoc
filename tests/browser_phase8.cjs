const assert = require('node:assert/strict')
const { execFileSync } = require('node:child_process')
const { createHash } = require('node:crypto')
const fs = require('node:fs/promises')
const path = require('node:path')
const { chromium } = require(process.env.LDS_PLAYWRIGHT_MODULE || 'playwright-core')

const repo = path.resolve(__dirname, '..')
const python = path.join(repo, '.venv', 'Scripts', 'python.exe')
const url = process.env.LDS_URL || 'http://127.0.0.1:8000'
const evidence = process.env.LDS_BROWSER_EVIDENCE
const fixture = execFileSync(python, ['-c', [
  'import sys', 'from tests.fixtures_phase8 import evaluation_pdf',
  'sys.stdout.buffer.write(evaluation_pdf())',
].join('; ')], { cwd: repo, maxBuffer: 8 * 1024 * 1024 })
const scan = execFileSync(python, ['-c', [
  'import sys', 'from tests.fixtures_phase8 import scan',
  'sys.stdout.buffer.write(scan(144, english=True))',
].join('; ')], { cwd: repo })
const digest = createHash('sha256').update(fixture).digest('hex')

async function verify() {
  const browser = await chromium.launch({ channel: 'chrome' })
  try {
    console.log('Chrome', browser.version())
    const context = await browser.newContext({ baseURL: url, viewport: { width: 1536, height: 1100 },
      permissions: ['clipboard-read', 'clipboard-write'] })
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
    const pdf = page.waitForResponse((response) =>
      response.url() === url + '/api/documents' && response.request().method() === 'POST')
    await page.getByLabel('Archivo PDF').setInputFiles({
      name: 'Cuaderno ficticio.pdf', mimeType: 'application/pdf', buffer: fixture,
    })
    const record = await (await pdf).json()
    assert.equal(record.sha256, digest)
    assert.deepEqual(record.page_types, ['native', 'scanned', 'ocr_layer', 'mixed', 'scanned'])
    await page.locator('.paper[data-rendered=true]').waitFor()
    await button('Seleccionar región').click()
    const bounds = await page.locator('.paper').boundingBox()
    await page.mouse.move(bounds.x + bounds.width * 0.09, bounds.y + bounds.height * 0.22)
    await page.mouse.down()
    await page.mouse.move(bounds.x + bounds.width * 0.71, bounds.y + bounds.height * 0.51)
    await page.mouse.up()
    const body = 'Águila, pingüino y cañón. «Edición útil», con viñetas • y 24 €. Este párrafo se ajusta ' +
      'dentro de un bloque de texto que conserva el plano, las líneas y las celdas.\nSalto manual.\n\n' +
      'Segundo párrafo: ¿qué cambió? ¡Sólo el texto!'
    const edit = page.getByLabel('Texto del bloque')
    await edit.fill(body)
    await page.getByLabel('Familia').selectOption('win-arial')
    await page.getByLabel('Negrita').check()
    await page.getByLabel('Cursiva').check()
    await page.getByLabel('Alineación').selectOption('justify')
    await page.getByLabel('Sangría (pt)').fill('12')
    await page.getByLabel('Entre párrafos (pt)').fill('9')
    await page.getByLabel('Tamaño (pt)').fill('96')
    await page.getByRole('alert').filter({ hasText: 'Desbordamiento' }).waitFor()
    assert.equal(await button('Exportar copia').isDisabled(), true)
    await page.getByLabel('Tamaño (pt)').fill('12')
    const liveImage = page.getByRole('img', { name: 'Previsualización en directo' })
    await liveImage.waitFor()
    await page.waitForFunction(() => document.querySelector('.live-paper')?.naturalWidth > 100)
    if (evidence) {
      await fs.mkdir(evidence, { recursive: true })
      await page.screenshot({ path: path.join(evidence, 'editor-directo.png') })
    }
    await edit.press('Control+Enter')
    const block = button('Bloque 1 · pág. 1')
    await block.waitFor()
    await page.getByRole('region', { name: 'Visor PDF' }).focus()
    await page.keyboard.press('Control+z')
    await block.waitFor({ state: 'hidden' })
    await page.keyboard.press('Control+y')
    await block.waitFor()
    await block.click()
    const retained = body + '\nTercera línea con tildes.'
    await edit.fill(retained)
    const scanned = page.getByRole('button', { name: /Página 2 Escaneado/ })
    await scanned.click()
    await page.getByText('Texto pendiente', { exact: true }).waitFor()
    await page.reload()
    await page.getByRole('button', { name: /Página 1 Nativo/ }).click()
    assert.equal(await edit.inputValue(), retained)
    await edit.press('Control+Enter')
    await liveImage.waitFor()
    await page.waitForFunction(() => document.querySelector('.live-paper')?.naturalWidth > 100)
    const snapshot = await liveImage.evaluate(async (element) =>
      Array.from(new Uint8Array(await (await fetch(element.src)).arrayBuffer())))
    const download = page.waitForEvent('download')
    await button('Exportar copia').click()
    const copy = await download
    const copyBytes = await fs.readFile(await copy.path())
    if (evidence) await copy.saveAs(path.join(evidence, 'cuaderno-ficticio-exportado.pdf'))
    const exportedImage = execFileSync(python, ['-c', [
      'import sys,pymupdf', 'doc=pymupdf.open(stream=sys.stdin.buffer.read())', 'p=doc[0]',
      'assert "Tercera línea con tildes." in p.get_text()',
      'assert "Sector ficticio" in p.get_text()', 's=min(1200/p.rect.width,1600/p.rect.height)',
      'sys.stdout.buffer.write(p.get_pixmap(matrix=pymupdf.Matrix(s,s)).tobytes("png"))',
    ].join('; ')], { cwd: repo, input: copyBytes })
    assert.deepEqual(exportedImage, Buffer.from(snapshot))
    assert.equal(createHash('sha256').update(await (await context.request.get('/api/documents/' +
      record.id + '/original')).body()).digest('hex'), digest)

    await scanned.click()
    await page.getByText('OCR de varias páginas', { exact: true }).click()
    await page.getByLabel('Hasta la página').fill('3')
    await button('Reconocer intervalo').click()
    await page.getByText('Confianza OCR', { exact: false }).waitFor({ timeout: 85000 })
    await button('Línea siguiente').click()
    await page.getByText('Palabras detectadas', { exact: true }).click()
    await button('sintética:').click()
    await page.locator('.paper .region.ocr').waitFor()
    await page.getByLabel('Transcripción revisada').fill('Ficha sintética: revisión contrastada.')
    await button('Guardar transcripción').click()
    await button('Copiar texto').click()
    await page.getByText('Transcripción copiada.').waitFor()
    assert.match(await page.evaluate(() => navigator.clipboard.readText()), /revisión contrastada/)
    const batch = button('Descargar lote TXT (2)')
    await batch.waitFor({ timeout: 85000 })
    const output = page.waitForEvent('download')
    await batch.click()
    const transcript = await fs.readFile(await (await output).path(), 'utf8')
    assert.match(transcript, /Página 2[\s\S]+revisión contrastada[\s\S]+Página 3[\s\S]+ÁGUILA y cañón/)
    if (evidence) await fs.writeFile(path.join(evidence, 'cuaderno-ficticio-ocr.txt'), transcript, 'utf8')
    await page.getByRole('button', { name: /Página 3 Escaneado con capa de texto/ }).click()
    await page.getByText('En caché', { exact: false }).waitFor()
    await page.getByText('La capa de texto es invisible.', { exact: false }).waitFor()
    if (evidence) await page.screenshot({ path: path.join(evidence, 'ocr-capa-invisible.png') })
    await button('Restauración visual').click()
    await page.getByRole('region', { name: 'Restauración visual' }).waitFor()
    await button('Archivos').click()
    await button('Imágenes').click()
    await page.getByLabel('Importar imagen').setInputFiles({
      name: 'Lámina ficticia.png', mimeType: 'image/png', buffer: scan,
    })
    await page.getByRole('main').getByLabel('Idioma').selectOption('en')
    await button('Reconocer imagen').click()
    await page.getByLabel('Región reconocida').getByText(/Synthetic Inventory Sheet/).waitFor({
      state: 'attached', timeout: 85000,
    })
    const imageText = page.waitForEvent('download')
    await button('Descargar TXT').click()
    assert.match(await fs.readFile(await (await imageText).path(), 'utf8'), /Synthetic Inventory Sheet/)
    const imageReview = page.getByRole('main').getByLabel('Transcripción revisada')
    await imageReview.fill('Revisión de imagen recuperable')
    await button('Guardar transcripción').click()
    await page.reload()
    await button('Archivos').click()
    await button('Imágenes').click()
    await page.getByRole('main').getByText('En caché', { exact: false }).waitFor()
    assert.equal(await imageReview.inputValue(), 'Revisión de imagen recuperable')
    await button('Documentos').click()
    const updatedPdf = page.waitForResponse((response) =>
      response.url() === url + '/api/documents' && response.request().method() === 'POST')
    await page.getByLabel('Archivo PDF').setInputFiles({
      name: 'Cuaderno ficticio revisado.pdf', mimeType: 'application/pdf', buffer: copyBytes,
    })
    await updatedPdf
    await page.getByText('Bloques de texto', { exact: false }).click()
    const lines = page.getByText('Seleccionar línea', { exact: true }).first()
    await lines.click()
    const line = page.locator('details[open] > .block-detected').first()
    await line.click()
    assert.equal(await edit.inputValue(), (await line.textContent()).trimEnd())
    assert.deepEqual(errors, [])
    assert.deepEqual(external, [])
    console.log('Edición en directo, desbordamiento, atajos, persistencia, exportación exacta y OCR de PDF e imagen.')
  } finally { await browser.close() }
}

verify().catch((error) => { console.error(error); process.exitCode = 1 })
