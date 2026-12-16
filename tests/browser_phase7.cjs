const assert = require('node:assert/strict')
const { execFileSync } = require('node:child_process')
const fs = require('node:fs/promises')
const path = require('node:path')
const { chromium } = require(process.env.LDS_PLAYWRIGHT_MODULE || 'playwright-core')

const repo = path.resolve(__dirname, '..')
const url = process.env.LDS_URL || 'http://127.0.0.1:5173'
const evidence = process.env.LDS_BROWSER_EVIDENCE
const offline = process.argv.includes('--offline')
const png = execFileSync(path.join(repo, '.venv', 'Scripts', 'python.exe'), [
  '-c', 'from tests.measure_visual import graphic, png; import sys; sys.stdout.buffer.write(png(graphic()))',
], { cwd: repo })

async function verify() {
  const browser = await chromium.launch({ channel: 'chrome' })
  try {
    console.log('Chrome', browser.version())
    const context = await browser.newContext({ baseURL: url, viewport: { width: 1440, height: 1000 } })
    const page = await context.newPage()
    const errors = []
    const external = []
    page.on('pageerror', (error) => errors.push(error.message))
    await context.route(/^https?:/, async (route) => {
      if (new URL(route.request().url()).origin === url) await route.continue()
      else {
        external.push(route.request().url())
        await route.abort()
      }
    })
    await page.goto(url)
    const availability = page.waitForResponse((response) => response.url().endsWith('/api/visual/status'))
    await page.getByRole('button', { name: 'Estudio IA', exact: true }).click()
    const studio = page.getByRole('main', { name: 'Estudio IA' })
    const status = await (await availability).json()
    const model = studio.getByLabel('Modelo')
    const workflow = studio.getByLabel('Workflow')
    const profile = studio.getByLabel('Perfil')
    const edit = studio.getByRole('button', { name: 'Editar imagen', exact: true })
    assert.equal(status.available, !offline)
    await model.selectOption('qwen-edit-2511')
    assert.equal(await workflow.inputValue(), 'edit')
    assert.deepEqual(await workflow.locator('option').allTextContents(), ['Editar imagen'])
    assert.match((await profile.locator('option').allTextContents()).join(' '), /Lightning · 4 pasos/)
    if (offline) {
      await studio.getByText('ComfyUI no disponible', { exact: true }).waitFor()
      assert.equal(await edit.isEnabled(), false)
      await page.getByRole('button', { name: 'Documentos', exact: true }).click()
      assert.equal((await context.request.get('/api/health')).ok(), true)
      assert.deepEqual(errors, [])
      assert.deepEqual(external, [])
      console.log('Inventario y editor disponibles con ComfyUI detenido.')
      return
    }

    await studio.getByLabel('Ancho').selectOption('512')
    await studio.getByLabel('Alto').selectOption('512')
    await studio.getByLabel('Semilla').fill('41027')
    const image = (name) => ({ name, mimeType: 'image/png', buffer: png })
    await studio.getByLabel('Imagen de referencia').setInputFiles(image('original-sintetico.png'))
    await studio.getByRole('img', { name: 'Imagen importada' }).waitFor()
    await studio.getByLabel('Añadir referencia').setInputFiles(image('segunda-referencia.png'))
    await studio.getByRole('img', { name: 'Referencia 2', exact: true }).waitFor()
    await model.selectOption('longcat-edit-turbo')
    assert.equal(await studio.getByLabel('Añadir referencia').count(), 0)
    assert.equal(await studio.getByRole('img', { name: 'Referencia 2', exact: true }).count(), 0)

    const prompt = 'Change only the large turquoise circle to crimson red. ' +
      'Keep the cream background, navy frame and the three small golden squares exactly as they are.'
    await studio.getByLabel('Instrucción').fill(prompt)
    async function run(id, variant) {
      await model.selectOption(id)
      if (variant) await profile.selectOption(variant)
      const request = page.waitForResponse((response) =>
        response.url().endsWith('/api/visual/jobs') && response.request().method() === 'POST')
      await edit.click()
      const response = await request
      assert.equal(response.status(), 202, await response.text())
      const accepted = await response.json()
      assert.equal(accepted.settings.model, id)
      await page.waitForFunction(job => {
        const element = document.querySelector('img[alt="Resultado de Estudio IA"]')
        return element?.src.includes('/' + job + '/result') && element.complete && element.naturalWidth === 512
      }, accepted.id, { timeout: 240000 })
      return accepted.id
    }
    const flux = await run('flux2-klein-4b')
    const qwen = await run('qwen-edit-2511', 'lightning')
    await studio.getByLabel('Comparar con').selectOption(flux)
    await studio.getByRole('img', { name: 'Resultado de comparación' }).waitFor()
    if (evidence) {
      await fs.mkdir(evidence, { recursive: true })
      await studio.evaluate((element) => { element.scrollTop = 0 })
      await page.screenshot({ path: path.join(evidence, 'chrome-modelos.png') })
    }
    const longcat = await run('longcat-edit-turbo')
    await studio.getByLabel('Comparar con').selectOption(qwen)
    await studio.getByRole('img', { name: 'Resultado de comparación' }).waitFor()
    assert.equal((await context.request.get('/api/visual/jobs/' + longcat)).ok(), true)
    await model.selectOption('qwen-edit-2511')
    await profile.selectOption('default')
    await edit.click()
    await studio.getByRole('progressbar', { name: 'Progreso de Estudio IA' }).waitFor()
    await studio.getByText('Procesando', { exact: true }).waitFor()
    await studio.getByRole('button', { name: 'Cancelar trabajo' }).click()
    await studio.getByText(/Cancelado · 512 × 512/).waitFor({ timeout: 60000 })
    const repeated = await run('flux2-klein-4b')
    const job = async (id) => (await context.request.get('/api/visual/jobs/' + id)).json()
    const identical = (await job(repeated)).result_sha256 === (await job(flux)).result_sha256
    console.log('Repetición FLUX con la misma semilla e imagen:', identical ? 'PNG idéntico' : 'PNG distinto')
    assert.deepEqual(errors, [])
    assert.deepEqual(external, [])
    console.log('Selección, perfiles, referencias, comparación, cancelación y recuperación con servicios reales.')
  } finally { await browser.close() }
}

verify().catch((error) => { console.error(error); process.exitCode = 1 })
