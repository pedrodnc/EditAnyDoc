// Contact sheet of actual Studio screenshots. No resampling within each strip.
const path = require('node:path')
const fs = require('node:fs/promises')
const { chromium } = require(process.env.LDS_PLAYWRIGHT_MODULE || 'playwright-core')
const dir = process.env.LDS_BROWSER_EVIDENCE
async function report() {
  const browser = await chromium.launch({ channel: 'chrome' })
  try {
    const page = await browser.newPage({ viewport: { width: 1032, height: 720 } })
    const samples = [
      ['Sombra y JPEG', '1-Inicio-delete-before', '1-Inicio-delete', 92],
      ['Sustitución con estilo estimado', '1-Inicio-replace-before', '1-Inicio-replace', 92],
      ['Borrado dentro de una palabra', '2-partial-before', '2-partial', 92],
      ['Edición junto a la regla de tabla', '2-Datos-replace-before', '2-Datos-replace', 254],
      ['Estilo copiado de la línea vecina', '1-Inicio-replace-before', '1-copy', 92],
    ]
    const html = ['<header>Local Document Studio · 9B</header><main><b>Original</b><b>Vista en Documentos</b>']
    for (const [label, before, after, y] of samples) {
      html.push('<h2>' + label + '</h2>')
      for (const file of [before, after]) {
        const png = await fs.readFile(path.join(dir, file + '.png'))
        html.push('<div><img style="top:-' + y + 'px" src="data:image/png;base64,' + png.toString('base64') + '"></div>')
      }
    }
    await page.setContent('<style>body{margin:24px 28px;background:#eef2f5;color:#183346;font:16px Segoe UI}header{font-weight:650;font-size:23px;margin-bottom:16px}main{display:grid;grid-template-columns:1fr 1fr;gap:6px 16px}b{color:#006d71}h2{grid-column:span 2;font-size:15px;margin:6px 0 0}div{height:82px;position:relative;overflow:hidden}img{position:absolute;left:-18px}</style>' + html.join('') + '</main>')
    await page.screenshot({path:path.join(dir,'comparacion-9b.png'),fullPage:true})
  } finally { await browser.close() }
}
report().catch(error => { console.error(error); process.exitCode = 1 })
