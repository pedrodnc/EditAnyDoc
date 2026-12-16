const assert = require('node:assert/strict')
const { createHash } = require('node:crypto')
const { execFileSync } = require('node:child_process')
const fs = require('node:fs/promises')
const path = require('node:path')
const { chromium } = require(process.env.LDS_PLAYWRIGHT_MODULE || 'playwright-core')

const repo = path.resolve(__dirname, '..')
const python = path.join(repo, '.venv', 'Scripts', 'python.exe')
const pdf = execFileSync(python, [
  '-c', "from tests.synthetic import sample_pdf; import sys; sys.stdout.buffer.write(sample_pdf('native', 'scanned'))",
], { cwd: repo, maxBuffer: 8 * 1024 * 1024 })
const png = execFileSync(python, [
  '-c', "from tests.measure_restoration import fixture; import sys; fixture((820,610),23,0,0.1,0)[1].save(sys.stdout.buffer,'PNG')",
], { cwd: repo, maxBuffer: 8 * 1024 * 1024 })
const sha256 = (bytes) => createHash('sha256').update(bytes).digest('hex')
const url = process.env.LDS_URL || 'http://127.0.0.1:5173'
const cpuOnly = process.argv.includes('--cpu-only')

async function verify() {
  const browser = await chromium.launch({ channel: 'chrome' })
  try {
    console.log('Chrome', browser.version())
    const context = await browser.newContext({ viewport: { width: 1440, height: 1000 } })
    const page = await context.newPage()
    page.setDefaultTimeout(20000)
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
      name: 'Atlas ficticio F3.pdf', mimeType: 'application/pdf', buffer: pdf,
    })
    const record = await (await imported).json()
    assert.equal(record.sha256, sha256(pdf))
    await page.getByRole('button', { name: /Página 2 Escaneado/ }).click()
    await page.getByRole('button', { name: 'Restauración visual', exact: true }).click()
    const panel = page.getByRole('region', { name: 'Restauración visual' })
    const engine = panel.getByLabel('Motor de restauración')
    const start = () => panel.getByRole('button', { name: 'Restaurar', exact: true }).click()
    if (!cpuOnly) {
      await engine.selectOption('swinir')
      await start()
      await page.getByRole('progressbar', { name: 'Progreso de restauración' }).waitFor()
      await page.waitForFunction(() => Number(document.querySelector('progress')?.value) >= 15,
        null, { timeout: 90000 })
      await panel.getByRole('button', { name: 'Cancelar restauración' }).click()
      await panel.getByText('Restauración cancelada', { exact: false }).waitFor()
      assert.equal(await panel.getByRole('button', { name: 'Comparar restauración' }).count(), 0)
      console.log('Cancelación SwinIR confirmada')
    }

    await engine.selectOption('opencv')
    await panel.getByLabel('Corregir iluminación').uncheck()
    await panel.getByLabel('Mejorar contraste').uncheck()
    await start()
    const compare = panel.getByRole('button', { name: 'Comparar restauración' })
    await compare.waitFor({ timeout: 175000 })
    await compare.click()
    const dialog = page.getByRole('dialog')
    await dialog.getByText(/El texto detectado por OCR coincide/).waitFor()
    for (const alt of ['Imagen original para comparar', 'Imagen restaurada para comparar']) {
      const image = dialog.getByRole('img', { name: alt })
      await image.scrollIntoViewIfNeeded()
      await page.waitForFunction((label) => {
        const image = document.querySelector('img[alt="' + label + '"]')
        return image?.complete && image.naturalWidth > 0
      }, alt)
    }
    await dialog.getByLabel('Vista de comparación').selectOption('pixels')
    assert.equal(await dialog.locator('.restoration-native-size').count(), 1)
    await dialog.getByLabel('Vista de comparación').selectOption('fit')
    const exportButton = dialog.getByRole('button', { name: 'Exportar PNG derivado' })
    assert.equal(await exportButton.isEnabled(), false)
    await dialog.getByLabel(/He comparado el texto/).check()
    assert.equal(await exportButton.isEnabled(), true)
    const pendingDownload = page.waitForEvent('download')
    await exportButton.click()
    const download = await pendingDownload
    assert.match(download.suggestedFilename(), /^copia-restaurada-\w{8}\.png$/)
    const output = await fs.readFile(await download.path())
    assert.ok(output.includes(Buffer.from(record.sha256)))
    assert.equal(output.subarray(1, 4).toString(), 'PNG')
    assert.equal(sha256(await (await context.request.get(url + '/api/documents/' + record.id + '/original')).body()), record.sha256)
    await dialog.getByRole('button', { name: 'Cerrar' }).click()
    console.log('Página PDF, OCR coincidente, revisión, exportación e integridad comprobados')

    if (!cpuOnly) {
      await panel.getByLabel('Imagen PNG, JPEG, WebP o TIFF').setInputFiles({
        name: 'Atlas JPEG ficticio.png', mimeType: 'image/png', buffer: png,
      })
      await engine.selectOption('swinir')
      await start()
      await page.getByRole('progressbar', { name: 'Progreso de restauración' }).waitFor()
      await panel.getByText('Imagen seleccionada · Restauración completada').waitFor({ timeout: 250000 })
      await compare.click()
      await dialog.getByText(/El OCR detectó diferencias/).waitFor()
      assert.ok(await dialog.locator('.restoration-diffs').count())
      assert.equal(await exportButton.count(), 0)
      if (process.env.LDS_BROWSER_EVIDENCE) {
        await page.screenshot({ path: path.join(process.env.LDS_BROWSER_EVIDENCE, 'restauracion-chrome.png') })
      }
      console.log('Imagen independiente, inferencia SwinIR y bloqueo de exportación por OCR comprobados')
    }
    assert.deepEqual(errors, [])
    assert.deepEqual(external, [])
    console.log('Sin errores de JavaScript ni solicitudes HTTP externas')
  } finally {
    await browser.close()
  }
}

verify().catch((error) => { console.error(error); process.exitCode = 1 })
