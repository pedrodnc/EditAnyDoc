const assert = require('node:assert/strict')
const { createHash } = require('node:crypto')
const { execFileSync } = require('node:child_process')
const path = require('node:path')
const { chromium } = require(process.env.LDS_PLAYWRIGHT_MODULE || 'playwright-core')

const repo = path.resolve(__dirname, '..')
const fixture = execFileSync(path.join(repo, '.venv', 'Scripts', 'python.exe'), [
  '-c', "from tests.synthetic import sample_pdf; import sys; sys.stdout.buffer.write(sample_pdf('native', 'scanned', 'scanned-en'))",
], { cwd: repo, maxBuffer: 8 * 1024 * 1024 })
const digest = createHash('sha256').update(fixture).digest('hex')
const url = 'http://127.0.0.1:5173'

async function verify() {
  const browser = await chromium.launch({ channel: 'chrome' })
  try {
    console.log('Chrome', browser.version())
    const context = await browser.newContext({ viewport: { width: 1440, height: 1000 } })
    const page = await context.newPage()
    page.setDefaultTimeout(15000)
    const external = []
    const errors = []
    page.on('pageerror', (error) => errors.push(error.message))
    await context.route(/^https?:/, async (route) => {
      if (new URL(route.request().url()).origin === url) await route.continue()
      else {
        external.push(route.request().url())
        await route.abort()
      }
    })
    await page.goto(url)
    const imported = page.waitForResponse((response) =>
      response.url() === url + '/api/documents' && response.request().method() === 'POST')
    await page.getByLabel('Archivo PDF').setInputFiles({
      name: 'Atlas ficticio F2.pdf', mimeType: 'application/pdf', buffer: fixture,
    })
    const record = await (await imported).json()
    assert.equal(record.sha256, digest)
    const original = url + '/api/documents/' + record.id + '/original'
    await page.locator('.paper[data-rendered=true]').waitFor()
    await page.getByRole('button', { name: /Página 2 Escaneado/ }).click()
    await page.getByRole('button', { name: 'Reconocer página' }).click()
    await page.getByText('Confianza OCR', { exact: false }).waitFor({ timeout: 85000 })
    assert.ok(await page.locator('.region.ocr').count())
    await page.getByLabel('Transcripción revisada').fill('ATLAS DE LUZ · revisión ficticia')
    await page.getByRole('button', { name: 'Guardar transcripción' }).click()
    await page.reload()
    await page.getByText('En caché', { exact: false }).waitFor()
    assert.equal(await page.getByLabel('Transcripción revisada').inputValue(), 'ATLAS DE LUZ · revisión ficticia')
    await page.locator('.paper[data-rendered=true] .region.ocr').first().waitFor()
    if (process.env.LDS_BROWSER_EVIDENCE) {
      await page.screenshot({ path: path.join(process.env.LDS_BROWSER_EVIDENCE, 'local-document-studio-ocr.png') })
    }
    await page.getByRole('button', { name: /Página 3 Escaneado/ }).click()
    await page.getByLabel('Idioma').selectOption('en')
    await page.getByRole('button', { name: 'Reconocer página' }).click()
    await page.getByText('Confianza OCR', { exact: false }).waitFor({ timeout: 85000 })
    assert.match(await page.getByLabel('Región reconocida').textContent(), /Inventory/i)

    await page.getByRole('button', { name: /Página 1 Nativo/ }).click()
    await page.getByText('Bloques de texto', { exact: false }).click()
    await page.getByRole('button', { name: 'Archivo Boreal - Inventario ficticio' }).click()
    await page.getByLabel(/Esta plantilla es propia/).check()
    await page.getByLabel('Texto del bloque').fill('Catálogo sintético: Águila y cañón')
    await page.getByLabel('Familia').selectOption('serif')
    await page.getByLabel('Tamaño (pt)').fill('96')
    await page.getByRole('button', { name: 'Añadir bloque' }).click()
    await page.getByLabel(/Tengo permiso para modificar y exportar/).check()
    await page.getByRole('button', { name: 'Previsualizar' }).click()
    await page.getByRole('alert').filter({ hasText: 'Desbordamiento' }).waitFor()
    await page.getByRole('button', { name: 'Cerrar' }).click()
    await page.getByRole('button', { name: 'Bloque 1 · pág. 1' }).click()
    await page.getByLabel('Tamaño (pt)').fill('12')
    await page.getByLabel('Alineación').selectOption('center')
    await page.getByRole('button', { name: 'Guardar bloque' }).click()
    await page.getByRole('button', { name: 'Deshacer' }).click()
    await page.getByRole('button', { name: 'Rehacer' }).click()
    await page.reload()
    await page.getByRole('button', { name: 'Bloque 1 · pág. 1' }).click()
    assert.equal(await page.getByLabel('Tamaño (pt)').inputValue(), '12')
    assert.equal(await page.getByLabel('Alineación').inputValue(), 'center')
    await page.locator('.paper[data-rendered=true]').waitFor()
    await page.getByRole('button', { name: 'Seleccionar región' }).click()
    const paper = await page.locator('.paper').boundingBox()
    await page.mouse.move(paper.x + paper.width * 0.1, paper.y + paper.height * 0.43)
    await page.mouse.down()
    await page.mouse.move(paper.x + paper.width * 0.4, paper.y + paper.height * 0.48)
    await page.mouse.up()
    await page.getByLabel('Nota opcional').fill('Revisión de la ficha ficticia')
    await page.getByRole('button', { name: 'Añadir anotación' }).click()
    await page.getByText('Revisión de la ficha ficticia', { exact: true }).waitFor()
    assert.equal(await page.getByRole('button', { name: 'Exportar copia' }).isDisabled(), true)
    await page.getByLabel(/Esta plantilla es propia/).check()
    await page.getByLabel(/Tengo permiso para modificar y exportar/).check()
    await page.getByRole('button', { name: 'Previsualizar' }).click()
    await page.getByText('Copia de trabajo validada').waitFor()
    await page.waitForFunction(() => Array.from(document.querySelectorAll('dialog img'))
      .length === 2 && Array.from(document.querySelectorAll('dialog img'))
      .every((image) => image.complete && image.naturalWidth > 100))
    if (process.env.LDS_BROWSER_EVIDENCE) {
      await page.screenshot({ path: path.join(process.env.LDS_BROWSER_EVIDENCE, 'local-document-studio-comparacion.png') })
    }
    await page.getByRole('button', { name: 'Cerrar' }).click()
    const download = page.waitForEvent('download')
    await page.getByRole('button', { name: 'Exportar copia' }).click()
    const artifact = await download
    assert.match(artifact.suggestedFilename(), /copia-modificada/)
    assert.equal(await artifact.failure(), null)
    await page.getByLabel('Fuente OCR').selectOption('copy')
    await page.getByRole('button', { name: 'Reconocer página' }).click()
    await page.getByText('Confianza OCR', { exact: false }).waitFor({ timeout: 85000 })
    const recognized = page.getByLabel('Región reconocida')
    const options = await recognized.locator('option').allTextContents()
    const editedRegion = options.findIndex((value) => /Catálogo sintético/.test(value))
    assert.ok(editedRegion >= 0, JSON.stringify(options))
    await recognized.selectOption({ index: editedRegion })
    await page.getByText('El OCR coincide con el texto extraíble del PDF.').waitFor()
    const data = await (await context.request.get(original)).body()
    assert.equal(createHash('sha256').update(data).digest('hex'), digest)
    const secondImport = page.waitForResponse((response) =>
      response.url() === url + '/api/documents' && response.request().method() === 'POST')
    await page.getByLabel('Archivo PDF').setInputFiles({
      name: 'Segundo borrador ficticio.pdf', mimeType: 'application/pdf', buffer: fixture,
    })
    await secondImport
    await page.getByLabel('Borradores locales').locator('option', { hasText: 'Segundo borrador ficticio.pdf' }).waitFor({ state: 'attached' })
    await page.getByLabel('Borradores locales').selectOption(record.id)
    await page.getByRole('button', { name: 'Bloque 1 · pág. 1' }).waitFor()
    await page.getByText('Revisión de la ficha ficticia', { exact: true }).waitFor()
    assert.deepEqual(errors, [])
    assert.deepEqual(external, [])
    console.log('OCR ES/EN, revisión persistente, desbordamiento, historial, comparación, descarga y original verificados')
  } finally { await browser.close() }
}

verify().catch((error) => { console.error(error); process.exitCode = 1 })
