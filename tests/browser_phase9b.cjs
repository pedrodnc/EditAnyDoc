const assert = require('node:assert/strict')
const { execFileSync } = require('node:child_process')
const { createHash } = require('node:crypto')
const fs = require('node:fs/promises')
const path = require('node:path')
const { chromium } = require(process.env.LDS_PLAYWRIGHT_MODULE || 'playwright-core')

const repo = path.resolve(__dirname, '..')
const python = path.join(repo, '.venv', 'Scripts', 'python.exe')
const url = process.env.LDS_URL || 'http://127.0.0.1:5173'
const evidence = process.env.LDS_BROWSER_EVIDENCE
const fixture = execFileSync(python, ['-c', [
  'import sys', 'from tests.fixtures_phase9b import scan_pdf',
  'sys.stdout.buffer.write(scan_pdf())',
].join('; ')], { cwd: repo })
const digest = createHash('sha256').update(fixture).digest('hex')

function visible([x, y], rotation) {
  if (rotation === 90) return [1 - y, x]
  if (rotation === 180) return [1 - x, 1 - y]
  if (rotation === 270) return [y, 1 - x]
  return [x, y]
}

async function verify() {
  const browser = await chromium.launch({ channel: 'chrome' })
  try {
    console.log('Chrome', browser.version())
    const context = await browser.newContext({ baseURL: url, viewport: { width: 1500, height: 1100 },
      permissions: ['clipboard-read', 'clipboard-write'] })
    const page = await context.newPage()
    const errors = []
    const external = []
    page.on('pageerror', (error) => errors.push(error.message))
    await context.route(/^https?:/, async (route) => {
      if (new URL(route.request().url()).origin === url) await route.continue()
      else { external.push(route.request().url()); await route.abort() }
    })
    await page.goto(url)
    const button = (name) => page.getByRole('button', { name, exact: true })
    const paper = page.locator('.paper[data-rendered=true]')
    const ocrResult = (number) => page.waitForResponse((response) =>
      response.url().includes('/pages/' + number + '/ocr?') && response.request().method() === 'POST')
    const file = page.waitForResponse((response) =>
      response.url() === url + '/api/documents' && response.request().method() === 'POST')
    await page.getByLabel('Archivo PDF').setInputFiles({ name: 'Folio ficticio.pdf', mimeType: 'application/pdf', buffer: fixture })
    const record = await (await file).json()
    assert.equal(record.sha256, digest)
    await paper.waitFor()
    await button('Editar en la página').click()
    async function recognize(number) {
      const request = ocrResult(number)
      await button('Reconocer texto').click()
      const response = await request
      assert.equal(response.status(), 200)
      const result = await response.json()
      await page.getByLabel('Edición de texto en la página').waitFor({ state: 'attached' })
      await paper.waitFor()
      return result
    }

    async function point(coords, rotation = 0) {
      const [x, y] = visible(coords, rotation)
      await paper.waitFor()
      const box = await paper.boundingBox()
      return [box.x + box.width * x, box.y + box.height * y]
    }

    function wordPoint(result, caption, word, fraction) {
      const index = result.regions.findIndex((line) => line.text.startsWith(caption))
      assert.ok(index >= 0, 'No se encontró la línea de control ' + caption)
      const line = result.layout.lines[index]
      const [left, top, right, bottom] = line.words[word].rect
      return [left + (right - left) * fraction, (top + bottom) / 2]
    }

    async function clipboard() {
      await page.keyboard.press('Control+c')
      return page.evaluate(() => navigator.clipboard.readText())
    }

    const capture = async (label) => {
      await page.evaluate(() => document.activeElement.blur())
      const png = await paper.screenshot()
      if (evidence) await fs.writeFile(path.join(evidence, label + '.png'), png)
      return png
    }
    async function select(result, caption, first = 1, last = 2) {
      await page.mouse.move(...await point(wordPoint(result, caption, first, 0), result.layout.rotation))
      await page.mouse.down()
      await page.mouse.move(...await point(wordPoint(result, caption, last, 1), result.layout.rotation), { steps: 8 })
      await page.mouse.up()
      assert.equal(await clipboard(), 'tramo central')
    }
    const ready = page.locator('.direct-text-layer[data-patch=true]')
    async function edit(action, index, literal) {
      const response = page.waitForResponse(r => r.url().endsWith('/localized'))
      await action()
      const reply = await response
      assert.equal(reply.status(), 200)
      const data = await reply.json()
      const span = data.rows[index].spans[0]
      console.log(index, span.text, span.style, span.ambiguous, span.overflow)
      assert.equal(span.text, literal)
      assert.ok(!span.overflow)
      await ready.waitFor()
      assert.ok(await button('Exportar copia').isEnabled())
      return { ...span, png: data.png }
    }
    async function pair(label, span, angle) {
      await button('Ver original').click()
      const before = await capture(label + '-before')
      await button('Ver cambios').click()
      const after = await capture(label)
      assert.ok(!before.equals(after))
      const [x,y,r,b] = span.rect
      const [a,c] = visible([x,y],angle)
      const [d,e] = visible([r,b],angle)
      const rect = [Math.min(a,d),Math.min(c,e),Math.max(a,d),Math.max(c,e)]
      const mask = Buffer.from(span.png, 'base64')
      execFileSync(python, ['tests/compare_phase9b.py', JSON.stringify(rect), String(before.length),
        String(after.length), String(angle), String(!span.text)],
        { cwd: repo, input: Buffer.concat([before, after, mask]) })
    }
    for (const number of [1,2,3]) {
      if (number > 1) await button('Página siguiente').click()
      const result = await recognize(number)
      const rotation = result.layout.rotation
      assert.equal(rotation, number === 3 ? 90 : 0)
      assert.ok(result.layout.tables.length)
      if (number === 3) {
        await button('Ampliar zoom').click()
        await page.getByRole('button', { name: /Actual 125%/ }).waitFor()
        await paper.waitFor()
      }
      if (number === 2) {
        const index = result.regions.findIndex(region => region.text.startsWith('Inicio'))
        await page.mouse.click(...await point(wordPoint(result, 'Inicio', 1, 0.2)))
        for (let i = 0; i < 3; i++) await page.keyboard.press('Shift+ArrowRight')
        assert.equal(await clipboard(), 'ram')
        await page.route('**/localized', route => route.fulfill({ status: 503,
          json: { detail: 'OpenCV interrumpido.' } }), { times: 1 })
        await page.keyboard.press('Delete')
        await button('Reintentar vista').waitFor()
        const partial = await edit(() => button('Reintentar vista').click(), index, '')
        await pair('2-partial', partial, 0)
        const edge = page.locator('.local-editor').getByLabel('Borde izquierdo')
        const adjusted = await edit(async () => { await edge.fill('-1'); await edge.press('Enter') }, index, '')
        assert.ok(adjusted.rect[0] < partial.rect[0])
        await button('Descartar edición de esta página').click()
      }
      for (const caption of ['Inicio','Datos']) {
        const index = result.regions.findIndex(region => region.text.startsWith(caption))
        const name = number + '-' + caption
        await select(result, caption)
        const deleted = await edit(() => page.keyboard.press('Delete'), index, '')
        await pair(name + '-delete', deleted, rotation)
        await button('Descartar edición de esta página').click()
        await select(result, caption)
        const replaced = await edit(() => page.keyboard.insertText('zona azul'), index, 'zona azul')
        await pair(name + '-replace', replaced, rotation)
        if (number === 1 && caption === 'Inicio') {
          const inspector = page.locator('.local-editor')
          const sample = result.regions.findIndex(region => region.text.includes('Muestra'))
          const copied = await edit(() => inspector.getByLabel('Copiar estilo de').selectOption(String(sample)), index, 'zona azul')
          assert.equal(copied.style.variant, 1)
          await capture('1-copy')
          const size = inspector.getByLabel('Tamaño')
          const manual = await edit(async () => { await size.fill('16'); await size.press('Enter') }, index, 'zona azul')
          assert.equal(manual.style.size, 16)
          const adjusted = await capture('1-manual')
          await page.reload()
          await paper.waitFor()
          await ready.waitFor()
          assert.ok(await button('Exportar copia').isEnabled())
          if (!await inspector.isVisible()) await button('Editar en la página').click()
          await inspector.waitFor()
          assert.equal(await inspector.getByLabel('Tamaño').inputValue(), '16')
          assert.ok(adjusted.equals(await capture('1-restored')))
        }
        await button('Descartar edición de esta página').click()
      }
    }
    const original = await context.request.get('/api/documents/' + record.id + '/original')
    assert.equal(createHash('sha256').update(await original.body()).digest('hex'), digest)
    assert.deepEqual(external, [])
    assert.deepEqual(errors, [])
    console.log('9B OK')
  } finally {
    await browser.close()
  }
}

verify().catch((error) => { console.error(error); process.exitCode = 1 })

