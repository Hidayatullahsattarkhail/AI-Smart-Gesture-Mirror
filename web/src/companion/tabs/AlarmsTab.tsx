import { BellOff, Hourglass, Moon, Plus, Trash2 } from 'lucide-react'
import { useCallback, useEffect, useState, type FormEvent } from 'react'
import { api } from '../../lib/api'
import type { Alarm, AlarmsData, Timer } from '../../lib/types'
import { DAY_CODES, DAY_LABELS, describeDays, formatClock, formatCountdown, formatDuration, relativeTo } from '../../lib/utils'
import { useMirror } from '../../store'
import { Button, Card, Empty, ErrorText, Input, SectionTitle, Spinner, Toggle } from '../ui'

type Repeat = 'once' | 'daily' | 'weekdays' | 'weekends' | 'custom'
const REPEATS: { key: Repeat; label: string }[] = [
  { key: 'once', label: 'Once' },
  { key: 'daily', label: 'Every day' },
  { key: 'weekdays', label: 'Weekdays' },
  { key: 'weekends', label: 'Weekends' },
  { key: 'custom', label: 'Custom' },
]
const QUICK_MINUTES = [1, 5, 10, 15, 30]

function daysFor(repeat: Repeat, custom: string[]): string[] | undefined {
  if (repeat === 'once') return undefined
  if (repeat === 'daily') return DAY_CODES
  if (repeat === 'weekdays') return DAY_CODES.slice(0, 5)
  if (repeat === 'weekends') return DAY_CODES.slice(5)
  return custom.length ? custom : undefined
}

export function AlarmsTab() {
  const live = useMirror((s) => s.alarms)
  const receivedAt = useMirror((s) => s.alarmsAt)
  const h24 = useMirror((s) => s.config?.ui.clock_24h ?? true)
  const [data, setData] = useState<AlarmsData | null>(null)
  const [time, setTime] = useState('07:00')
  const [label, setLabel] = useState('')
  const [repeat, setRepeat] = useState<Repeat>('once')
  const [custom, setCustom] = useState<string[]>([])
  const [minutes, setMinutes] = useState('')
  const [timerLabel, setTimerLabel] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [, tick] = useState(0)

  const load = useCallback(async () => {
    try {
      setData(await api.get<AlarmsData>('/api/alarms'))
      setError('')
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load alarms')
      setData((d) => d ?? { alarms: [], timers: [], ringing: null })
    }
  }, [])

  useEffect(() => {
    void load()
  }, [load])

  // Prefer the live socket payload once it arrives.
  useEffect(() => {
    if (live) setData(live)
  }, [live])

  const timers = data?.timers ?? []
  useEffect(() => {
    if (!timers.length) return
    const t = window.setInterval(() => tick((n) => n + 1), 1000)
    return () => window.clearInterval(t)
  }, [timers.length])

  const wrap = async (fn: () => Promise<unknown>) => {
    setBusy(true)
    setError('')
    try {
      await fn()
      if (!live) await load()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Request failed')
      await load()
    } finally {
      setBusy(false)
    }
  }

  const addAlarm = (e: FormEvent) => {
    e.preventDefault()
    if (!time) return
    void wrap(async () => {
      await api.post('/api/alarms', { time, label: label.trim() || undefined, days: daysFor(repeat, custom) })
      setLabel('')
    })
  }
  const toggleAlarm = (a: Alarm, enabled: boolean) => {
    setData((d) => (d ? { ...d, alarms: d.alarms.map((x) => (x.id === a.id ? { ...x, enabled } : x)) } : d))
    void wrap(() => api.patch(`/api/alarms/${a.id}`, { enabled }))
  }
  const removeAlarm = (a: Alarm) => {
    setData((d) => (d ? { ...d, alarms: d.alarms.filter((x) => x.id !== a.id) } : d))
    void wrap(() => api.del(`/api/alarms/${a.id}`))
  }
  const addTimer = (seconds: number, lbl?: string) =>
    wrap(async () => {
      await api.post('/api/timers', { seconds, label: lbl?.trim() || undefined })
      setMinutes('')
      setTimerLabel('')
    })
  const cancelTimer = (t: Timer) => {
    setData((d) => (d ? { ...d, timers: d.timers.filter((x) => x.id !== t.id) } : d))
    void wrap(() => api.del(`/api/timers/${t.id}`))
  }
  const dismiss = () => wrap(() => api.post('/api/alarms/dismiss'))
  const snooze = () => wrap(() => api.post('/api/alarms/snooze', {}))

  const ringing = data?.ringing ?? null
  const sinceData = live ? (Date.now() - receivedAt) / 1000 : 0
  const alarms = [...(data?.alarms ?? [])].sort((a, b) => a.time.localeCompare(b.time))

  return (
    <div className="flex flex-col gap-5">
      {ringing && (
        <Card className="!border-[var(--danger)]">
          <SectionTitle>
            <span style={{ color: 'var(--danger)' }}>{ringing.kind === 'alarm' ? 'Alarm ringing' : 'Timer done'}</span>
          </SectionTitle>
          <div className="text-2xl font-light" dir="auto">
            {ringing.kind === 'alarm' && ringing.time ? formatClock(ringing.time, h24).time : ringing.label || 'Time’s up'}
            {ringing.kind === 'alarm' && ringing.label ? (
              <span className="ml-2 text-base" style={{ color: 'var(--muted)' }}>
                {ringing.label}
              </span>
            ) : null}
          </div>
          <div className="mt-3 flex gap-2">
            <Button variant="primary" onClick={() => void dismiss()} loading={busy}>
              <BellOff className="h-4 w-4" /> Dismiss
            </Button>
            <Button onClick={() => void snooze()}>
              <Moon className="h-4 w-4" /> Snooze
            </Button>
          </div>
        </Card>
      )}

      <Card>
        <SectionTitle>New alarm</SectionTitle>
        <form onSubmit={addAlarm} className="flex flex-col gap-2.5">
          <div className="grid grid-cols-2 gap-2">
            <Input type="time" value={time} onChange={(e) => setTime(e.target.value)} required aria-label="Alarm time" />
            <Input value={label} onChange={(e) => setLabel(e.target.value)} placeholder="Label (optional)" dir="auto" />
          </div>
          <div className="flex flex-wrap gap-2">
            {REPEATS.map((r) => {
              const on = repeat === r.key
              return (
                <button
                  key={r.key}
                  type="button"
                  onClick={() => setRepeat(r.key)}
                  className="rounded-full px-3 py-1.5 text-xs"
                  style={{
                    border: `1px solid ${on ? 'var(--accent)' : 'var(--border-strong)'}`,
                    background: on ? 'var(--card-strong)' : 'var(--card)',
                    color: on ? 'var(--accent)' : 'var(--text)',
                  }}
                >
                  {r.label}
                </button>
              )
            })}
          </div>
          {repeat === 'custom' && (
            <div className="flex justify-between gap-1">
              {DAY_CODES.map((d) => {
                const on = custom.includes(d)
                return (
                  <button
                    key={d}
                    type="button"
                    onClick={() => setCustom((c) => (on ? c.filter((x) => x !== d) : [...c, d]))}
                    className="h-9 w-9 rounded-full text-xs"
                    style={{
                      border: `1px solid ${on ? 'var(--accent)' : 'var(--border)'}`,
                      background: on ? 'var(--accent)' : 'transparent',
                      color: on ? '#000' : 'var(--text)',
                    }}
                  >
                    {DAY_LABELS[d][0]}
                  </button>
                )
              })}
            </div>
          )}
          <Button type="submit" variant="primary" loading={busy}>
            <Plus className="h-4 w-4" /> Add alarm
          </Button>
          <ErrorText>{error}</ErrorText>
        </form>
      </Card>

      <Card>
        <SectionTitle right={data ? <span style={{ color: 'var(--faint)' }}>{alarms.length}</span> : null}>Alarms</SectionTitle>
        {data === null ? (
          <Spinner />
        ) : alarms.length === 0 ? (
          <Empty>No alarms. Say “Hey Mirror, set an alarm for 7” or add one above.</Empty>
        ) : (
          <ul className="m-0 flex list-none flex-col p-0">
            {alarms.map((a) => {
              const c = formatClock(a.time, h24)
              return (
                <li key={a.id} className="flex items-center gap-3 py-2" style={{ borderBottom: '1px solid var(--border)' }}>
                  <div className="min-w-0 flex-1">
                    <div className="text-2xl font-light tabular-nums" style={{ opacity: a.enabled ? 1 : 0.45 }}>
                      {c.time}
                      {c.suffix && <span className="ml-1 text-sm" style={{ color: 'var(--muted)' }}>{c.suffix}</span>}
                    </div>
                    <div className="truncate text-xs" style={{ color: 'var(--accent)' }} dir="auto">
                      {describeDays(a.days)}
                      {a.label ? ` · ${a.label}` : ''}
                      {a.enabled && a.next_fire ? ` · ${relativeTo(a.next_fire)}` : ''}
                    </div>
                  </div>
                  <div className="w-14">
                    <Toggle on={a.enabled} onChange={(v) => toggleAlarm(a, v)} label="" />
                  </div>
                  <button type="button" onClick={() => removeAlarm(a)} aria-label="Delete alarm" className="p-1" style={{ color: 'var(--faint)' }}>
                    <Trash2 className="h-4 w-4" />
                  </button>
                </li>
              )
            })}
          </ul>
        )}
      </Card>

      <Card>
        <SectionTitle right={<Hourglass className="h-3.5 w-3.5" style={{ color: 'var(--faint)' }} />}>Timers</SectionTitle>
        <div className="flex flex-wrap gap-2">
          {QUICK_MINUTES.map((m) => (
            <button
              key={m}
              type="button"
              onClick={() => void addTimer(m * 60)}
              className="rounded-full px-3 py-1.5 text-xs"
              style={{ border: '1px solid var(--border-strong)', background: 'var(--card)' }}
            >
              {m} min
            </button>
          ))}
        </div>
        <form
          className="mt-3 flex gap-2"
          onSubmit={(e) => {
            e.preventDefault()
            const m = Number(minutes)
            if (m > 0) void addTimer(Math.round(m * 60), timerLabel)
          }}
        >
          <Input type="number" min={1} step={1} value={minutes} onChange={(e) => setMinutes(e.target.value)} placeholder="Minutes" className="!w-28" aria-label="Timer minutes" />
          <Input value={timerLabel} onChange={(e) => setTimerLabel(e.target.value)} placeholder="Label (optional)" dir="auto" />
          <Button type="submit" variant="primary" disabled={!minutes} aria-label="Start timer">
            <Plus className="h-4 w-4" />
          </Button>
        </form>
        {timers.length > 0 && (
          <ul className="m-0 mt-3 flex list-none flex-col p-0">
            {timers.map((t) => (
              <li key={t.id} className="flex items-center gap-3 py-2" style={{ borderBottom: '1px solid var(--border)' }}>
                <span className="text-xl font-light tabular-nums" style={{ color: 'var(--accent)' }}>
                  {formatCountdown(Math.max(0, t.remaining - sinceData))}
                </span>
                <span className="min-w-0 flex-1 truncate text-sm" style={{ color: 'var(--muted)' }} dir="auto">
                  {t.label || `${formatDuration(t.duration)} timer`}
                </span>
                <button type="button" onClick={() => cancelTimer(t)} aria-label="Cancel timer" className="p-1" style={{ color: 'var(--faint)' }}>
                  <Trash2 className="h-4 w-4" />
                </button>
              </li>
            ))}
          </ul>
        )}
        {(data?.snoozed?.length ?? 0) > 0 && (
          <p className="mt-3 text-xs" style={{ color: 'var(--faint)' }}>
            Snoozed until {formatClock((data!.snoozed![0].until || '').slice(11, 16), h24).time}
          </p>
        )}
      </Card>
    </div>
  )
}
