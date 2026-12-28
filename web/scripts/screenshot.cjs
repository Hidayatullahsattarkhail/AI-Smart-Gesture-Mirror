#!/usr/bin/env node
/**
 * Visual + behavioural check of the built UI against the mock server.
 *
 *   npm run build && (npm run mock &) && node scripts/screenshot.cjs [outDir]
 *
 * Screenshots the kiosk at 1080p and 4K (at ~3 s and ~22 s), the companion
 * pair screen and every tab, asserts a gesture drag produces a layout.save on
 * the server, and fails on console errors.
 */
const { chromium } = require('playwright')
const fs = require('node:fs')
const path = require('node:path')

const BASE = process.env.BASE || 'http://127.0.0.1:8899'
const OUT = process.argv[2] || '/tmp/claude-0/s/277342098518/scratchpad/ui-shots'
fs.mkdirSync(OUT, { recursive: true })

const sleep = (ms) => new Promise((r) => setTimeout(r, ms))
const failures = []
const check = (name, ok, detail = '') => {
  console.log(`${ok ? 'PASS' : 'FAIL'} ${name}${ok || !detail ? '' : `  [${detail}]`}`)
  if (!ok) failures.push(name)
}
async function getJson(url, init) {
  const res = await fetch(url, init)
  return res.json()
}

function watchConsole(page, label, errors) {
  page.on('console', (m) => {
    if (m.type() === 'error') errors.push(`${label}: ${m.text()}`)
  })
  page.on('pageerror', (e) => errors.push(`${label}: ${e.message}`))
}

const post = (url, body) => getJson(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })

async function kiosk(browser, width, height, tag, errors) {
  await post(`${BASE}/__mock/auto`, { drag: false, voice: false, identity: false })
  const ctx = await browser.newContext({ viewport: { width, height }, deviceScaleFactor: 1 })
  const page = await ctx.newPage()
  watchConsole(page, `kiosk-${tag}`, errors)
  const start = Date.now()
  await page.goto(`${BASE}/?kiosk=1`, { waitUntil: 'networkidle' })
  await sleep(3000)
  await page.screenshot({ path: path.join(OUT, `kiosk-${tag}-3s.png`) })

  // Trigger a deterministic drag of the notes widget and verify the server got layout.save.
  const before = await getJson(`${BASE}/__mock/state`)
  const notesBefore = await page.evaluate(() => {
    const el = document.querySelector('[data-widget="notes"]')
    const r = el.getBoundingClientRect()
    return { left: r.left, top: r.top }
  })
  await post(`${BASE}/__mock/drag`, { widget: 'notes', dx: -0.25, dy: 0.1 })
  await sleep(600)
  const after = await getJson(`${BASE}/__mock/state`)
  const notesAfter = await page.evaluate(() => {
    const el = document.querySelector('[data-widget="notes"]')
    const r = el.getBoundingClientRect()
    return { left: r.left, top: r.top }
  })
  check(`${tag}: drag produced layout.save`, after.layoutSaves > before.layoutSaves, JSON.stringify(after.lastLayoutSave))
  check(`${tag}: layout.save was for notes`, after.lastLayoutSave && after.lastLayoutSave.widget === 'notes')
  check(`${tag}: notes widget moved left/down`, notesAfter.left < notesBefore.left - 50 && notesAfter.top > notesBefore.top + 20,
    `${JSON.stringify(notesBefore)} → ${JSON.stringify(notesAfter)}`)
  if (after.lastLayoutSave) {
    const { x, y, w, h } = after.lastLayoutSave
    check(`${tag}: saved rect is normalised & clamped`, x >= 0 && y >= 0 && x + w <= 1.0001 && y + h <= 1.0001 && w > 0 && h > 0,
      JSON.stringify(after.lastLayoutSave))
  }

  // Timeline for the 22 s shot: Urdu voice cycle (reply lands ~16 s, lingers 8 s),
  // greeting at 18 s (6 s), toast at 19.5 s (4 s) → all visible at 22.5 s.
  const at = async (ms) => { const d = ms - (Date.now() - start); if (d > 0) await sleep(d) }
  await at(12500)
  await post(`${BASE}/__mock/voice`, { text: 'آج موسم کیسا ہے', lang: 'ur' })
  await at(18000)
  await post(`${BASE}/__mock/identity`, {})
  await at(19500)
  await post(`${BASE}/__mock/command`, { action: 'toast', text: 'Note saved' })
  await at(22500)
  await page.screenshot({ path: path.join(OUT, `kiosk-${tag}-22s.png`) })

  const overlayText = await page.evaluate(() => document.body.innerText)
  check(`${tag}: Urdu reply rendered`, /چوبیس|سن لیا|اسلام آباد/.test(overlayText), overlayText.slice(0, 120))
  check(`${tag}: greeting rendered`, /Good (morning|afternoon|evening|night), Hidayat/.test(overlayText))
  check(`${tag}: toast rendered`, /Note saved/.test(overlayText))
  const cursorVisible = await page.evaluate(() => {
    const ring = document.querySelector('.fixed.z-\\[1000\\]')
    return ring ? getComputedStyle(ring).opacity : null
  })
  check(`${tag}: virtual cursor present`, cursorVisible !== null, String(cursorVisible))

  // No widget may be clipped outside the viewport.
  const clipped = await page.evaluate(() =>
    [...document.querySelectorAll('[data-widget]')].map((el) => {
      const r = el.getBoundingClientRect()
      return { w: el.dataset.widget, ok: r.left >= -1 && r.top >= -1 && r.right <= innerWidth + 1 && r.bottom <= innerHeight + 1 }
    }).filter((x) => !x.ok).map((x) => x.w),
  )
  check(`${tag}: no widget clipped`, clipped.length === 0, clipped.join(','))
  // No widget text overflow (scrollHeight > clientHeight by more than a few px).
  const overflow = await page.evaluate(() =>
    [...document.querySelectorAll('[data-widget]')].filter((el) => el.scrollHeight > el.clientHeight + 4 || el.scrollWidth > el.clientWidth + 4)
      .map((el) => `${el.dataset.widget}:${el.scrollHeight}/${el.clientHeight}`),
  )
  check(`${tag}: no widget content overflow`, overflow.length === 0, overflow.join(','))
  await ctx.close()
  await post(`${BASE}/__mock/auto`, { drag: true, voice: true, identity: true })
}

async function companion(browser, errors) {
  const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 1, isMobile: true, hasTouch: true })
  const page = await ctx.newPage()
  watchConsole(page, 'companion', errors)
  await page.goto(`${BASE}/app`, { waitUntil: 'networkidle' })
  await sleep(800)
  await page.screenshot({ path: path.join(OUT, 'companion-pair.png') })
  check('companion: pair screen shown', (await page.textContent('body')).includes('Pair with your mirror'))

  const code = await getJson(`${BASE}/api/pair/code`)
  await page.goto(`${BASE}/app?pair=${code.code}`, { waitUntil: 'networkidle' })
  await page.getByRole('button', { name: /Pair this phone/i }).click()
  await page.waitForSelector('text=Say to', { timeout: 5000 })
  await sleep(1200)
  await page.screenshot({ path: path.join(OUT, 'companion-home.png') })
  const token = await page.evaluate(() => localStorage.getItem('mirror.companion.token'))
  check('companion: paired and token stored', !!token)
  const st = await getJson(`${BASE}/__mock/state`)
  check('companion: server registered device', st.devices >= 1)

  // Home: send a quick chip and see the live reply appear.
  await page.getByRole('button', { name: 'Weather', exact: true }).click()
  await sleep(4500)
  const homeText = await page.textContent('body')
  check('companion: live reply shown on Home', /You said|degrees|Sure/.test(homeText))

  for (const tab of ['Notes', 'Events', 'Mirror', 'Profiles']) {
    await page.locator('nav button', { hasText: tab }).click()
    await sleep(900)
    await page.screenshot({ path: path.join(OUT, `companion-${tab.toLowerCase()}.png`) })
  }
  // Notes: add one through the UI and confirm the server has it.
  await page.locator('nav button', { hasText: 'Notes' }).click()
  await sleep(400)
  const before = (await getJson(`${BASE}/__mock/state`)).notes
  await page.getByPlaceholder('New note…').fill('Playwright was here')
  await page.getByRole('button', { name: 'Add note' }).click()
  await sleep(800)
  const afterNotes = (await getJson(`${BASE}/__mock/state`)).notes
  check('companion: note added via REST', afterNotes === before + 1)
  check('companion: new note visible', (await page.textContent('body')).includes('Playwright was here'))

  // Mirror tab: switch theme and check <html data-theme>.
  await page.locator('nav button', { hasText: 'Mirror' }).click()
  await sleep(400)
  await page.getByRole('button', { name: /Ember/ }).click()
  await sleep(500)
  check('companion: theme switch applied', (await page.evaluate(() => document.documentElement.dataset.theme)) === 'ember')
  await page.screenshot({ path: path.join(OUT, 'companion-mirror-ember.png') })
  await ctx.close()
}

;(async () => {
  const browser = await chromium.launch()
  const errors = []
  try {
    await kiosk(browser, 1920, 1080, '1080p', errors)
    await kiosk(browser, 3840, 2160, '4k', errors)
    await companion(browser, errors)
  } finally {
    await browser.close()
  }
  check('no console errors', errors.length === 0, errors.slice(0, 5).join(' | '))
  console.log(`\nScreenshots in ${OUT}:`)
  for (const f of fs.readdirSync(OUT).sort()) console.log('  ' + path.join(OUT, f))
  console.log(failures.length ? `\nFAILURES: ${failures.join('; ')}` : '\nAll checks passed')
  process.exit(failures.length ? 1 : 0)
})().catch((e) => {
  console.error(e)
  process.exit(1)
})
