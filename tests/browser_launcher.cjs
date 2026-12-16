const assert = require('node:assert/strict')
const fs = require('node:fs/promises')
const path = require('node:path')
const { chromium } = require(process.env.LDS_PLAYWRIGHT_MODULE || 'playwright-core')

const origin = process.env.LDS_URL || 'http://127.0.0.1:8000'
const evidence = process.env.LDS_BROWSER_EVIDENCE
const withComfy = process.argv.includes('--comfy')

async function verify() {
  const browser = await chromium.launch({ channel: 'chrome' })
  try {
    console.log('Chrome', browser.version())
    const context = await browser.newContext()
    const external = []
    const errors = []
    await context.route(/^https?:/, async (route) => {
      if (new URL(route.request().url()).origin === origin) await route.continue()
      else { external.push(route.request().url()); await route.abort() }
    })
    const page = await context.newPage()
    page.on('pageerror', (error) => errors.push(error.message))
    await page.goto(origin)
    const assets = ['cmaps', 'standard_fonts', 'wasm', 'iccs']
    for (const kind of assets) {
      const files = await fs.readdir(path.join(__dirname, '../frontend/dist/pdfjs', kind))
      const name = files.find((item) => /\.(bcmap|pfb|ttf|wasm|icc)$/.test(item))
      assert.ok(name, kind)
      const address = '/pdfjs/' + kind + '/' + name
      const result = await page.evaluate(async (url) => {
        const response = await fetch(url)
        return { status: response.status, size: (await response.arrayBuffer()).byteLength }
      }, address)
      assert.equal(result.status, 200, address)
      assert.ok(result.size > 0, address)
    }
    await page.getByRole('button', { name: 'Estudio IA', exact: true }).click()
    const start = page.getByRole('button', { name: 'Iniciar ComfyUI', exact: true })
    await start.waitFor()
    if (withComfy) {
      const pending = page.waitForResponse((response) =>
        response.url().endsWith('/api/runtime/comfyui') && response.request().method() === 'POST',
      { timeout: 200000 })
      await start.click()
      await page.getByRole('button', { name: 'Cancelar arranque', exact: true }).waitFor()
      const response = await pending
      assert.equal(response.status(), 200, await response.text())
      console.log('ComfyUI desde Chrome', await response.json())
      await page.getByRole('status').getByText(/ComfyUI \d/).waitFor()
    }
    if (evidence) await page.screenshot({ path: path.join(evidence, 'produccion-estudio-ia.png') })
    assert.deepEqual(errors, [])
    assert.deepEqual(external, [])
    console.log('CMaps, fuentes, WASM e ICC servidos en loopback sin peticiones externas.')
  } finally { await browser.close() }
}

verify().catch((error) => { console.error(error); process.exitCode = 1 })
