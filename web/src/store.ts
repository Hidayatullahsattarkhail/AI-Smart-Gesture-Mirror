import { create } from 'zustand'
import { MirrorSocket } from './lib/ws'
import type {
  CalendarData,
  AlarmsData,
  EnrolmentStatus,
  FitnessState,
  IdentityData,
  PartialData,
  PoseData,
  PresenceData,
  Layout,
  MusicData,
  NewsData,
  NotesData,
  PublicConfig,
  ReplyData,
  Role,
  ServerMsg,
  Settings,
  SystemStatus,
  TranscriptData,
  UICommand,
  VoiceStateData,
  WeatherData,
  WidgetRect,
} from './lib/types'
import { clampRect, mergedLayout, uid } from './lib/utils'

export type Connection = 'connecting' | 'open' | 'closed'

export interface Toast {
  id: number
  text: string
}

interface MirrorState {
  socket: MirrorSocket | null
  connection: Connection
  role: Role | null
  config: PublicConfig | null
  settings: Settings
  layout: Layout
  pairedDevices: number | null
  showPairing: boolean
  pairingForced: boolean

  weather?: WeatherData
  news?: NewsData
  calendar?: CalendarData
  notes?: NotesData
  music?: MusicData
  musicAt: number
  alarms?: AlarmsData
  alarmsAt: number
  systemStatus?: SystemStatus

  voice: VoiceStateData
  transcript?: TranscriptData
  reply?: ReplyData & { at: number }
  identity?: { name: string; at: number }
  presence?: PresenceData & { at: number }
  /** Last moment anything happened in front of the mirror (cursor, voice, alarms…). Drives dimming. */
  activityAt: number
  fitness?: FitnessState
  fitnessAt: number
  fitnessOverlayForced: boolean
  pose?: { landmarks: PoseData['landmarks']; at: number }
  partial?: { text: string; at: number }
  postureAlertAt: number
  toasts: Toast[]
  focus?: { widget: string; at: number }
  dragging: string | null
  newsIndex: number
  newsChangedAt: number
  dataVersion: number

  // actions
  connect: (role: Role, token?: string) => void
  disconnect: () => void
  send: (obj: Record<string, unknown>) => boolean
  applyMessage: (msg: ServerMsg) => void
  applyEvent: (topic: string, data: unknown) => void
  setWidgetRect: (widget: string, rect: Partial<WidgetRect>) => void
  saveWidgetRect: (widget: string, rect?: Partial<WidgetRect>) => void
  setDragging: (widget: string | null) => void
  setTheme: (theme: string) => void
  addToast: (text: string) => void
  dismissToast: (id: number) => void
  advanceNews: (delta: number) => void
  setShowPairing: (show: boolean, forced?: boolean) => void
  command: (action: string, extra?: Record<string, unknown>) => void
  markActivity: () => void
}

export const useMirror = create<MirrorState>((set, get) => ({
  socket: null,
  connection: 'closed',
  role: null,
  config: null,
  settings: {},
  layout: mergedLayout(undefined),
  pairedDevices: null,
  showPairing: false,
  pairingForced: false,
  voice: { state: 'idle' },
  musicAt: 0,
  alarmsAt: 0,
  activityAt: Date.now(),
  fitnessAt: 0,
  fitnessOverlayForced: false,
  postureAlertAt: 0,
  toasts: [],
  dragging: null,
  newsIndex: 0,
  newsChangedAt: Date.now(),
  dataVersion: 0,

  connect: (role, token) => {
    get().socket?.close()
    const socket = new MirrorSocket(role, token)
    socket.onStatus((connection) => set({ connection }))
    socket.onMessage((msg) => get().applyMessage(msg))
    socket.connect()
    set({ socket, role, connection: 'connecting' })
  },

  disconnect: () => {
    get().socket?.close()
    set({ socket: null, connection: 'closed' })
  },

  send: (obj) => get().socket?.send(obj) ?? false,

  applyMessage: (msg) => {
    switch (msg.type) {
      case 'hello': {
        const settings = { ...msg.settings }
        set({
          config: msg.config,
          settings,
          layout: mergedLayout(msg.layout),
          pairedDevices: msg.pairing?.paired_devices ?? null,
          showPairing: get().pairingForced || (msg.pairing?.paired_devices ?? 1) === 0,
        })
        break
      }
      case 'snapshot':
        for (const [topic, data] of Object.entries(msg.retained ?? {})) get().applyEvent(topic, data)
        break
      case 'event':
        get().applyEvent(msg.topic, msg.data)
        break
      case 'layout':
        set({ layout: mergedLayout({ ...get().layout, ...msg.widgets }) })
        break
      case 'settings':
        set({ settings: { ...get().settings, ...msg.settings } })
        break
      case 'pairing': {
        const paired = msg.paired_devices
        set({ pairedDevices: paired, showPairing: get().pairingForced || paired === 0 })
        break
      }
      case 'error':
        get().addToast(msg.message)
        break
      default:
        break
    }
  },

  applyEvent: (topic, data) => {
    const d = data as never
    switch (topic) {
      case 'data.weather':
        set({ weather: d as WeatherData, dataVersion: get().dataVersion + 1 })
        break
      case 'data.news':
        set({ news: d as NewsData, dataVersion: get().dataVersion + 1 })
        break
      case 'data.calendar':
        set({ calendar: d as CalendarData, dataVersion: get().dataVersion + 1 })
        break
      case 'data.notes':
        set({ notes: d as NotesData, dataVersion: get().dataVersion + 1 })
        break
      case 'data.music':
        set({ music: d as MusicData, musicAt: Date.now() })
        break
      case 'data.alarms':
        set({ alarms: d as AlarmsData, alarmsAt: Date.now(), dataVersion: get().dataVersion + 1 })
        break
      case 'alarm.ring': {
        const ringing = d as AlarmsData['ringing']
        const current = get().alarms ?? { alarms: [], timers: [], ringing: null }
        set({ alarms: { ...current, ringing }, alarmsAt: Date.now(), activityAt: Date.now() })
        break
      }
      case 'vision.presence': {
        const p = d as PresenceData
        set({ presence: { ...p, at: Date.now() }, ...(p.present ? { activityAt: Date.now() } : {}) })
        break
      }
      case 'vision.pose': {
        const p = d as PoseData
        if (Array.isArray(p?.landmarks)) set({ pose: { landmarks: p.landmarks, at: Date.now() } })
        break
      }
      case 'fitness.state': {
        const f = d as FitnessState
        const wasActive = get().fitness?.active ?? false
        set({
          fitness: f,
          fitnessAt: Date.now(),
          fitnessOverlayForced: f.active ? get().fitnessOverlayForced : false,
          activityAt: f.active ? Date.now() : get().activityAt,
        })
        if (f.active && !wasActive) set({ pose: undefined })
        break
      }
      case 'fitness.posture_alert':
        set({ postureAlertAt: Date.now() })
        break
      case 'assistant.partial': {
        const p = d as PartialData
        if (p && typeof p.text === 'string') set({ partial: { text: p.text, at: Date.now() }, activityAt: Date.now() })
        break
      }
      case 'vision.enrolment': {
        const e = d as EnrolmentStatus
        if (e && e.done && !e.error) {
          const say = (name?: string) => get().addToast(name ? `Face saved for ${name}` : 'Face saved')
          fetch('/api/users')
            .then((r) => (r.ok ? r.json() : []))
            .then((list: unknown) => {
              const users = Array.isArray(list) ? (list as { id: number; name: string }[]) : []
              say(users.find((u) => u.id === e.user_id)?.name)
            })
            .catch(() => say())
        }
        break
      }
      case 'alarm.dismissed':
      case 'alarm.snoozed': {
        const current = get().alarms
        if (current?.ringing) set({ alarms: { ...current, ringing: null }, alarmsAt: Date.now() })
        break
      }
      case 'system.status':
        set({ systemStatus: d as SystemStatus })
        break
      case 'voice.state': {
        const v = d as VoiceStateData
        const prev = get().voice
        set({ voice: v, ...(v.state !== prev.state ? { activityAt: Date.now() } : {}) })
        break
      }
      case 'voice.transcript':
        set({ transcript: d as TranscriptData })
        break
      case 'assistant.reply': {
        const reply = d as ReplyData
        set({
          reply: { ...reply, at: Date.now() },
          transcript: reply.user_text ? { text: reply.user_text, final: true } : get().transcript,
          partial: undefined,
          activityAt: Date.now(),
        })
        break
      }
      case 'vision.identity': {
        const id = d as IdentityData
        if (id && id.user_id != null && id.name) set({ identity: { name: id.name, at: Date.now() } })
        break
      }
      case 'ui.command': {
        const cmd = d as UICommand
        const { layout } = get()
        switch (cmd.action) {
          case 'toast':
            if (cmd.text) get().addToast(cmd.text)
            break
          case 'focus_widget':
            if (cmd.widget === 'fitness') set({ fitnessOverlayForced: true, activityAt: Date.now() })
            else if (cmd.widget) set({ focus: { widget: cmd.widget, at: Date.now() } })
            break
          case 'show_widget':
          case 'hide_widget':
            if (cmd.widget && layout[cmd.widget]) {
              set({
                layout: {
                  ...layout,
                  [cmd.widget]: { ...layout[cmd.widget], visible: cmd.action === 'show_widget' },
                },
              })
            }
            break
          case 'set_theme':
            if (cmd.theme) get().setTheme(cmd.theme)
            break
          case 'show_overlay':
            if (cmd.overlay === 'fitness') set({ fitnessOverlayForced: true, activityAt: Date.now() })
            break
          case 'hide_overlay':
            if (cmd.overlay === 'fitness') set({ fitnessOverlayForced: false })
            break
          case 'show_pairing':
            get().setShowPairing(true, true)
            break
          case 'hide_pairing':
            get().setShowPairing(false, false)
            break
          default:
            break
        }
        break
      }
      default:
        break
    }
  },

  setWidgetRect: (widget, rect) => {
    const { layout } = get()
    const current = layout[widget] ?? { x: 0.4, y: 0.4, w: 0.2, h: 0.2, visible: true }
    set({ layout: { ...layout, [widget]: clampRect({ ...current, ...rect }) } })
  },

  saveWidgetRect: (widget, rect) => {
    if (rect) get().setWidgetRect(widget, rect)
    const r = get().layout[widget]
    if (!r) return
    get().send({ type: 'layout.save', widget, x: r.x, y: r.y, w: r.w, h: r.h, visible: r.visible })
  },

  setDragging: (widget) => set({ dragging: widget }),

  setTheme: (theme) => set({ settings: { ...get().settings, theme } }),

  addToast: (text) => {
    const id = uid()
    set({ toasts: [...get().toasts, { id, text }] })
    window.setTimeout(() => get().dismissToast(id), 4000)
  },

  dismissToast: (id) => set({ toasts: get().toasts.filter((t) => t.id !== id) }),

  advanceNews: (delta) => set({ newsIndex: get().newsIndex + delta, newsChangedAt: Date.now() }),

  setShowPairing: (show, forced = false) => set({ showPairing: show, pairingForced: forced && show }),

  command: (action, extra = {}) => {
    get().send({ type: 'command', action, ...extra })
  },

  markActivity: () => {
    if (Date.now() - get().activityAt > 1000) set({ activityAt: Date.now() })
  },
}))

export const selectTheme = (s: MirrorState): string => s.settings.theme || s.config?.ui.theme || 'aurora'
export const selectLanguage = (s: MirrorState): string => s.settings.language || s.config?.language || 'auto'
