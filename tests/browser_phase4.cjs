const assert = require('node:assert/strict')
const { createHash } = require('node:crypto')
const { execFileSync } = require('node:child_process')
const fs = require('node:fs/promises')
const path = require('node:path')
const { chromium } = require(process.env.LDS_PLAYWRIGHT_MODULE || 'playwright-core')

const repo = path.resolve(__dirname, '..')
const python = path.join(repo, '.venv', 'Scripts', 'python.exe')
const fixture = (code) => execFileSync(python, ['-c', code], { cwd: repo, maxBuffer: 8 * 1024 * 1024 })
const pdf = fixture("from tests.synthetic import sample_pdf; import sys; sys.stdout.buffer.write(sample_pdf('native'))")
const png = fixture("from tests.measure_visual import graphic, png; import sys; sys.stdout.buffer.write(png(graphic()))")
const sha = (data) => createHash('sha256').update(data).digest('hex')
const url = 'http://127.0.0.1:5173'
const offline = process.argv.includes('--offline')
const evidence = process.env.LDS_BROWSER_EVIDENCE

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
    const upload = page.waitForResponse((response) =>
      response.url() === url + '/api/documents' && response.request().method() === 'POST')
    await page.getByLabel('Archivo PDF').setInputFiles({ name: 'Atlas ficticio F4.pdf', mimeType: 'application/pdf', buffer: pdf })
    const original = await (await upload).json()
    assert.equal(original.sha256, sha(pdf))
    const available = page.waitForResponse((response) => response.url().endsWith('/api/visual/status'))
    await page.getByRole('button', { name: 'Estudio IA', exact: true }).click()
    const studio = page.getByRole('main', { name: 'Estudio IA' })
    if (offline) {
      const status = await (await available).json()
      assert.equal(status.available, false)
      await studio.getByText('ComfyUI no disponible', { exact: true }).waitFor()
      assert.equal(await studio.getByRole('button', { name: 'Generar imagen', exact: true }).isEnabled(), false)
    } else {
      assert.equal((await (await available).json()).ready, true)
      await studio.getByText(/ComfyUI 0\.48\.0/).waitFor()
      const consent = studio.getByLabel(/Confirmo que el material/)
      const size = async (value) => {
        await studio.getByLabel('Ancho').selectOption(value)
        await studio.getByLabel('Alto').selectOption(value)
      }
      const result = studio.getByRole('img', { name: 'Resultado de Estudio IA' })
      const generate = studio.getByRole('button', { name: 'Generar imagen', exact: true })
      const configure = async (text) => {
        await studio.getByLabel('Instrucción').fill(text)
        await consent.check()
      }
      await size('512')
      await configure('Flat poster with a large white star and the title NEBULA in bold letters.')
      await generate.click()
      await result.waitFor({ timeout: 240000 })
      await studio.getByLabel('Workflow').selectOption('edit')
      const imported = page.waitForResponse((response) => response.url().endsWith('/api/visual/images'))
      await studio.getByLabel('Imagen propia o autorizada').setInputFiles({ name: 'motivo.png', mimeType: 'image/png', buffer: png })
      const source = await (await imported).json()
      assert.equal(source.sha256, sha(png))
      await studio.getByRole('img', { name: 'Imagen importada' }).waitFor()
      const prompt = 'Change the turquoise circle to red; keep the three gold squares and the navy frame.'
      await configure(prompt)
      await studio.getByRole('button', { name: 'Editar imagen', exact: true }).click()
      await studio.getByRole('img', { name: 'Imagen original', exact: true }).waitFor({ timeout: 240000 })
      await result.scrollIntoViewIfNeeded()
      await page.waitForFunction(() => {
        const image = document.querySelector('img[alt="Resultado de Estudio IA"]')
        return image?.complete && image.naturalWidth === 512
      })
      const downloaded = page.waitForEvent('download')
      await studio.getByRole('button', { name: 'Exportar PNG identificado' }).click()
      const file = await downloaded
      assert.match(file.suggestedFilename(), /^estudio-ia-[a-f0-9]+\.png$/)
      const pngBytes = await fs.readFile(await file.path())
      assert.ok(pngBytes.includes(Buffer.from('LocalDocumentStudio.Provenance')))
      assert.ok(pngBytes.includes(Buffer.from(source.sha256)))
      if (evidence) {
        await fs.mkdir(evidence, { recursive: true })
        await page.screenshot({ path: path.join(evidence, 'comparacion-chrome.png') })
        await file.saveAs(path.join(evidence, file.suggestedFilename()))
      }
      await page.reload()
      await page.getByRole('button', { name: 'Estudio IA', exact: true }).click()
      await studio.getByRole('region', { name: 'Historial local' }).getByRole('button', { name: new RegExp(prompt.replace(/[.]/g, '\\.')) }).click()
      await studio.getByRole('img', { name: 'Imagen original', exact: true }).waitFor()
      await size('1536')
      await configure('Cancelación sintética desde Chrome, campo estrellado en tinta dorada.')
      await generate.click()
      await studio.getByRole('progressbar', { name: 'Progreso de Estudio IA' }).waitFor()
      await studio.getByRole('button', { name: 'Cancelar trabajo' }).click()
      await studio.getByText(/Cancelado · 1536 × 1536/).waitFor({ timeout: 45000 })
      assert.equal(await result.count(), 0)
      console.log('Generación, edición, original, historial, comparación, PNG identificado y cancelación comprobados.')
    }
    await page.getByRole('button', { name: 'Documentos', exact: true }).click()
    await page.getByRole('region', { name: 'Visor PDF' }).waitFor()
    const originalAgain = await context.request.get(url + '/api/documents/' + original.id + '/original')
    assert.equal(sha(await originalAgain.body()), sha(pdf))
    assert.deepEqual(external, [])
    assert.deepEqual(errors, [])
    console.log('PDF intacto, sin solicitudes externas de la página ni errores de JavaScript.')
  } finally { await browser.close() }
}

verify().catch((error) => { console.error(error); process.exitCode = 1 })
