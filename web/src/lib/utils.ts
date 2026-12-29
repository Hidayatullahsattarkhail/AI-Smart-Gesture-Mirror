import type { Layout, WidgetRect } from './types'

export const clamp = (v: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, v))

/** Default positions (fractions of the viewport). Mirrors mirror/server/app.py DEFAULT_LAYOUT. */
export const DEFAULT_LAYOUT: Layout = {
  clock: { x: 0.04, y: 0.05, w: 0.3, h: 0.2, visible: true },
  motivation: { x: 0.3, y: 0.04, w: 0.4, h: 0.08, visible: true },
  weather: { x: 0.7, y: 0.05, w: 0.26, h: 0.2, visible: true },
  calendar: { x: 0.7, y: 0.29, w: 0.26, h: 0.26, visible: true },
  notes: { x: 0.7, y: 0.58, w: 0.26, h: 0.22, visible: true },
  news: { x: 0.04, y: 0.78, w: 0.36, h: 0.16, visible: true },
  music: { x: 0.04, y: 0.3, w: 0.3, h: 0.17, visible: true },
  alarms: { x: 0.04, y: 0.52, w: 0.3, h: 0.2, visible: true },
}

export function mergedLayout(server: Layout | undefined): Layout {
  const out: Layout = {}
  for (const name of Object.keys(DEFAULT_LAYOUT)) out[name] = { ...DEFAULT_LAYOUT[name] }
  if (server) {
    for (const [name, rect] of Object.entries(server)) {
      out[name] = { ...(out[name] ?? { x: 0.4, y: 0.4, w: 0.2, h: 0.2, visible: true }), ...rect }
    }
  }
  return out
}

export function clampRect(rect: WidgetRect): WidgetRect {
  const w = clamp(rect.w, 0.05, 1)
  const h = clamp(rect.h, 0.04, 1)
  return { ...rect, w, h, x: clamp(rect.x, 0, 1 - w), y: clamp(rect.y, 0, 1 - h) }
}

export function greetingFor(date: Date, lang?: string): string {
  const h = date.getHours()
  if (lang === 'ur') {
    if (h < 12) return 'صبح بخیر'
    if (h < 17) return 'السلام علیکم'
    return 'شام بخیر'
  }
  if (h < 5) return 'Good night'
  if (h < 12) return 'Good morning'
  if (h < 17) return 'Good afternoon'
  if (h < 22) return 'Good evening'
  return 'Good night'
}

export function formatTime(d: Date, h24: boolean): { time: string; suffix: string } {
  const hh = d.getHours()
  const mm = d.getMinutes().toString().padStart(2, '0')
  if (h24) return { time: `${hh.toString().padStart(2, '0')}:${mm}`, suffix: '' }
  const h12 = hh % 12 === 0 ? 12 : hh % 12
  return { time: `${h12}:${mm}`, suffix: hh < 12 ? 'AM' : 'PM' }
}

/** "07:05" → { time: "7:05", suffix: "AM" } (or 24 h). */
export function formatClock(hhmm: string, h24: boolean): { time: string; suffix: string } {
  const [h, m] = hhmm.split(':').map((x) => Number(x))
  if (Number.isNaN(h) || Number.isNaN(m)) return { time: hhmm, suffix: '' }
  const d = new Date(2000, 0, 1, h, m)
  return formatTime(d, h24)
}

export function formatDate(d: Date): string {
  return d.toLocaleDateString(undefined, { weekday: 'long', month: 'long', day: 'numeric' })
}

export function isUrdu(text: string | undefined): boolean {
  return !!text && /[\u0600-\u06FF\u0750-\u077F]/.test(text)
}

// ------------------------------------------------------------------ alarms / timers
export const DAY_CODES = ['mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun']
export const DAY_LABELS: Record<string, string> = {
  mon: 'Mon', tue: 'Tue', wed: 'Wed', thu: 'Thu', fri: 'Fri', sat: 'Sat', sun: 'Sun',
}

export function describeDays(days?: string[] | null): string {
  if (!days || days.length === 0) return 'Once'
  if (days.length === 7) return 'Every day'
  const key = DAY_CODES.filter((d) => days.includes(d)).join(',')
  if (key === 'mon,tue,wed,thu,fri') return 'Weekdays'
  if (key === 'sat,sun') return 'Weekends'
  return DAY_CODES.filter((d) => days.includes(d)).map((d) => DAY_LABELS[d]).join(', ')
}

/** Seconds → "4:05" or "1:02:09". */
export function formatCountdown(seconds: number): string {
  const s = Math.max(0, Math.round(seconds))
  const h = Math.floor(s / 3600)
  const m = Math.floor((s % 3600) / 60)
  const sec = s % 60
  const pad = (n: number) => n.toString().padStart(2, '0')
  return h ? `${h}:${pad(m)}:${pad(sec)}` : `${m}:${pad(sec)}`
}

/** Seconds → "5 min", "1 h 30 min", "45 s". */
export function formatDuration(seconds: number): string {
  const s = Math.max(0, Math.round(seconds))
  if (s < 60) return `${s} s`
  const h = Math.floor(s / 3600)
  const m = Math.round((s % 3600) / 60)
  if (h && m) return `${h} h ${m} min`
  if (h) return `${h} h`
  return `${m} min`
}

/** Human relative label for an ISO timestamp: "in 25 min", "in 6 h", "Tomorrow", "Mon". */
export function relativeTo(iso: string | null | undefined, now: Date = new Date()): string {
  if (!iso) return ''
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return ''
  const diffMin = Math.round((d.getTime() - now.getTime()) / 60000)
  if (diffMin <= 0) return 'now'
  if (diffMin < 60) return `in ${diffMin} min`
  const sameDay = d.toDateString() === now.toDateString()
  if (sameDay) return `in ${Math.round(diffMin / 60)} h`
  const tomorrow = new Date(now)
  tomorrow.setDate(now.getDate() + 1)
  if (d.toDateString() === tomorrow.toDateString()) return 'Tomorrow'
  return d.toLocaleDateString(undefined, { weekday: 'short' })
}

export const MOTIVATION_LINES = [
  'Today is yours. Make it count.',
  'Small steps every day add up to big change.',
  'You are capable of more than you know.',
  'Breathe. You have got this.',
  'Progress, not perfection.',
  'Stand tall. The world needs your light.',
  'Every morning is a fresh page.',
  'Be the energy you want to attract.',
  'Focus on what you can control.',
  'Kindness looks good on you.',
  'Your future self is watching. Make them proud.',
  'Do one thing today that scares you a little.',
  'Rest is part of the work.',
  'You have survived every hard day so far.',
  'Smile. It changes the room.',
]

export function uid(): number {
  return Math.floor(Math.random() * 1e9)
}
