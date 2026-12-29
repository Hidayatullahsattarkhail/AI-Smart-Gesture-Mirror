#!/usr/bin/env node
/**
 * Mock Smart Mirror engine for UI development and screenshots.
 *
 * Serves the built UI (../mirror/server/static) with SPA fallback, speaks the
 * WebSocket protocol from docs/ROADMAP.md with fake data, and implements the
 * REST API with in-memory state. Extra test hooks live under /__mock/*.
 *
 *   npm run build && npm run mock      → http://127.0.0.1:8899
 */
import http from 'node:http'
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { WebSocketServer } from 'ws'

const __dirname = path.dirname(fileURLToPath(import.meta.url))
const STATIC = path.resolve(__dirname, '../../mirror/server/static')
const PORT = Number(process.env.PORT || 8899)
const HOST = '127.0.0.1'

// ----------------------------------------------------------------------------- state
const now = () => Date.now() / 1000
const state = {
  settings: { theme: 'aurora', language: 'auto', widgets: ['clock', 'weather', 'news', 'calendar', 'notes', 'motivation', 'music', 'alarms'] },
  layout: {
    // Partial layout on purpose: the UI must fall back to defaults for the rest.
    clock: { x: 0.04, y: 0.05, w: 0.3, h: 0.2, visible: true },
    notes: { x: 0.68, y: 0.31, w: 0.28, h: 0.3, visible: true },
  },
  notes: [
    { id: 1, text: 'Buy milk and eggs', done: false, created_at: new Date().toISOString(), user_id: 0 },
    { id: 2, text: 'Call Ahmed about the demo', done: false, created_at: new Date().toISOString(), user_id: 0 },
    { id: 3, text: 'Renew car insurance', done: true, created_at: new Date().toISOString(), user_id: 0 },
    { id: 4, text: 'Book dentist appointment', done: false, created_at: new Date().toISOString(), user_id: 0 },
  ],
  events: [
    { id: 1, title: 'Team standup', time: '10:00', date: null, repeat: 'daily', weekday: null, when: '10:00' },
    { id: 2, title: 'Lunch with Sara', time: '13:30', date: null, repeat: null, weekday: null, when: '13:30' },
    { id: 3, title: 'Investor call', time: '17:00', date: null, repeat: 'weekly', weekday: 'thursday', when: 'Thu 17:00' },
  ],
  users: [{ id: 1, name: 'Hidayat', face_count: 0, last_seen: null, created_at: new Date().toISOString(), prefs: { lang: 'auto' } }],
  facts: { 1: [{ id: 1, fact: "User's sister's wedding is on the 14th.", created_at: new Date().toISOString() }] },
  workouts: { 1: [{ id: 1, exercise: 'squat', reps: 12, started_at: new Date(Date.now() - 86400000).toISOString(), ended_at: new Date(Date.now() - 86400000 + 95000).toISOString(), notes: '95s' }] },
  cameraOn: true,
  present: true,
  enrol: null,
  fitness: { active: false, exercise: null, reps: 0, hold_seconds: 0, target: null, stage: 'idle', angle: null, feedback: '', feedback_ur: '', started: 0, posture: null, userId: 0 },
  devices: [],
  pairCode: { code: '482913', url: `http://${HOST}:${PORT}/app?pair=482913`, expires_at: now() + 600 },
  layoutSaves: 0,
  lastLayoutSave: null,
  nextId: 100,
  auto: { drag: true, voice: true, identity: true, posture: true },
  music: { state: 'playing', source: 'local', queue: [], index: 0, position: 30, volume: 60 },
  spotify: { configured: true, connected: false },
  alarms: [
    { id: 1, time: '07:00', label: 'Gym', days: ['mon', 'tue', 'wed', 'thu', 'fri'], enabled: true, user_id: 0 },
    { id: 2, time: '21:30', label: '', days: null, enabled: true, user_id: 0 },
  ],
  timers: [{ id: 1, label: 'Tea', duration: 25, ends_at: now() + 25, ends_at_iso: '' }],
  ringing: null,
  snoozed: [],
  commands: [],
}
const retained = {
  'data.weather': {
    temp: 24, feels_like: 26, condition: 'Partly cloudy', description: 'few clouds', icon: '02d',
    city: 'Islamabad', unit: '°C', humidity: 48, wind_kph: 11, updated_at: new Date().toISOString(),
  },
  'data.news': {
    headlines: [
      { title: 'Pakistan launches national AI policy with focus on local-language models', source: 'Dawn' },
      { title: 'SpaceX Starship completes first full orbital flight and recovery', source: 'BBC News' },
      { title: 'Global markets rally as inflation cools faster than expected', source: 'Reuters' },
      { title: 'Scientists grow functional mini-kidneys from stem cells', source: 'Nature' },
      { title: 'Karachi to get its first electric bus rapid transit line next year', source: 'Express Tribune' },
    ],
    updated_at: new Date().toISOString(),
  },
  'data.calendar': { events: state.events, updated_at: new Date().toISOString() },
  'data.notes': { notes: state.notes },
  'system.status': { camera: true, mic: true, ai: true, music: true, alarms: true, fitness: true, spotify: false, version: '2.0.0-dev', uptime: 42 },
  'voice.state': { state: 'idle' },
  'vision.presence': { present: true, faces: 1 },
}
const publicConfig = {
  app_name: 'Smart Mirror',
  persona_name: 'Mirror',
  language: 'auto',
  languages: ['en', 'ur'],
  ui: { theme: 'aurora', show_motivation: true, clock_24h: true, scale: 1, widgets: state.settings.widgets },
  features: { gestures: true, voice: true, faces: true, fitness: true, ai: true, music: true, alarms: true },
}


// ----------------------------------------------------------------------------- music + alarms (mock)
const LIBRARY = [
  { title: 'Tum Hi Ho', artist: 'Arijit Singh', album: 'Aashiqui 2', duration: 262, art_url: null, folder: 'bollywood', path: 'music/bollywood/Tum Hi Ho.mp3' },
  { title: 'Kesariya', artist: 'Arijit Singh', album: 'Brahmastra', duration: 268, art_url: null, folder: 'bollywood', path: 'music/bollywood/Kesariya.mp3' },
  { title: 'Rain Sounds', artist: '', album: '', duration: 600, art_url: null, folder: '', path: 'music/Rain Sounds.mp3' },
]
state.music.queue = LIBRARY
const pad2 = (n) => String(n).padStart(2, '0')
const localIso = (d) => `${d.getFullYear()}-${pad2(d.getMonth() + 1)}-${pad2(d.getDate())}T${pad2(d.getHours())}:${pad2(d.getMinutes())}`
const DAYS = ['mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun']

function musicPayload() {
  const m = state.music
  const t = m.index >= 0 ? m.queue[m.index] : null
  return {
    state: m.state, source: m.source, title: t?.title ?? null, artist: t?.artist ?? null, album: t?.album ?? null,
    art_url: t?.art_url ?? null, position: m.position, duration: t?.duration ?? null, volume: m.volume,
    queue_length: m.queue.length, queue_index: m.index, library_count: LIBRARY.length,
    spotify_connected: state.spotify.connected, spotify_configured: state.spotify.configured, device: null,
    updated_at: now(), error: null,
  }
}
function publishMusic() { broadcastEvent('data.music', musicPayload(), { retain: true }) }
function musicPlay(query, source) {
  if (source === 'spotify' && !state.spotify.connected) return { ok: false, reason: 'not_connected', detail: '', track: null, state: musicPayload() }
  let tracks = LIBRARY
  if (query) {
    const q = String(query).toLowerCase()
    tracks = LIBRARY.filter((t) => [t.title, t.artist, t.album, t.folder].some((f) => f && f.toLowerCase().includes(q)))
  }
  if (!tracks.length) return { ok: false, reason: 'not_found', detail: query, track: null, state: musicPayload() }
  state.music = { ...state.music, queue: tracks, index: 0, position: 0, state: 'playing', source: source === 'spotify' ? 'spotify' : 'local' }
  publishMusic()
  return { ok: true, reason: '', detail: '', track: tracks[0], state: musicPayload() }
}
function musicSimple(action, value) {
  const m = state.music
  const fail = (reason) => ({ ok: false, reason, detail: '', track: null, state: musicPayload() })
  if (action === 'pause') { if (m.state === 'playing') m.state = 'paused' }
  else if (action === 'resume') { if (m.state === 'paused') m.state = 'playing'; else if (m.state === 'stopped') return musicPlay() }
  else if (action === 'next') { if (m.index + 1 < m.queue.length) { m.index++; m.position = 0 } else return fail('end_of_queue') }
  else if (action === 'previous') { if (m.index > 0) { m.index--; m.position = 0 } else return fail('start_of_queue') }
  else if (action === 'stop') { m.state = 'stopped'; m.index = -1; m.position = 0 }
  else if (action === 'volume') m.volume = Math.max(0, Math.min(100, Number(value ?? 50)))
  else return fail('error')
  publishMusic()
  const t = m.index >= 0 ? m.queue[m.index] : null
  return { ok: true, reason: '', detail: '', track: t, state: musicPayload() }
}
function nextFire(a) {
  if (!a.enabled) return null
  const [h, mi] = String(a.time).split(':').map(Number)
  const n = new Date()
  for (let off = 0; off < 8; off++) {
    const d = new Date(n)
    d.setDate(n.getDate() + off)
    d.setHours(h, mi, 0, 0)
    if (d <= n) continue
    if (!a.days || !a.days.length || a.days.includes(DAYS[(d.getDay() + 6) % 7])) return localIso(d)
  }
  return null
}
function alarmsPayload() {
  const t = now()
  return {
    alarms: state.alarms.map((a) => ({ ...a, next_fire: nextFire(a) })),
    timers: state.timers.map((x) => ({ ...x, remaining: Math.max(0, Math.round(x.ends_at - t)) })),
    ringing: state.ringing, snoozed: state.snoozed, updated_at: t,
  }
}
function publishAlarms() { broadcastEvent('data.alarms', alarmsPayload(), { retain: true }) }
function ring(kind, id, label, time) {
  state.ringing = { kind, id, label: label || '', time: time || null, since: now() }
  broadcastEvent('alarm.ring', state.ringing)
  publishAlarms()
}
function dismiss() {
  const r = state.ringing
  state.ringing = null
  if (r) broadcastEvent('alarm.dismissed', { kind: r.kind, id: r.id })
  publishAlarms()
  return r
}
function snooze(minutes) {
  const r = state.ringing
  if (!r) return null
  const mins = Number(minutes) || 9
  state.ringing = null
  const until = new Date(Date.now() + mins * 60000)
  state.snoozed.push({ kind: r.kind, label: r.label, until: localIso(until) })
  broadcastEvent('alarm.snoozed', { kind: r.kind, id: r.id, until: until.toISOString() })
  publishAlarms()
  return { until: until.toISOString(), minutes: mins }
}
function handleCommand(msg) {
  const a = msg.action
  if (a === 'music_play') musicPlay(msg.query, msg.source)
  else if (a === 'music_pause') musicSimple('pause')
  else if (a === 'music_resume') musicSimple('resume')
  else if (a === 'music_next') musicSimple('next')
  else if (a === 'music_prev') musicSimple('previous')
  else if (a === 'music_stop') musicSimple('stop')
  else if (a === 'music_volume') musicSimple('volume', msg.volume)
  else if (a === 'alarm_dismiss') dismiss()
  else if (a === 'alarm_snooze') snooze(msg.minutes)
  else if (a === 'timer_cancel') { state.timers = msg.id ? state.timers.filter((t) => t.id !== Number(msg.id)) : state.timers.slice(1); publishAlarms() }
  else if (a === 'workout_start') startWorkout(msg.exercise, msg.target)
  else if (a === 'workout_stop') stopWorkout()
  else return false
  return true
}
retained['data.music'] = musicPayload()
retained['data.alarms'] = alarmsPayload()

// ----------------------------------------------------------------------------- fitness + faces (mock)
const EXERCISES = [
  { key: 'squat', name: 'squats', name_ur: 'اسکواٹس', kind: 'reps' },
  { key: 'lunge', name: 'lunges', name_ur: 'لنجز', kind: 'reps' },
  { key: 'pushup', name: 'push-ups', name_ur: 'پش اپس', kind: 'reps' },
  { key: 'bicep_curl', name: 'bicep curls', name_ur: 'بائسپ کرلز', kind: 'reps' },
  { key: 'shoulder_press', name: 'shoulder presses', name_ur: 'شولڈر پریس', kind: 'reps' },
  { key: 'situp', name: 'sit-ups', name_ur: 'سٹ اپس', kind: 'reps' },
  { key: 'jumping_jack', name: 'jumping jacks', name_ur: 'جمپنگ جیکس', kind: 'jacks' },
  { key: 'plank', name: 'plank', name_ur: 'پلینک', kind: 'hold' },
]
function fitnessPayload() {
  const f = state.fitness
  const ex = EXERCISES.find((e) => e.key === f.exercise) || null
  return {
    active: f.active, exercise: f.exercise, exercise_name: ex?.name ?? null, exercise_name_ur: ex?.name_ur ?? null,
    kind: ex?.kind ?? null, reps: f.reps, hold_seconds: f.hold_seconds, target: f.target, stage: f.stage, angle: f.angle,
    feedback: f.feedback, feedback_ur: f.feedback_ur, elapsed: f.active ? Math.floor(now() - f.started) : 0,
    posture: f.posture, exercises: EXERCISES, updated_at: now(),
  }
}
function publishFitness() { broadcastEvent('fitness.state', fitnessPayload(), { retain: true }) }
let fitnessTimer = null
let poseTimer = null
/** 33 pose landmarks for a frontal body; `depth` 0 = standing, 1 = deep squat. */
function poseFor(depth, t) {
  const lm = Array.from({ length: 33 }, () => [0.5, 0.5, 0])
  const sway = 0.01 * Math.sin(t * 2)
  const hipY = 0.52 + 0.1 * depth
  const kneeY = 0.72 + 0.02 * depth
  const kneeOut = 0.06 + 0.1 * depth
  lm[0] = [0.5 + sway, 0.16 + 0.1 * depth, 0.99]
  lm[2] = [0.48 + sway, 0.15 + 0.1 * depth, 0.9]; lm[5] = [0.52 + sway, 0.15 + 0.1 * depth, 0.9]
  lm[7] = [0.46 + sway, 0.16 + 0.1 * depth, 0.9]; lm[8] = [0.54 + sway, 0.16 + 0.1 * depth, 0.9]
  lm[11] = [0.42 + sway, 0.3 + 0.1 * depth, 0.99]; lm[12] = [0.58 + sway, 0.3 + 0.1 * depth, 0.99]
  lm[13] = [0.37 + sway, 0.42 + 0.06 * depth, 0.95]; lm[14] = [0.63 + sway, 0.42 + 0.06 * depth, 0.95]
  lm[15] = [0.36 + sway, 0.3 + 0.1 * depth, 0.9]; lm[16] = [0.64 + sway, 0.3 + 0.1 * depth, 0.9]   // arms forward/up
  lm[23] = [0.45, hipY, 0.99]; lm[24] = [0.55, hipY, 0.99]
  lm[25] = [0.45 - kneeOut, kneeY, 0.97]; lm[26] = [0.55 + kneeOut, kneeY, 0.97]
  lm[27] = [0.44, 0.93, 0.95]; lm[28] = [0.56, 0.93, 0.95]
  return lm
}
function startWorkout(exercise, target, userId = 0) {
  const ex = EXERCISES.find((e) => e.key === exercise)
  if (!ex) return null
  stopWorkoutTimers()
  state.fitness = { active: true, exercise: ex.key, reps: 0, hold_seconds: 0, target: target ? Number(target) : null, stage: 'up', angle: 172, feedback: '', feedback_ur: '', started: now(), posture: null, userId }
  publishFitness()
  const t0 = Date.now()
  let lastRepAt = t0
  poseTimer = setInterval(() => {
    const t = (Date.now() - t0) / 1000
    const phase = (t % 3) / 3                       // 3 s per rep
    const depth = 0.5 - 0.5 * Math.cos(phase * 2 * Math.PI)
    broadcastEvent('vision.pose', { landmarks: poseFor(depth, t), ts: now() })
    const f = state.fitness
    f.angle = Math.round(172 - 85 * depth)
    const stage = depth > 0.5 ? 'down' : 'up'
    if (stage !== f.stage) {
      if (stage === 'up' && Date.now() - lastRepAt > 1200) {
        f.reps += 1
        lastRepAt = Date.now()
        if (f.reps === 3) { f.feedback = 'Go a little lower.'; f.feedback_ur = 'تھوڑا اور نیچے جائیں۔' }
        if (f.target && f.reps >= f.target) { f.stage = stage; publishFitness(); return stopWorkout() }
      }
      f.stage = stage
      publishFitness()
    } else if (ex.kind === 'hold') {
      f.hold_seconds = Math.round(t * 10) / 10; f.stage = 'hold'
    }
  }, 100)
  fitnessTimer = setInterval(publishFitness, 1000)
  return fitnessPayload()
}
function stopWorkoutTimers() { clearInterval(poseTimer); clearInterval(fitnessTimer); poseTimer = fitnessTimer = null }
function stopWorkout() {
  const f = state.fitness
  if (!f.active) return { active: false }
  stopWorkoutTimers()
  const duration = Math.floor(now() - f.started)
  const ex = EXERCISES.find((e) => e.key === f.exercise)
  const reps = ex?.kind === 'hold' ? Math.floor(f.hold_seconds) : f.reps
  const w = { id: state.nextId++, exercise: f.exercise, reps, started_at: new Date(f.started * 1000).toISOString(), ended_at: new Date().toISOString(), notes: `${duration}s` }
  state.workouts[f.userId] = [w, ...(state.workouts[f.userId] || [])]
  f.active = false
  publishFitness()
  const summary = ex?.kind === 'hold' ? `Great work! You held the plank for ${reps} seconds.` : `Great work! ${reps} ${ex?.name ?? f.exercise} in ${duration} seconds.`
  return { ...w, summary, duration }
}
function setPosture(score) {
  const tips = score < 60 ? ['Sit up straight, shoulders back.'] : []
  state.fitness.posture = { score, tilt: 3.2, head_forward: 0.12, slouch: score < 60 ? 0.6 : 0.05, tips, tips_ur: score < 60 ? ['سیدھے بیٹھیں، کندھے پیچھے۔'] : [], ts: now() }
  publishFitness()
  if (score < 60) broadcastEvent('fitness.posture_alert', state.fitness.posture)
}
// Enrolment: one sample per second once started.
let enrolTimer = null
function startEnrol(userId, samples) {
  clearInterval(enrolTimer)
  state.enrol = { active: true, user_id: userId, collected: 0, needed: samples, done: false, error: null }
  enrolTimer = setInterval(() => {
    const e = state.enrol
    if (!e || e.done) return clearInterval(enrolTimer)
    e.collected += 1
    if (e.collected >= e.needed) {
      e.done = true; e.active = false
      const u = state.users.find((x) => x.id === e.user_id)
      if (u) u.face_count = (u.face_count || 0) + e.collected
      broadcastEvent('vision.enrolment', { ...e })
      clearInterval(enrolTimer)
    }
  }, 1000)
  return { ...state.enrol }
}
// A tiny PNG (gradient with a lighter face-shaped blob) generated without dependencies.
import zlib from 'node:zlib'
function crc32(buf) {
  let c, crc = 0xffffffff
  for (let n = 0; n < buf.length; n++) {
    c = (crc ^ buf[n]) & 0xff
    for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1
    crc = (crc >>> 8) ^ c
  }
  return (crc ^ 0xffffffff) >>> 0
}
function pngChunk(type, data) {
  const len = Buffer.alloc(4); len.writeUInt32BE(data.length)
  const td = Buffer.concat([Buffer.from(type, 'ascii'), data])
  const crc = Buffer.alloc(4); crc.writeUInt32BE(crc32(td))
  return Buffer.concat([len, td, crc])
}
function snapshotPng(w = 160, h = 120) {
  const raw = Buffer.alloc((w * 3 + 1) * h)
  for (let y = 0; y < h; y++) {
    raw[y * (w * 3 + 1)] = 0
    for (let x = 0; x < w; x++) {
      const i = y * (w * 3 + 1) + 1 + x * 3
      const dx = (x - w / 2) / (w * 0.18), dy = (y - h * 0.42) / (h * 0.3)
      const face = dx * dx + dy * dy < 1
      raw[i] = face ? 214 : 20 + Math.round(40 * y / h)
      raw[i + 1] = face ? 170 : 24 + Math.round(30 * x / w)
      raw[i + 2] = face ? 140 : 40
    }
  }
  const ihdr = Buffer.alloc(13); ihdr.writeUInt32BE(w, 0); ihdr.writeUInt32BE(h, 4); ihdr[8] = 8; ihdr[9] = 2; ihdr[10] = 0; ihdr[11] = 0; ihdr[12] = 0
  return Buffer.concat([Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]), pngChunk('IHDR', ihdr), pngChunk('IDAT', zlib.deflateSync(raw)), pngChunk('IEND', Buffer.alloc(0))])
}
const SNAPSHOT = snapshotPng()
retained['fitness.state'] = fitnessPayload()

// ----------------------------------------------------------------------------- http
const MIME = {
  '.html': 'text/html; charset=utf-8', '.js': 'text/javascript', '.css': 'text/css', '.svg': 'image/svg+xml',
  '.png': 'image/png', '.json': 'application/json', '.webmanifest': 'application/manifest+json', '.ico': 'image/x-icon',
  '.woff2': 'font/woff2',
}

function json(res, status, body) {
  res.writeHead(status, { 'Content-Type': 'application/json' })
  res.end(body === undefined ? '' : JSON.stringify(body))
}
function readBody(req) {
  return new Promise((resolve) => {
    let data = ''
    req.on('data', (c) => (data += c))
    req.on('end', () => {
      try { resolve(data ? JSON.parse(data) : {}) } catch { resolve({}) }
    })
  })
}
function authorized(req, url) {
  if (url.pathname.startsWith('/api/pair/code') || url.pathname.startsWith('/api/pair/claim')) return true
  const auth = req.headers.authorization || ''
  if (!auth) return true // kiosk on localhost
  const token = auth.replace(/^Bearer\s+/i, '')
  const dev = state.devices.find((d) => d.token === token)
  if (dev) dev.last_used = new Date().toISOString()
  return !!dev
}

async function handleApi(req, res, url) {
  const p = url.pathname
  const m = req.method
  if (!authorized(req, url)) return json(res, 401, { detail: 'Not paired' })
  const body = m === 'GET' || m === 'DELETE' ? {} : await readBody(req)

  if (p === '/api/status' && m === 'GET') return json(res, 200, { ok: true, ...retained['system.status'] })
  if (p === '/api/config' && m === 'GET') return json(res, 200, publicConfig)
  if (p === '/api/pair/code' && m === 'GET') return json(res, 200, state.pairCode)
  if (p === '/api/pair/claim' && m === 'POST') {
    if (String(body.code) !== state.pairCode.code) return json(res, 400, { detail: 'Wrong or expired code' })
    const token = 'tok_' + Math.random().toString(36).slice(2, 14)
    state.devices.push({ token, label: body.label || 'My phone', created_at: new Date().toISOString() })
    broadcast({ type: 'pairing', paired_devices: state.devices.length })
    return json(res, 200, { token, label: body.label || 'My phone' })
  }
  if (p === '/api/pair/devices' && m === 'GET') return json(res, 200, state.devices.map(({ token, ...d }) => ({ token: token.slice(0, 8) + '…', ...d })))
  if (p.startsWith('/api/pair/devices/') && m === 'DELETE') {
    state.devices = state.devices.filter((d) => d.token !== p.split('/').pop())
    broadcast({ type: 'pairing', paired_devices: state.devices.length })
    return json(res, 204)
  }
  if (p === '/api/notes' && m === 'GET') return json(res, 200, state.notes)
  if (p === '/api/notes' && m === 'POST') {
    const note = { id: state.nextId++, text: String(body.text || '').trim(), done: false, created_at: new Date().toISOString(), user_id: 0 }
    state.notes.unshift(note)
    publishNotes()
    return json(res, 201, note)
  }
  if (p.startsWith('/api/notes/') && (m === 'PATCH' || m === 'DELETE')) {
    const id = Number(p.split('/').pop())
    if (m === 'DELETE') state.notes = state.notes.filter((n) => n.id !== id)
    else state.notes = state.notes.map((n) => (n.id === id ? { ...n, done: !!body.done } : n))
    publishNotes()
    return json(res, m === 'DELETE' ? 204 : 200, m === 'DELETE' ? undefined : state.notes.find((n) => n.id === id))
  }
  if (p === '/api/events' && m === 'GET') return json(res, 200, state.events)
  if (p === '/api/events' && m === 'POST') {
    const ev = {
      id: state.nextId++, title: String(body.title || '').trim(), time: body.time || '09:00', date: body.date || null,
      repeat: body.repeat || null, weekday: body.weekday || null,
    }
    ev.when = ev.repeat === 'weekly' ? `${(ev.weekday || 'mon').slice(0, 3).replace(/^./, (c) => c.toUpperCase())} ${ev.time}` : ev.date ? `${ev.date} ${ev.time}` : ev.time
    state.events.push(ev)
    publishCalendar()
    return json(res, 201, ev)
  }
  if (p.startsWith('/api/events/') && m === 'DELETE') {
    state.events = state.events.filter((e) => e.id !== Number(p.split('/').pop()))
    publishCalendar()
    return json(res, 204)
  }
  if (p === '/api/layout' && m === 'GET') return json(res, 200, { user_id: 0, widgets: state.layout })
  if (p === '/api/layout' && m === 'PUT') {
    for (const [name, rect] of Object.entries(body.widgets || {})) state.layout[name] = { ...(state.layout[name] || {}), ...rect }
    broadcast({ type: 'layout', user_id: 0, widgets: state.layout })
    return json(res, 200, { user_id: 0, widgets: state.layout })
  }
  if (p === '/api/layout/reset' && m === 'POST') {
    state.layout = {}
    broadcast({ type: 'layout', user_id: 0, widgets: {} })
    return json(res, 200, { user_id: 0, widgets: {} })
  }
  if (p === '/api/settings' && m === 'GET') return json(res, 200, state.settings)
  if (p === '/api/settings' && m === 'PUT') {
    Object.assign(state.settings, body)
    broadcast({ type: 'settings', settings: state.settings })
    return json(res, 200, state.settings)
  }
  if (p === '/api/users' && m === 'GET') return json(res, 200, state.users)
  if (p === '/api/users' && m === 'POST') {
    const u = { id: state.nextId++, name: String(body.name || '').trim(), face_count: 0, last_seen: null }
    state.users.push(u)
    return json(res, 201, u)
  }
  if (p === '/api/vision/snapshot.jpg' && m === 'GET') {
    if (!state.cameraOn) return json(res, 404, { detail: 'Camera is off' })
    res.writeHead(200, { 'Content-Type': 'image/png', 'Cache-Control': 'no-store' })
    return res.end(SNAPSHOT)
  }
  if (p === '/api/vision/state' && m === 'GET') {
    return json(res, 200, { camera: state.cameraOn, fps: 28.5, hands: state.cameraOn, faces: state.cameraOn, present: state.present, face_count: state.present ? 1 : 0, current_user_id: null, scores: {} })
  }
  const userMatch = p.match(/^\/api\/users\/(\d+)(?:\/(faces|facts|workouts)(?:\/(\d+))?)?$/)
  if (userMatch) {
    const uid = Number(userMatch[1])
    const sub = userMatch[2]
    const subId = userMatch[3] ? Number(userMatch[3]) : null
    const user = state.users.find((u) => u.id === uid)
    if (!user) return json(res, 404, { detail: 'No such user' })
    if (!sub) {
      if (m === 'GET') return json(res, 200, user)
      if (m === 'PATCH') { if (body.name) user.name = String(body.name); if (body.prefs) user.prefs = { ...(user.prefs || {}), ...body.prefs }; return json(res, 200, user) }
      if (m === 'DELETE') { state.users = state.users.filter((u) => u.id !== uid); return json(res, 204) }
    }
    if (sub === 'faces') {
      if (m === 'POST') {
        if (!state.cameraOn || url.searchParams.get('nocamera') === '1') return json(res, 409, { detail: 'Camera or face recognition is not running' })
        return json(res, 202, startEnrol(uid, Math.max(1, Math.min(15, Number(body.samples) || 5))))
      }
      if (m === 'GET') return json(res, 200, { user_id: uid, face_count: user.face_count || 0, enrolment: state.enrol && state.enrol.user_id === uid ? state.enrol : null })
      if (m === 'DELETE') { user.face_count = 0; state.enrol = null; return json(res, 200, { ok: true, face_count: 0 }) }
    }
    if (sub === 'facts') {
      const list = (state.facts[uid] = state.facts[uid] || [])
      if (m === 'GET') return json(res, 200, list)
      if (m === 'POST') { const f = { id: state.nextId++, fact: String(body.fact || '').trim(), created_at: new Date().toISOString() }; list.unshift(f); return json(res, 201, f) }
      if (m === 'DELETE' && subId) { state.facts[uid] = list.filter((f) => f.id !== subId); return json(res, 200, { ok: true }) }
    }
    if (sub === 'workouts' && m === 'GET') return json(res, 200, state.workouts[uid] || [])
  }
  if (p === '/api/fitness' && m === 'GET') return json(res, 200, fitnessPayload())
  if (p === '/api/fitness/start' && m === 'POST') { const r = startWorkout(body.exercise, body.target); return r ? json(res, 200, r) : json(res, 400, { detail: `unknown exercise ${body.exercise}` }) }
  if (p === '/api/fitness/stop' && m === 'POST') return json(res, 200, stopWorkout())
  if (p === '/api/fitness/history' && m === 'GET') return json(res, 200, state.workouts[0] || [])
  // ---- music
  if (p === '/api/music' && m === 'GET') return json(res, 200, musicPayload())
  if (p === '/api/music/library' && m === 'GET') return json(res, 200, LIBRARY)
  if (p === '/api/music/play' && m === 'POST') return json(res, 200, musicPlay(body.query, body.source))
  if (p === '/api/music/volume' && m === 'PUT') return json(res, 200, musicSimple('volume', body.volume))
  if (p === '/api/music/spotify/auth' && m === 'GET') {
    return json(res, 200, {
      configured: state.spotify.configured, connected: state.spotify.connected,
      url: state.spotify.configured && !state.spotify.connected ? 'https://accounts.spotify.com/authorize?client_id=mock' : null,
      redirect_uri: `http://127.0.0.1:8765/api/music/spotify/callback`,
    })
  }
  if (p === '/api/music/spotify/code' && m === 'POST') { state.spotify.connected = true; publishMusic(); return json(res, 200, { connected: true }) }
  if (p === '/api/music/spotify' && m === 'DELETE') { state.spotify.connected = false; publishMusic(); return json(res, 200, { connected: false }) }
  if (p.startsWith('/api/music/') && m === 'POST') return json(res, 200, musicSimple(p.split('/').pop()))
  // ---- alarms + timers
  if (p === '/api/alarms' && m === 'GET') return json(res, 200, alarmsPayload())
  if (p === '/api/alarms' && m === 'POST') {
    const a = { id: state.nextId++, time: String(body.time || '07:00'), label: body.label || null, days: Array.isArray(body.days) && body.days.length ? body.days : null, enabled: true, user_id: 0 }
    state.alarms.push(a)
    publishAlarms()
    return json(res, 201, { ...a, next_fire: nextFire(a) })
  }
  if (p === '/api/alarms/dismiss' && m === 'POST') return json(res, 200, { dismissed: !!dismiss() })
  if (p === '/api/alarms/snooze' && m === 'POST') { const r = snooze(body.minutes); return r ? json(res, 200, r) : json(res, 409, { detail: 'Nothing is ringing' }) }
  if (p.startsWith('/api/alarms/') && (m === 'PATCH' || m === 'DELETE')) {
    const id = Number(p.split('/').pop())
    if (m === 'DELETE') { state.alarms = state.alarms.filter((a) => a.id !== id); publishAlarms(); return json(res, 200, { ok: true }) }
    state.alarms = state.alarms.map((a) => (a.id === id ? { ...a, ...body } : a))
    publishAlarms()
    const a = state.alarms.find((x) => x.id === id)
    return a ? json(res, 200, { ...a, next_fire: nextFire(a) }) : json(res, 404, { detail: 'No such alarm' })
  }
  if (p === '/api/timers' && m === 'POST') {
    const seconds = Math.max(1, Number(body.seconds) || 60)
    const t = { id: state.nextId++, label: body.label || '', duration: seconds, ends_at: now() + seconds, ends_at_iso: localIso(new Date(Date.now() + seconds * 1000)) }
    state.timers.push(t)
    publishAlarms()
    return json(res, 201, { ...t, remaining: seconds })
  }
  if (p.startsWith('/api/timers/') && m === 'DELETE') { state.timers = state.timers.filter((t) => t.id !== Number(p.split('/').pop())); publishAlarms(); return json(res, 200, { ok: true }) }
  if (p === '/api/say' && m === 'POST') {
    runVoiceCycle(String(body.text || ''))
    return json(res, 202, { queued: true })
  }
  return json(res, 404, { detail: 'Not found' })
}

async function handleMock(req, res, url) {
  const p = url.pathname
  if (p === '/__mock/state') {
    return json(res, 200, {
      layoutSaves: state.layoutSaves, lastLayoutSave: state.lastLayoutSave, layout: state.layout,
      devices: state.devices.length, notes: state.notes.length, clients: wss.clients.size,
      commands: state.commands, music: musicPayload(), alarms: { count: state.alarms.length, timers: state.timers.length, ringing: !!state.ringing },
      fitness: fitnessPayload(), enrol: state.enrol, users: state.users, present: state.present, camera: state.cameraOn,
    })
  }
  if (p === '/__mock/auto' && req.method === 'POST') {
    Object.assign(state.auto, await readBody(req))
    return json(res, 200, state.auto)
  }
  if (p === '/__mock/drag' && req.method === 'POST') {
    const body = await readBody(req)
    await runDrag(body.widget || 'notes', body.dx ?? -0.25, body.dy ?? 0.1)
    return json(res, 200, { ok: true })
  }
  if (p === '/__mock/voice' && req.method === 'POST') {
    const body = await readBody(req)
    runVoiceCycle(body.text || "what's the weather like today", body.lang)
    return json(res, 200, { ok: true })
  }
  if (p === '/__mock/identity' && req.method === 'POST') {
    const body = await readBody(req)
    broadcastEvent('vision.identity', { user_id: 1, name: body.name || 'Hidayat', confidence: 0.91 })
    return json(res, 200, { ok: true })
  }
  if (p === '/__mock/gesture' && req.method === 'POST') {
    broadcastEvent('vision.gesture', await readBody(req))
    return json(res, 200, { ok: true })
  }
  if (p === '/__mock/cursor' && req.method === 'POST') {
    const b = await readBody(req)
    if (b.pause !== undefined) cursorPaused = !!b.pause
    if (b.x != null) broadcastEvent('vision.cursor', { x: b.x, y: b.y })
    return json(res, 200, { ok: true })
  }
  if (p === '/__mock/ring' && req.method === 'POST') {
    const b = await readBody(req)
    ring(b.kind || 'timer', b.id || 99, b.label ?? 'Tea', b.time || (b.kind === 'alarm' ? '07:00' : null))
    return json(res, 200, { ok: true })
  }
  if (p === '/__mock/timer' && req.method === 'POST') {
    const b = await readBody(req)
    const seconds = Number(b.seconds) || 25
    if (state.timers[0]) { state.timers[0].ends_at = now() + seconds; state.timers[0].duration = seconds }
    else state.timers.push({ id: 1, label: 'Tea', duration: seconds, ends_at: now() + seconds, ends_at_iso: '' })
    publishAlarms()
    return json(res, 200, { ok: true })
  }
  if (p === '/__mock/presence' && req.method === 'POST') {
    const b = await readBody(req)
    const present = url.searchParams.get('present') != null ? url.searchParams.get('present') === '1' : !!b.present
    state.present = present
    broadcastEvent('vision.presence', { present, faces: present ? 1 : 0 }, { retain: true })
    return json(res, 200, { present })
  }
  if (p === '/__mock/camera' && req.method === 'POST') {
    const b = await readBody(req)
    state.cameraOn = b.on !== false
    retained['system.status'] = { ...retained['system.status'], camera: state.cameraOn }
    broadcastEvent('system.status', retained['system.status'], { retain: true })
    return json(res, 200, { camera: state.cameraOn })
  }
  if (p === '/__mock/posture' && req.method === 'POST') {
    const b = await readBody(req)
    setPosture(Number(b.score ?? 52))
    return json(res, 200, { ok: true })
  }
  if (p === '/__mock/command' && req.method === 'POST') {
    broadcastEvent('ui.command', await readBody(req))
    return json(res, 200, { ok: true })
  }
  return json(res, 404, { detail: 'Not found' })
}

function serveStatic(req, res, url) {
  let file = path.join(STATIC, decodeURIComponent(url.pathname))
  if (!file.startsWith(STATIC)) return json(res, 403, {})
  if (!fs.existsSync(file) || fs.statSync(file).isDirectory()) file = path.join(STATIC, 'index.html')
  if (!fs.existsSync(file)) return json(res, 500, { detail: 'UI not built. Run: npm run build' })
  res.writeHead(200, { 'Content-Type': MIME[path.extname(file)] || 'application/octet-stream', 'Cache-Control': 'no-store' })
  fs.createReadStream(file).pipe(res)
}

const server = http.createServer(async (req, res) => {
  const url = new URL(req.url, `http://${req.headers.host}`)
  try {
    if (url.pathname.startsWith('/api/')) return await handleApi(req, res, url)
    if (url.pathname.startsWith('/__mock/')) return await handleMock(req, res, url)
    return serveStatic(req, res, url)
  } catch (err) {
    console.error(err)
    json(res, 500, { detail: String(err) })
  }
})

// ----------------------------------------------------------------------------- websocket
const wss = new WebSocketServer({ server, path: '/ws' })
const clients = new Map() // ws -> { role, topics }

function send(ws, msg) {
  if (ws.readyState === ws.OPEN) ws.send(JSON.stringify(msg))
}
function broadcast(msg, { exclude } = {}) {
  for (const ws of wss.clients) if (ws !== exclude) send(ws, msg)
}
function matches(patterns, topic) {
  if (!patterns) return true
  return patterns.some((p) => new RegExp('^' + p.replace(/[.+^${}()|[\]\\]/g, '\\$&').replace(/\*/g, '.*') + '$').test(topic))
}
function broadcastEvent(topic, data, { retain = false } = {}) {
  if (retain) retained[topic] = data
  const ts = now()
  for (const [ws, info] of clients) if (matches(info.topics, topic)) send(ws, { type: 'event', topic, data, ts })
}
function publishNotes() { broadcastEvent('data.notes', { notes: state.notes }, { retain: true }) }
function publishCalendar() { broadcastEvent('data.calendar', { events: state.events, updated_at: new Date().toISOString() }, { retain: true }) }

wss.on('connection', (ws, req) => {
  const url = new URL(req.url, `http://${req.headers.host}`)
  const role = url.searchParams.get('role') === 'companion' ? 'companion' : 'kiosk'
  clients.set(ws, { role, topics: null })
  send(ws, {
    type: 'hello', role, server_time: now(), config: publicConfig, layout: state.layout,
    settings: state.settings, pairing: { paired_devices: state.devices.length },
  })
  send(ws, { type: 'snapshot', retained })
  if (role === 'kiosk') setTimeout(() => { if (state.auto.identity) broadcastEvent('vision.identity', { user_id: 1, name: 'Hidayat', confidence: 0.93 }) }, 5000)
  if (role === 'kiosk') setTimeout(() => { if (state.auto.posture && !state.fitness.active) { setPosture(52); setTimeout(() => { if (state.auto.posture) setPosture(88) }, 25000) } }, 12000)

  ws.on('message', (raw) => {
    let msg
    try { msg = JSON.parse(raw.toString()) } catch { return }
    switch (msg.type) {
      case 'subscribe':
        clients.get(ws).topics = Array.isArray(msg.topics) && msg.topics.length ? msg.topics : null
        break
      case 'ping':
        send(ws, { type: 'pong' })
        break
      case 'layout.save': {
        const { widget, x, y, w, h, visible = true } = msg
        state.layout[widget] = { x, y, w, h, visible }
        state.layoutSaves++
        state.lastLayoutSave = { widget, x, y, w, h, visible, at: now() }
        console.log(`layout.save ${widget} → (${x.toFixed(3)}, ${y.toFixed(3)})`)
        broadcast({ type: 'layout', user_id: 0, widgets: state.layout }, { exclude: ws })
        break
      }
      case 'command':
        state.commands.push(msg.action)
        if (msg.action === 'set_theme' && msg.theme) {
          state.settings.theme = msg.theme
          broadcast({ type: 'settings', settings: state.settings })
        } else {
          handleCommand(msg)
          broadcastEvent('ui.command', msg)
        }
        break
      case 'say':
        runVoiceCycle(String(msg.text || ''))
        break
      default:
        break
    }
  })
  ws.on('close', () => clients.delete(ws))
})

// ----------------------------------------------------------------------------- simulation
const sleep = (ms) => new Promise((r) => setTimeout(r, ms))
let cursorPaused = false
let dragBusy = false
let t0 = Date.now()

setInterval(() => {
  if (cursorPaused || !wss.clients.size) return
  const t = (Date.now() - t0) / 1000
  const x = 0.5 + 0.22 * Math.cos(t / 2.2)
  const y = 0.52 + 0.18 * Math.sin(t / 1.7)
  broadcastEvent('vision.cursor', { x, y })
}, 33)

async function runDrag(widget = 'notes', dx = -0.25, dy = 0.1) {
  const defaults = {
    clock: { x: 0.04, y: 0.05, w: 0.3, h: 0.2 }, weather: { x: 0.68, y: 0.05, w: 0.28, h: 0.2 },
    motivation: { x: 0.3, y: 0.1, w: 0.4, h: 0.07 }, calendar: { x: 0.04, y: 0.31, w: 0.28, h: 0.3 },
    notes: { x: 0.68, y: 0.31, w: 0.28, h: 0.3 }, news: { x: 0.04, y: 0.8, w: 0.36, h: 0.15 },
  }
  if (dragBusy) return
  dragBusy = true
  const r = state.layout[widget] || defaults[widget] || defaults.notes
  const sx = r.x + r.w / 2
  const sy = r.y + r.h / 2
  cursorPaused = true
  // glide the cursor to the widget first
  for (let i = 1; i <= 15; i++) {
    const k = i / 15
    broadcastEvent('vision.cursor', { x: 0.5 + (sx - 0.5) * k, y: 0.52 + (sy - 0.52) * k })
    await sleep(33)
  }
  broadcastEvent('vision.gesture', { type: 'pinch_start', x: sx, y: sy })
  await sleep(250)
  broadcastEvent('vision.gesture', { type: 'drag_start', x: sx, y: sy, dx: 0, dy: 0 })
  const steps = 30
  for (let i = 1; i <= steps; i++) {
    const k = i / steps
    const e = 1 - Math.pow(1 - k, 3)
    const x = sx + dx * e
    const y = sy + dy * e
    broadcastEvent('vision.cursor', { x, y })
    broadcastEvent('vision.gesture', { type: 'drag_move', x, y, dx: x - sx, dy: y - sy })
    await sleep(40)
  }
  broadcastEvent('vision.gesture', { type: 'drag_end', x: sx + dx, y: sy + dy })
  await sleep(300)
  cursorPaused = false
  dragBusy = false
}

let voiceBusy = false
const REPLIES = [
  { q: "what's the weather like today", a: 'It is 24 degrees and partly cloudy in Islamabad. A light jacket should do.', lang: 'en' },
  { q: 'آج موسم کیسا ہے', a: 'اسلام آباد میں آج چوبیس ڈگری ہے اور ہلکے بادل ہیں۔ دن اچھا رہے گا۔', lang: 'ur' },
  { q: 'what is on my calendar', a: 'You have three things today: standup at ten, lunch with Sara at one thirty, and the investor call at five.', lang: 'en' },
]
let replyIndex = 0
async function runVoiceCycle(text, lang) {
  if (voiceBusy) return
  voiceBusy = true
  const preset = text ? null : REPLIES[replyIndex++ % REPLIES.length]
  const q = text || preset.q
  const l = lang || preset?.lang || (/[\u0600-\u06FF]/.test(q) ? 'ur' : 'en')
  const a = preset ? preset.a : l === 'ur' ? 'جی، میں نے سن لیا۔ ابھی کرتا ہوں۔' : `Sure. You said: ${q}.`
  broadcastEvent('voice.state', { state: 'listening', lang: l }, { retain: true })
  await sleep(1800)
  broadcastEvent('voice.transcript', { text: q, lang: l, final: true })
  broadcastEvent('voice.state', { state: 'thinking', lang: l }, { retain: true })
  // the model "types" the answer before the final reply lands
  const words = a.split(' ')
  for (let i = 1; i <= 4; i++) {
    await sleep(350)
    broadcastEvent('assistant.partial', { text: words.slice(0, Math.ceil((words.length * i) / 5)).join(' ') })
  }
  broadcastEvent('voice.state', { state: 'speaking', lang: l }, { retain: true })
  broadcastEvent('assistant.reply', { user_text: q, text: a, display: a, lang: l })
  await sleep(4000)
  broadcastEvent('voice.state', { state: 'idle' }, { retain: true })
  voiceBusy = false
}

// music progress, timers ringing, auto-dismiss after 20 s (mirrors the engine's ring timeout)
setInterval(() => {
  const m = state.music
  if (m.state === 'playing' && m.index >= 0) {
    m.position += 1
    const t = m.queue[m.index]
    if (t && m.position >= t.duration) {
      if (m.index + 1 < m.queue.length) { m.index++; m.position = 0 } else { m.state = 'stopped'; m.index = -1; m.position = 0 }
      publishMusic()
    } else if (m.position % 5 === 0) publishMusic()
  }
  if (state.ringing) {
    if (now() - state.ringing.since > 20) dismiss()
  } else {
    const t = now()
    const due = state.timers.find((x) => x.ends_at <= t)
    if (due) { state.timers = state.timers.filter((x) => x !== due); ring('timer', due.id, due.label, null) }
  }
}, 1000)

setInterval(() => { if (wss.clients.size && state.auto.drag) void runDrag('notes', -0.25, 0.1) }, 15000)
setInterval(() => { if (wss.clients.size && state.auto.voice) void runVoiceCycle() }, 20000)

server.listen(PORT, HOST, () => {
  console.log(`Mock mirror engine on http://${HOST}:${PORT}  (kiosk: /?kiosk=1, companion: /app, pair code ${state.pairCode.code})`)
  console.log(`Serving ${STATIC}`)
})
