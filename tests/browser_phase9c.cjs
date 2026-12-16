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
const checkpointOnly = process.argv.includes('--checkpoint')
const fixture = execFileSync(python, ['-c', [
  'import sys', 'from tests.fixtures_phase9c import scan_pdf', 'sys.stdout.buffer.write(scan_pdf())',
].join('; ')], { cwd: repo })
const digest = bytes => createHash('sha256').update(bytes).digest('hex')

async function verify() {
  const browser = await chromium.launch({ channel: 'chrome' })
  try {
    console.log('Chrome', browser.version())
    const context = await browser.newContext({ baseURL: url, viewport: { width: 1500, height: 1100 },
      permissions: ['clipboard-read', 'clipboard-write'] })
    const page = await context.newPage()
    const errors = []
    const external = []
    page.on('pageerror', error => errors.push(error.message))
    await context.route(/^https?:/, async route => {
      if (new URL(route.request().url()).origin === url) await route.continue()
      else { external.push(route.request().url()); await route.abort() }
    })
    await page.goto(url)
    if (evidence) await fs.mkdir(evidence, { recursive: true })
    const button = name => page.getByRole('button', { name, exact: true })
    const paper = page.locator('.paper[data-rendered=true]')
    const review = page.getByRole('dialog', { name: 'Revisar la exportación' })
    async function upload(name, buffer) {
      const request = page.waitForResponse(r => r.url() === url + '/api/documents' && r.request().method() === 'POST')
      await page.getByLabel('Archivo PDF').setInputFiles({ name, mimeType: 'application/pdf', buffer })
      const reply = await request
      assert.equal(reply.status(), 201)
      const record = await reply.json()
      assert.equal(record.sha256, digest(buffer))
      await paper.waitFor()
      return record
    }

    async function recognize(number) {
      const request = page.waitForResponse(r => r.url().includes('/pages/' + number + '/ocr?') &&
        r.request().method() === 'POST', { timeout: 90000 })
      await button('Reconocer texto').click()
      const reply = await request
      assert.equal(reply.status(), 200)
      await page.getByLabel('Edición de texto en la página').waitFor({ state: 'attached' })
      await paper.waitFor()
      return reply.json()
    }

    async function point([x, y], rotation) {
      const box = await paper.boundingBox()
      const [left, top] = rotation === 90 ? [1 - y, x] : [x, y]
      return [box.x + box.width * left, box.y + box.height * top]
    }

    async function selectMiddle(result) {
      const index = result.regions.findIndex(region => region.text.startsWith('Inicio'))
      assert.ok(index >= 0)
      const [first, last] = result.layout.lines[index].words.slice(1, 3).map(word => word.rect)
      await page.mouse.move(...await point([first[0], (first[1] + first[3]) / 2], result.layout.rotation))
      await page.mouse.down()
      await page.mouse.move(...await point([last[2], (last[1] + last[3]) / 2], result.layout.rotation), { steps: 8 })
      await page.mouse.up()
      await page.keyboard.press('Control+c')
      assert.equal(await page.evaluate(() => navigator.clipboard.readText()), 'tramo central')
    }

    async function preview() {
    const request = page.waitForResponse(r => new URL(r.url()).pathname.endsWith('/working-preview'))
      await button('Previsualizar').click()
      const reply = await request
      assert.equal(reply.status(), 200, await reply.text().then(text => reply.ok() ? '' : text))
      const image = page.getByRole('img', { name: 'Copia de trabajo de la página' })
      await image.waitFor()
      await page.waitForFunction(() => document.querySelector('img[alt="Copia de trabajo de la página"]')?.naturalWidth > 100)
      await button('Cerrar').click()
      return reply.body()
    }

    async function exportCopy(routes, retry = false) {
      await button('Exportar copia').click()
      for (const route of routes) await review.getByText(route, { exact: true }).waitFor()
      const posted = r => r.url().endsWith('/exports') && r.request().method() === 'POST'
      let failedBody
      if (retry) {
        await review.getByText(/Esta ruta aplana la página/).waitFor()
        await page.route('**/exports', route => route.fulfill({
          status: 503, json: { detail: 'Interrupción ficticia al escribir la copia.' },
        }), { times: 1 })
        const failed = page.waitForResponse(posted)
        await button('Descargar copia').click()
        const failedReply = await failed
        assert.equal(failedReply.status(), 503)
        failedBody = failedReply.request().postDataJSON()
        await review.getByRole('alert').getByText('Interrupción ficticia al escribir la copia.').waitFor()
      }
      const response = page.waitForResponse(posted)
      const download = page.waitForEvent('download')
      await button(retry ? 'Reintentar exportación' : 'Descargar copia').click()
      const reply = await response
      assert.equal(reply.status(), 201, reply.ok() ? '' : await reply.text())
      if (failedBody) assert.deepEqual(reply.request().postDataJSON(), failedBody)
      return fs.readFile(await (await download).path())
    }

    async function reopenCopy(name, bytes) {
      const copy = await upload(name + '.pdf', bytes)
      assert.equal(copy.pages, 3)
      await page.getByText('PDF importado. El original se ha guardado intacto.', { exact: true }).waitFor()
      if (evidence) {
        await fs.writeFile(path.join(evidence, name + '.pdf'), bytes)
        await paper.screenshot({ path: path.join(evidence, name + '.png') })
      }
      return copy
    }

    async function originalWithReplacement() {
      const original = await upload('Escaneo ficticio 9C.pdf', fixture)
      await button('Editar en la página').click()
      const first = await recognize(1)
      await selectMiddle(first)
      await page.keyboard.insertText('zona azul')
      await page.locator('.direct-text-layer[data-patch=true]').waitFor()
      return { original, first }
    }

    function verifyPdf(mode, copy, ...snapshots) {
      const chunks = [copy, ...snapshots]
      execFileSync(python, ['-m', 'tests.verify_phase9c_copy', mode, ...chunks.map(chunk => String(chunk.length))], {
        cwd: repo, input: Buffer.concat(chunks), stdio: ['pipe', 'inherit', 'inherit'],
      })
    }

    async function verifyOriginal(record) {
      const saved = await context.request.get('/api/documents/' + record.id + '/original')
      assert.equal(digest(await saved.body()), digest(fixture))
    }

    const { original, first } = await originalWithReplacement()
    if (checkpointOnly) {
      const snapshot = await preview()
      const copy = await exportCopy(['Página 1 · Escaneo por región'])
      verifyPdf('checkpoint', copy, snapshot)
      await reopenCopy('9c-sustitucion', copy)
      await verifyOriginal(original)
      console.log('9C: sustitución descargada y reabierta, texto, render, imágenes y original verificados')
    } else {
      const styleLine = first.layout.lines[first.regions.findIndex(region => region.text === 'Muestra de estilo')]
      assert.ok(styleLine)
      const [x0, y0, x1, y1] = styleLine.rect
      await page.mouse.click(...await point([(x0 + x1) / 2, (y0 + y1) / 2], 0))
      await page.keyboard.press('End')
      await page.keyboard.press('ArrowLeft')
      await page.keyboard.press('Shift+ArrowRight')
      await page.keyboard.press('Control+c')
      assert.equal(await page.evaluate(() => navigator.clipboard.readText()), 'o')
      await page.keyboard.press('ArrowLeft')
      await page.keyboard.insertText('az')
      const snapshot1 = await preview()

      await button('Página siguiente').click()
      await button('Página siguiente').click()
      const turned = await recognize(3)
      assert.equal(turned.layout.rotation, 90)
      await selectMiddle(turned)
      await page.keyboard.press('Delete')
      await page.locator('.scan-tools').getByText('Avanzado', { exact: true }).click()
      await button('Añadir en el cursor').click()
      await page.mouse.click(...await point([0.12, 0.76], 90))
      await page.keyboard.insertText('Nota nueva del revisor')
      const snapshot3 = await preview()
      const copy = await exportCopy(['Página 1 · Escaneo por región', 'Página 3 · Página como imagen'], true)
      verifyPdf('full', copy, snapshot1, snapshot3)
      await reopenCopy('9c-acumulada', copy)
      await button('Editar en la página').click()
      const visible1 = (await recognize(1)).regions.map(region => region.text).join(' ')
      assert.match(visible1, /Inicio zona azul final/)
      assert.match(visible1, /Muestra de estilazo/)
      assert.doesNotMatch(visible1, /tramo|central/)
      await button('Página siguiente').click()
      await button('Página siguiente').click()
      const visible3 = (await recognize(3)).regions.map(region => region.text).join(' ')
      assert.match(visible3, /Nota nueva del revisor/)
      assert.doesNotMatch(visible3, /tramo|central/)
      if (evidence) await paper.screenshot({ path: path.join(evidence, '9c-acumulada-pagina-3.png') })
      await verifyOriginal(original)
      console.log('9C: edición acumulada, dos rutas, reintento, reapertura y OCR visual verificados')
    }
    assert.deepEqual(external, [])
    assert.deepEqual(errors, [])
  } finally {
    await browser.close()
  }
}

verify().catch(error => { console.error(error); process.exitCode = 1 })
