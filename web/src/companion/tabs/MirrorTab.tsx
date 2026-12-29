import { Bot, Camera, Dumbbell, Languages, Mic, Music2, Palette, RefreshCw } from 'lucide-react'
import { useCallback, useEffect, useState } from 'react'
import { api } from '../../lib/api'
import { WIDGET_NAMES, type Layout, type Settings } from '../../lib/types'
import { DEFAULT_LAYOUT } from '../../lib/utils'
import { useMirror } from '../../store'
import { Button, Card, ErrorText, SectionTitle, Spinner, Toggle } from '../ui'
import { ProfilesTab } from './ProfilesTab'
import { ProfileDetail } from './ProfileDetail'

const THEMES: { key: string; label: string; swatch: string }[] = [
  { key: 'aurora', label: 'Aurora', swatch: 'linear-gradient(120deg,#5eead4,#818cf8)' },
  { key: 'midnight', label: 'Midnight', swatch: 'linear-gradient(120deg,#38bdf8,#1d4ed8)' },
  { key: 'ember', label: 'Ember', swatch: 'linear-gradient(120deg,#fbbf24,#f43f5e)' },
  { key: 'mono', label: 'Mono', swatch: 'linear-gradient(120deg,#ffffff,#9ca3af)' },
]

const LANGS: { key: string; label: string }[] = [
  { key: 'auto', label: 'Auto (match speaker)' },
  { key: 'en', label: 'English' },
  { key: 'ur', label: 'اردو · Urdu' },
]

const WIDGET_LABELS: Record<string, string> = {
  clock: 'Clock',
  weather: 'Weather',
  news: 'News',
  calendar: 'Calendar',
  notes: 'Notes',
  motivation: 'Motivation line',
  music: 'Now playing',
  alarms: 'Alarms & timers',
}

export function MirrorTab() {
  const [layout, setLayout] = useState<Layout | null>(null)
  const [settings, setSettings] = useState<Settings>({})
  const [error, setError] = useState('')
  const [resetting, setResetting] = useState(false)
  const [profileId, setProfileId] = useState<number | null>(null)
  const setTheme = useMirror((s) => s.setTheme)
  const status = useMirror((s) => s.systemStatus)

  const load = useCallback(async () => {
    try {
      const [l, s] = await Promise.all([
        api.get<{ user_id?: number; widgets?: Layout }>('/api/layout'),
        api.get<Settings>('/api/settings'),
      ])
      setLayout(l.widgets ?? {})
      setSettings(s ?? {})
      setError('')
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load')
      setLayout((x) => x ?? {})
    }
  }, [])

  useEffect(() => {
    void load()
  }, [load])

  const toggleWidget = async (name: string, visible: boolean) => {
    const rect = layout?.[name] ?? DEFAULT_LAYOUT[name] ?? { x: 0.4, y: 0.4, w: 0.2, h: 0.2, visible: true }
    const next = { ...(layout ?? {}), [name]: { ...rect, visible } }
    setLayout(next)
    try {
      await api.put('/api/layout', { widgets: { [name]: { ...rect, visible } } })
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to save')
      await load()
    }
  }

  const reset = async () => {
    setResetting(true)
    try {
      await api.post('/api/layout/reset')
      await load()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to reset')
    } finally {
      setResetting(false)
    }
  }

  const saveSetting = async (patch: Settings) => {
    setSettings((s) => ({ ...s, ...patch }))
    if (patch.theme) setTheme(patch.theme)
    try {
      await api.put('/api/settings', patch)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to save')
    }
  }

  if (profileId !== null) return <ProfileDetail userId={profileId} onBack={() => setProfileId(null)} />

  const hardware: { key: keyof typeof STATUS_ICONS; label: string; on: boolean | undefined }[] = [
    { key: 'camera', label: 'Camera', on: status?.camera },
    { key: 'mic', label: 'Mic', on: status?.mic },
    { key: 'ai', label: 'AI', on: status?.ai },
    { key: 'fitness', label: 'Fitness', on: status?.fitness },
    { key: 'spotify', label: 'Spotify', on: status?.spotify },
  ]

  return (
    <div className="flex flex-col gap-5">
      <Card>
        <SectionTitle>On the mirror</SectionTitle>
        <div className="grid grid-cols-5 gap-1.5 text-center text-[11px]">
          {hardware.map(({ key, label, on }) => {
            const Icon = STATUS_ICONS[key]
            const color = on === undefined ? 'var(--faint)' : on ? 'var(--accent)' : 'var(--faint)'
            return (
              <div
                key={key}
                className="flex flex-col items-center gap-1 rounded-xl py-2"
                style={{ background: 'var(--card-strong)', border: '1px solid var(--border)', color }}
                title={on === false ? `${label} off` : label}
              >
                <Icon className="h-4 w-4" />
                <span style={{ color: 'var(--muted)' }}>{label}</span>
                <span className="h-1.5 w-1.5 rounded-full" style={{ background: on ? 'var(--accent)' : 'var(--border-strong)' }} />
              </div>
            )
          })}
        </div>
      </Card>

      <Card>
        <SectionTitle
          right={
            <Button onClick={() => void reset()} loading={resetting} className="!px-3 !py-1.5 text-xs">
              <RefreshCw className="h-3.5 w-3.5" /> Reset layout
            </Button>
          }
        >
          Widgets
        </SectionTitle>
        {layout === null ? (
          <Spinner />
        ) : (
          <div className="flex flex-col divide-y" style={{ borderColor: 'var(--border)' }}>
            {WIDGET_NAMES.map((name) => (
              <Toggle
                key={name}
                label={WIDGET_LABELS[name] ?? name}
                on={layout[name]?.visible !== false}
                onChange={(v) => void toggleWidget(name, v)}
              />
            ))}
          </div>
        )}
        <p className="mt-3 text-xs" style={{ color: 'var(--faint)' }}>
          Move widgets on the mirror itself: pinch with your thumb and index finger, drag, release.
        </p>
      </Card>

      <Card>
        <SectionTitle
          right={
            <span className="flex items-center gap-1 text-xs" style={{ color: 'var(--faint)' }}>
              <Palette className="h-3.5 w-3.5" /> Theme
            </span>
          }
        >
          Look
        </SectionTitle>
        <div className="grid grid-cols-4 gap-2">
          {THEMES.map((t) => {
            const on = (settings.theme ?? 'aurora') === t.key
            return (
              <button
                key={t.key}
                type="button"
                onClick={() => void saveSetting({ theme: t.key })}
                className="flex flex-col items-center gap-1.5 rounded-xl p-2 text-xs"
                style={{
                  border: `1px solid ${on ? 'var(--accent)' : 'var(--border)'}`,
                  background: on ? 'var(--card-strong)' : 'transparent',
                }}
              >
                <span className="h-8 w-full rounded-lg" style={{ background: t.swatch }} />
                {t.label}
              </button>
            )
          })}
        </div>
      </Card>

      <Card>
        <SectionTitle
          right={
            <span className="flex items-center gap-1 text-xs" style={{ color: 'var(--faint)' }}>
              <Languages className="h-3.5 w-3.5" /> Voice
            </span>
          }
        >
          Reply language
        </SectionTitle>
        <div className="flex flex-col gap-2">
          {LANGS.map((l) => {
            const on = (settings.language ?? 'auto') === l.key
            return (
              <button
                key={l.key}
                type="button"
                onClick={() => void saveSetting({ language: l.key })}
                className="flex items-center justify-between rounded-xl px-3.5 py-2.5 text-base"
                style={{
                  border: `1px solid ${on ? 'var(--accent)' : 'var(--border)'}`,
                  background: on ? 'var(--card-strong)' : 'transparent',
                }}
              >
                <span dir="auto">{l.label}</span>
                <span
                  className="h-2.5 w-2.5 rounded-full"
                  style={{ background: on ? 'var(--accent)' : 'var(--border-strong)' }}
                />
              </button>
            )
          })}
        </div>
        <ErrorText>{error}</ErrorText>
      </Card>

      <ProfilesTab onOpen={(u) => setProfileId(u.id)} />
    </div>
  )
}

const STATUS_ICONS = { camera: Camera, mic: Mic, ai: Bot, fitness: Dumbbell, spotify: Music2 }
