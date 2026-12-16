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
  'import sys', 'from tests.fixtures_phase9a import interaction_pdf',
  'sys.stdout.buffer.write(interaction_pdf())',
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
    assert.deepEqual(record.page_types, ['scanned', 'scanned', 'mixed'])
    await paper.waitFor()
    await button('Editar en la página').click()
    await button('Reconocer texto').waitFor()
    await page.route(/\/pages\/1\/ocr\?/, async (route) => {
      if (route.request().method() === 'POST') {
        await route.fulfill({ status: 503, json: { detail: 'Motor de prueba interrumpido.' } })
      } else await route.fallback()
    }, { times: 1 })
    await button('Reconocer texto').click()
    await page.getByRole('alert').filter({ hasText: 'Motor de prueba interrumpido.' }).waitFor()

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

    const currentDraft = () => page.evaluate((id) =>
      JSON.parse(localStorage.getItem('lds.drafts.v1.' + id)), record.id)
    const result = await recognize(1)
    assert.equal(result.layout.rotation, 0)
    assert.ok(result.layout.tables.some((table) => table.rules.length >= 5))
    const tableOrder = result.layout.regions.find((region) => region.paragraphs.length === 4)
    assert.deepEqual(tableOrder?.paragraphs.map(([index]) => result.regions[index].text),
      ['Unidades 41', 'Sector norte', 'Unidades 32', 'Sector sur'])
    assert.ok(result.layout.regions.filter((region) =>
      region.paragraphs.some((paragraph) => paragraph.length === 3)).length >= 2)

    const zoomLabel = /Restablecer zoom/
    await button('Reducir zoom').click()
    await page.getByRole('button', { name: /Actual 75%/ }).waitFor()
    const midWord = wordPoint(result, 'Primer texto', 1, 0.45)
    await page.mouse.dblclick(...await point(midWord))
    assert.equal(await clipboard(), 'texto')
    await page.mouse.click(...await point(midWord), { clickCount: 3 })
    assert.equal(await clipboard(), 'Primer texto de prueba\nSegunda línea de prueba\nTercera línea de prueba')

    await button('Ampliar zoom').click()
    await button('Ampliar zoom').click()
    await page.getByRole('button', { name: /Actual 125%/ }).waitFor()
    const start = wordPoint(result, 'Primer texto', 0, 0.6)
    const end = wordPoint(result, 'Segunda', 0, 0.45)
    await page.mouse.move(...await point(start))
    await page.mouse.down()
    await page.mouse.move(...await point(end), { steps: 10 })
    await page.mouse.up()
    const multiline = await clipboard()
    assert.match(multiline, /^\w{1,4} texto de prueba\nSegu?$/)
    if (evidence) {
      await fs.mkdir(evidence, { recursive: true })
      await page.screenshot({ path: path.join(evidence, '9a-seleccion-multilinea.png') })
    }
    await page.keyboard.insertText('CAMBIO ')
    let draft = await currentDraft()
    const first = result.regions.findIndex((line) => line.text.startsWith('Primer'))
    const second = result.regions.findIndex((line) => line.text.startsWith('Segunda'))
    assert.ok(draft.current.directText[1].lines[first].pieces.some((piece) => piece.text === 'CAMBIO '))
    assert.equal(draft.current.directText[1].lines[first].joinNext, true)
    assert.ok(draft.current.directText[1].lines[second].pieces[0].start > 0)
    await page.keyboard.press('Control+z')
    assert.equal((await currentDraft()).current.directText, undefined)
    await page.keyboard.press('Control+y')
    assert.ok((await currentDraft()).current.directText[1].lines[second])
    await page.keyboard.press('Shift+ArrowLeft')
    await page.keyboard.press('Backspace')
    draft = await currentDraft()
    assert.ok(draft.current.directText[1].lines[first].pieces.some((piece) => piece.text === 'CAMBIO'))

    await page.getByRole('button', { name: zoomLabel }).click()
    for (let index = 0; index < 4; index++) await button('Ampliar zoom').click()
    await page.getByRole('button', { name: /Actual 200%/ }).waitFor()
    await paper.waitFor()
    assert.ok(await page.locator('.surface').evaluate((element) => {
      element.scrollTo(45, 70)
      return element.scrollTop > 0 && element.scrollLeft > 0
    }))
    const third = wordPoint(result, 'Tercera', 0, 0.45)
    await page.mouse.dblclick(...await point(third))
    assert.equal(await clipboard(), 'Tercera')
    await page.keyboard.press('Delete')
    assert.equal((await currentDraft()).current.directText[1].lines[
      result.regions.findIndex((line) => line.text.startsWith('Tercera'))].pieces[0].start, 7)
    await page.getByRole('button', { name: zoomLabel }).click()
    await page.locator('.scan-tools').getByText('Avanzado', { exact: true }).click()
    await button('Añadir en el cursor').click()
    await page.mouse.click(...await point([0.16, 0.37]))
    await page.keyboard.insertText('Nota creada en el visor')
    assert.equal((await currentDraft()).current.directText[1].additions[0].text, 'Nota creada en el visor')
    await page.keyboard.press('Shift+Home')
    await page.keyboard.press('Control+x')
    assert.equal(await page.evaluate(() => navigator.clipboard.readText()), 'Nota creada en el visor')
    assert.equal((await currentDraft()).current.directText[1].additions[0].text, '')
    await page.keyboard.press('Control+v')
    assert.equal((await currentDraft()).current.directText[1].additions[0].text, 'Nota creada en el visor')
    assert.equal(await button('Exportar copia').isDisabled(), false)
    await page.reload()
    await paper.waitFor()
    await page.getByText('Selecciona el texto que quieras editar', { exact: true }).waitFor()
    assert.equal((await currentDraft()).current.directText[1].additions[0].text, 'Nota creada en el visor')
    if (evidence) await page.screenshot({ path: path.join(evidence, '9a-borrador-recuperado.png') })

    await button('Página siguiente').click()
    const rotated = await recognize(2)
    assert.equal(rotated.layout.rotation, 90)
    await page.mouse.dblclick(...await point(wordPoint(rotated, 'Primer texto', 1, 0.45), 90))
    assert.equal(await clipboard(), 'texto')
    if (evidence) await page.screenshot({ path: path.join(evidence, '9a-rotacion-y-recorte.png') })
    await page.keyboard.insertText('renglón')
    const rotatedDraft = (await currentDraft()).current.directText
    assert.ok(rotatedDraft[1] && rotatedDraft[2])
    await button('Página siguiente').click()
    const mixed = await recognize(3)
    assert.ok(mixed.regions.some((line) => line.text.includes('Texto vectorial visible')))
    assert.ok(mixed.regions.some((line) => line.text.startsWith('Primer texto')))
    assert.ok(mixed.regions.every((line) => !line.text.includes('Capa OCR interferente')))
    const original = await context.request.get('/api/documents/' + record.id + '/original')
    assert.equal(createHash('sha256').update(await original.body()).digest('hex'), digest)
    assert.deepEqual(external, [])
    assert.deepEqual(errors, [])
    console.log('Fase 9A: OCR y caché, selección, historial, zoom, cambios persistentes, giro, recorte, PDF mixto e integridad.')
  } finally {
    await browser.close()
  }
}

verify().catch((error) => { console.error(error); process.exitCode = 1 })
