// Protocol types shared by the kiosk and the companion. Keep in sync with docs/ROADMAP.md.

export type WidgetName = 'clock' | 'weather' | 'news' | 'calendar' | 'notes' | 'motivation' | 'music' | 'alarms'
export const WIDGET_NAMES: WidgetName[] = ['clock', 'weather', 'news', 'calendar', 'notes', 'motivation', 'music', 'alarms']

export interface WidgetRect {
  x: number
  y: number
  w: number
  h: number
  visible: boolean
}
export type Layout = Record<string, WidgetRect>

export interface UIConfig {
  theme: string
  show_motivation: boolean
  clock_24h: boolean
  scale: number
  widgets: string[]
}

export interface Features {
  gestures: boolean
  voice: boolean
  faces: boolean
  fitness: boolean
  ai: boolean
  music?: boolean
  alarms?: boolean
}

export interface PublicConfig {
  app_name: string
  persona_name: string
  language: string
  languages: string[]
  ui: UIConfig
  features: Features
}

export interface Settings {
  theme?: string
  language?: string
  widgets?: string[]
}

export type Role = 'kiosk' | 'companion'

export interface HelloMsg {
  type: 'hello'
  role: Role
  server_time: number
  config: PublicConfig
  layout: Layout
  settings: Settings
  pairing: { paired_devices: number }
}
export interface SnapshotMsg {
  type: 'snapshot'
  retained: Record<string, unknown>
}
export interface EventMsg {
  type: 'event'
  topic: string
  data: unknown
  ts: number
}
export interface LayoutMsg {
  type: 'layout'
  user_id: number
  widgets: Layout
}
export interface SettingsMsg {
  type: 'settings'
  settings: Settings
}
export interface PairingMsg {
  type: 'pairing'
  paired_devices: number
}
export interface PongMsg {
  type: 'pong'
}
export interface ErrorMsg {
  type: 'error'
  message: string
}
export type ServerMsg = HelloMsg | SnapshotMsg | EventMsg | LayoutMsg | SettingsMsg | PairingMsg | PongMsg | ErrorMsg

// ------------------------------------------------------------------ event payloads
export interface CursorData {
  x: number
  y: number
}
export type GestureType = 'pinch_start' | 'click' | 'drag_start' | 'drag_move' | 'drag_end' | 'swipe'
export interface GestureData {
  type: GestureType
  x: number
  y: number
  dx?: number
  dy?: number
  direction?: 'left' | 'right' | 'up' | 'down'
}
export interface HandData {
  visible: boolean
}
export interface IdentityData {
  user_id: number | null
  name?: string | null
  confidence?: number
}
export interface PresenceData {
  present: boolean
  faces?: number
}
export interface PartialData {
  text: string
}
export interface PoseData {
  landmarks: [number, number, number][]
  ts: number
}
export interface PostureReading {
  score: number
  tilt?: number
  head_forward?: number
  slouch?: number
  tips: string[]
  tips_ur?: string[]
  ts?: number
}
export type ExerciseKind = 'reps' | 'hold' | 'jacks'
export interface ExerciseInfo {
  key: string
  name: string
  name_ur?: string
  kind: ExerciseKind
}
export interface FitnessState {
  active: boolean
  exercise: string | null
  exercise_name?: string | null
  exercise_name_ur?: string | null
  kind?: ExerciseKind | null
  reps: number
  hold_seconds: number
  target?: number | null
  stage: string
  angle?: number | null
  feedback?: string
  feedback_ur?: string
  elapsed: number
  posture?: PostureReading | null
  exercises: ExerciseInfo[]
  updated_at?: number
}
export interface EnrolmentStatus {
  active: boolean
  user_id: number
  collected: number
  needed: number
  done: boolean
  error?: string | null
}
export interface FacesStatus {
  user_id: number
  face_count: number
  enrolment: EnrolmentStatus | null
}
export interface Fact {
  id: number
  fact: string
  created_at?: string
}
export interface Workout {
  id: number
  exercise: string
  reps: number
  started_at: string
  ended_at?: string | null
  notes?: string | null
}
export interface VisionState {
  camera: boolean
  fps?: number
  hands?: boolean
  faces?: boolean
  present?: boolean
  face_count?: number
  current_user_id?: number | null
  scores?: Record<string, number>
}
export type VoiceStateName = 'idle' | 'listening' | 'thinking' | 'speaking' | 'disabled'
export interface VoiceStateData {
  state: VoiceStateName
  lang?: string
}
export interface TranscriptData {
  text: string
  lang?: string
  final?: boolean
}
export interface ReplyData {
  user_text?: string
  text: string
  display?: string
  lang?: string
}
export interface WeatherData {
  temp?: number | string
  feels_like?: number
  condition?: string
  description?: string
  icon?: string
  city?: string
  unit?: string
  humidity?: number
  wind_kph?: number
  updated_at?: string
  error?: string
}
export interface Headline {
  title: string
  source?: string
  url?: string
  published_at?: string
}
export interface NewsData {
  headlines: Headline[]
  updated_at?: string
  error?: string
}
export interface CalendarEvent {
  id?: number
  title: string
  when?: string
  start?: string
  date?: string | null
  time?: string
  repeat?: string | null
  weekday?: string | null
}
export interface CalendarData {
  events: CalendarEvent[]
  updated_at?: string
}
export interface Note {
  id: number
  text: string
  done: boolean
  created_at?: string
  user_id?: number
}
export interface NotesData {
  notes: Note[]
}
export interface SystemStatus {
  camera?: boolean
  mic?: boolean
  ai?: boolean
  music?: boolean
  alarms?: boolean
  fitness?: boolean
  spotify?: boolean
  version?: string
  uptime?: number
}
export interface UICommand {
  action: string
  text?: string
  widget?: string
  theme?: string
  [key: string]: unknown
}

// ------------------------------------------------------------------ music
export type MusicState = 'playing' | 'paused' | 'stopped'
export interface MusicData {
  state: MusicState
  source: 'local' | 'spotify'
  title?: string | null
  artist?: string | null
  album?: string | null
  art_url?: string | null
  position?: number
  duration?: number | null
  volume?: number
  queue_length?: number
  queue_index?: number
  library_count?: number
  spotify_connected?: boolean
  spotify_configured?: boolean
  device?: string | null
  updated_at?: number
  error?: string | null
}
export interface LibraryTrack {
  title: string
  artist?: string
  album?: string
  duration?: number | null
  art_url?: string | null
  folder?: string
  path?: string | null
}
export interface PlayResult {
  ok: boolean
  reason?: string
  detail?: string
  track?: LibraryTrack | null
  state?: MusicData
}
export interface SpotifyAuth {
  configured: boolean
  connected: boolean
  url: string | null
  redirect_uri: string
}

// ----------------------------------------------------------------- alarms
export interface Alarm {
  id: number
  time: string
  label?: string | null
  days?: string[] | null
  enabled: boolean
  next_fire?: string | null
  user_id?: number
}
export interface Timer {
  id: number
  label?: string
  duration: number
  ends_at: number
  ends_at_iso?: string
  remaining: number
}
export interface Ringing {
  kind: 'alarm' | 'timer'
  id: number
  label?: string
  time?: string | null
  since: number
}
export interface Snoozed {
  kind: string
  label?: string
  until: string
}
export interface AlarmsData {
  alarms: Alarm[]
  timers: Timer[]
  ringing: Ringing | null
  snoozed?: Snoozed[]
  updated_at?: number
}

export interface UserProfile {
  id: number
  name: string
  face_count?: number
  last_seen?: string | null
  created_at?: string
  prefs?: { lang?: string; [key: string]: unknown }
}

export interface PairCode {
  code: string
  url: string
  expires_at?: number | string
}
