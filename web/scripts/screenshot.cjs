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
  await post(`${BASE}/__mock/timer`, { seconds: 590 })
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

  for (const tab of ['Music', 'Alarms', 'Notes', 'Events', 'Mirror']) {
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


async function pairNewContext(browser, errors, label) {
  const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 1, isMobile: true, hasTouch: true })
  const page = await ctx.newPage()
  watchConsole(page, label, errors)
  const code = await getJson(`${BASE}/api/pair/code`)
  await page.goto(`${BASE}/app?pair=${code.code}`, { waitUntil: 'networkidle' })
  await page.getByRole('button', { name: /Pair this phone/i }).click()
  await page.waitForSelector('text=Say to', { timeout: 5000 })
  return { ctx, page }
}

async function musicAlarms(browser, errors) {
  await post(`${BASE}/__mock/auto`, { drag: false, voice: false, identity: false })
  await post(`${BASE}/__mock/cursor`, { pause: true })
  await post(`${BASE}/__mock/timer`, { seconds: 590 })
  await post(`${BASE}/api/layout/reset`, {})
  await post(`${BASE}/api/music/play`, {})
  const ctx = await browser.newContext({ viewport: { width: 1920, height: 1080 }, deviceScaleFactor: 1 })
  const page = await ctx.newPage()
  watchConsole(page, 'kiosk-music', errors)
  await page.goto(`${BASE}/?kiosk=1`, { waitUntil: 'networkidle' })
  await sleep(2500)

  const musicText = await page.locator('[data-widget="music"]').innerText()
  check('music: widget shows the playing track', /Tum Hi Ho/.test(musicText) && /Arijit/.test(musicText), musicText.replace(/\s+/g, ' '))
  const w1 = await page.locator('[data-testid="music-progress"]').evaluate((el) => el.getBoundingClientRect().width)
  await sleep(2600)
  const w2 = await page.locator('[data-testid="music-progress"]').evaluate((el) => el.getBoundingClientRect().width)
  check('music: progress bar advances', w2 > w1 + 0.5, `${w1.toFixed(1)} → ${w2.toFixed(1)}`)
  const alarmsText = (await page.locator('[data-widget="alarms"]').innerText()).replace(/\s+/g, ' ')
  check('alarms: widget shows alarms', /07:00/.test(alarmsText) && /Gym/.test(alarmsText) && /Weekdays/.test(alarmsText), alarmsText)
  check('alarms: widget shows timer countdown', /Tea/.test(alarmsText) && /9:[0-5]\d/.test(alarmsText), alarmsText)
  await page.screenshot({ path: path.join(OUT, 'kiosk-music-alarms.png') })

  // Pointer click on the music card's play/pause button → music_pause
  let n = (await getJson(`${BASE}/__mock/state`)).commands.length
  await page.locator('[data-widget="music"] button[aria-label="Pause"]').click()
  await sleep(500)
  let st = await getJson(`${BASE}/__mock/state`)
  check('music: clicking the card sent music_pause', st.commands.slice(n).includes('music_pause'), JSON.stringify(st.commands.slice(n)))
  check('music: widget shows paused state', (await page.locator('[data-widget="music"] button[aria-label="Play"]').count()) === 1)

  // Pinch-click on the card (gesture path) → music_resume
  const card = await page.locator('[data-widget="music"]').boundingBox()
  const cx = (card.x + 12) / 1920            // inside the card's padding: still toggles
  const cy = (card.y + card.height - 8) / 1080
  n = (await getJson(`${BASE}/__mock/state`)).commands.length
  await post(`${BASE}/__mock/gesture`, { type: 'pinch_start', x: cx, y: cy })
  await sleep(150)
  await post(`${BASE}/__mock/gesture`, { type: 'click', x: cx, y: cy })
  await sleep(500)
  st = await getJson(`${BASE}/__mock/state`)
  check('music: pinch-click on the card sent music_resume', st.commands.slice(n).includes('music_resume'), JSON.stringify(st.commands.slice(n)))

  // Swipe left while playing → music_next (not the news)
  n = (await getJson(`${BASE}/__mock/state`)).commands.length
  await post(`${BASE}/__mock/gesture`, { type: 'swipe', direction: 'left', x: 0.5, y: 0.5, dx: -0.3, dy: 0 })
  await sleep(500)
  st = await getJson(`${BASE}/__mock/state`)
  check('music: swipe left while playing sent music_next', st.commands.slice(n).includes('music_next'), JSON.stringify(st.commands.slice(n)))
  check('music: mock advanced to the next track', st.music.title === 'Kesariya', st.music.title)
  await sleep(400)
  check('music: widget shows the new track', /Kesariya/.test(await page.locator('[data-widget="music"]').innerText()))

  // Ringing overlay + pinch-click on Dismiss
  await post(`${BASE}/__mock/ring`, { kind: 'timer', label: 'Tea' })
  await sleep(900)
  check('alarms: ringing overlay visible', await page.locator('[data-testid="ringing"]').isVisible())
  await page.screenshot({ path: path.join(OUT, 'kiosk-ringing.png') })
  const box = await page.locator('[data-testid="dismiss"]').boundingBox()
  const nx = (box.x + box.width / 2) / 1920
  const ny = (box.y + box.height / 2) / 1080
  n = (await getJson(`${BASE}/__mock/state`)).commands.length
  await post(`${BASE}/__mock/cursor`, { x: nx, y: ny })
  await post(`${BASE}/__mock/gesture`, { type: 'pinch_start', x: nx, y: ny })
  await sleep(200)
  await post(`${BASE}/__mock/gesture`, { type: 'click', x: nx, y: ny })
  await sleep(800)
  st = await getJson(`${BASE}/__mock/state`)
  check('alarms: pinch-click on Dismiss sent alarm_dismiss', st.commands.slice(n).includes('alarm_dismiss'), JSON.stringify(st.commands.slice(n)))
  check('alarms: overlay hidden after dismiss', (await page.locator('[data-testid="ringing"]').count()) === 0)

  // Alarm ringing variant for the screenshot record
  await post(`${BASE}/__mock/ring`, { kind: 'alarm', id: 1, label: 'Gym', time: '07:00' })
  await sleep(900)
  await page.screenshot({ path: path.join(OUT, 'kiosk-ringing-alarm.png') })
  await page.locator('[data-testid="snooze"]').click({ force: true })
  await sleep(600)
  st = await getJson(`${BASE}/__mock/state`)
  check('alarms: Snooze button sent alarm_snooze', st.commands.includes('alarm_snooze') && !st.alarms.ringing)
  await ctx.close()

  // Companion: Music + Alarms tabs
  const { ctx: pctx, page: phone } = await pairNewContext(browser, errors, 'companion-music')
  await phone.locator('nav button', { hasText: 'Music' }).click()
  await sleep(1200)
  const musicTab = await phone.textContent('body')
  check('companion: music tab renders now playing + spotify', /Now playing/i.test(musicTab) && /Kesariya/.test(musicTab) && /Spotify/.test(musicTab) && /Library/.test(musicTab))
  await phone.screenshot({ path: path.join(OUT, 'companion-music.png') })
  await phone.getByRole('button', { name: 'Previous' }).click()
  await sleep(600)
  st = await getJson(`${BASE}/__mock/state`)
  check('companion: previous via REST', st.music.title === 'Tum Hi Ho', st.music.title)

  await phone.locator('nav button', { hasText: 'Alarms' }).click()
  await sleep(1000)
  const alarmsBefore = (await getJson(`${BASE}/__mock/state`)).alarms
  await phone.getByLabel('Alarm time').fill('06:45')
  await phone.getByPlaceholder('Label (optional)').first().fill('Fajr')
  await phone.getByRole('button', { name: 'Every day', exact: true }).click()
  await phone.getByRole('button', { name: 'Add alarm' }).click()
  await sleep(900)
  let alarmsAfter = (await getJson(`${BASE}/__mock/state`)).alarms
  check('companion: alarm added via REST', alarmsAfter.count === alarmsBefore.count + 1, JSON.stringify(alarmsAfter))
  check('companion: new alarm visible', /06:45/.test(await phone.textContent('body')))
  await phone.getByRole('button', { name: '5 min', exact: true }).click()
  await sleep(900)
  alarmsAfter = (await getJson(`${BASE}/__mock/state`)).alarms
  check('companion: 5-min timer added via REST', alarmsAfter.timers === alarmsBefore.timers + 1, JSON.stringify(alarmsAfter))
  check('companion: timer countdown visible', /4:5\d|5:00/.test(await phone.textContent('body')))
  await phone.screenshot({ path: path.join(OUT, 'companion-alarms.png') })
  await pctx.close()

  await post(`${BASE}/__mock/cursor`, { pause: false })
  await post(`${BASE}/__mock/auto`, { drag: true, voice: true, identity: true })
}

;(async () => {
  const browser = await chromium.launch()
  const errors = []
  try {
    await kiosk(browser, 1920, 1080, '1080p', errors)
    await kiosk(browser, 3840, 2160, '4k', errors)
    await companion(browser, errors)
    await musicAlarms(browser, errors)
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
