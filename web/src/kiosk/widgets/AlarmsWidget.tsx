import { AlarmClock, Hourglass, Moon } from 'lucide-react'
import { useEffect, useState } from 'react'
import { useMirror } from '../../store'
import { describeDays, formatClock, formatCountdown, relativeTo } from '../../lib/utils'

const MAX_ALARMS = 3

export function AlarmsWidget() {
  const alarms = useMirror((s) => s.alarms)
  const receivedAt = useMirror((s) => s.alarmsAt)
  const h24 = useMirror((s) => s.config?.ui.clock_24h ?? true)
  const [, tick] = useState(0)

  const timers = alarms?.timers ?? []
  useEffect(() => {
    if (!timers.length) return
    const t = window.setInterval(() => tick((n) => n + 1), 1000)
    return () => window.clearInterval(t)
  }, [timers.length])

  const enabled = (alarms?.alarms ?? [])
    .filter((a) => a.enabled)
    .sort((a, b) => (a.next_fire ?? '9999').localeCompare(b.next_fire ?? '9999'))
  const snoozed = alarms?.snoozed ?? []

  if (!enabled.length && !timers.length && !snoozed.length) {
    return (
      <div className="flex h-full flex-col">
        <span className="widget-label">Alarms</span>
        <div className="flex flex-1 items-center" style={{ gap: '5cqw', minHeight: 0 }}>
          <AlarmClock style={{ width: '15cqh', height: '15cqh', color: 'var(--faint)', flexShrink: 0 }} />
          <div style={{ fontSize: '10.5cqh', color: 'var(--faint)', lineHeight: 1.35 }}>
            Say “Hey Mirror, set an alarm for 7”
            <div className="urdu" dir="rtl" style={{ fontSize: '8.5cqh', lineHeight: 1.9 }}>
              «ہے مرر، صبح سات بجے الارم لگاؤ»
            </div>
          </div>
        </div>
      </div>
    )
  }

  const elapsedSinceData = (Date.now() - receivedAt) / 1000
  const [next, ...rest] = enabled
  const nextClock = next ? formatClock(next.time, h24) : null

  return (
    <div className="flex h-full flex-col">
      <div className="flex items-center justify-between">
        <span className="widget-label">Alarms</span>
        {timers.length > 0 && (
          <span style={{ fontSize: '7cqh', color: 'var(--accent)', letterSpacing: '0.15em' }}>
            {timers.length} TIMER{timers.length > 1 ? 'S' : ''}
          </span>
        )}
      </div>

      <div className="flex flex-1 flex-col" style={{ marginTop: '3cqh', minHeight: 0, gap: '2.5cqh' }}>
        {next && nextClock && (
          <div className="flex items-baseline" style={{ gap: '3cqw' }}>
            <span style={{ fontSize: '26cqh', fontWeight: 300, lineHeight: 1, fontVariantNumeric: 'tabular-nums' }}>
              {nextClock.time}
            </span>
            {nextClock.suffix && (
              <span style={{ fontSize: '9cqh', color: 'var(--muted)' }}>{nextClock.suffix}</span>
            )}
            <span className="flex-1" style={{ minWidth: 0 }}>
              <span
                style={{
                  display: 'block',
                  fontSize: '8.5cqh',
                  color: 'var(--accent)',
                  whiteSpace: 'nowrap',
                  overflow: 'hidden',
                  textOverflow: 'ellipsis',
                }}
              >
                {relativeTo(next.next_fire)} · {describeDays(next.days)}
              </span>
              {next.label && (
                <span
                  style={{ display: 'block', fontSize: '8cqh', color: 'var(--muted)', whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}
                  dir="auto"
                >
                  {next.label}
                </span>
              )}
            </span>
          </div>
        )}

        {rest.slice(0, MAX_ALARMS - 1).map((a) => {
          const c = formatClock(a.time, h24)
          return (
            <div key={a.id} className="flex items-baseline" style={{ gap: '3cqw', fontSize: '9cqh' }}>
              <span style={{ fontVariantNumeric: 'tabular-nums', minWidth: '16cqw' }}>
                {c.time}
                {c.suffix && <span style={{ fontSize: '0.7em', color: 'var(--muted)' }}> {c.suffix}</span>}
              </span>
              <span style={{ color: 'var(--faint)', whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>
                {describeDays(a.days)}
                {a.label ? ` · ${a.label}` : ''}
              </span>
            </div>
          )
        })}

        {timers.slice(0, 2).map((t) => {
          const remaining = Math.max(0, t.remaining - elapsedSinceData)
          return (
            <div key={t.id} className="flex items-center" style={{ gap: '2.5cqw', fontSize: '10cqh' }}>
              <Hourglass style={{ width: '9cqh', height: '9cqh', color: 'var(--accent)', flexShrink: 0 }} />
              <span style={{ fontVariantNumeric: 'tabular-nums', color: 'var(--accent)', fontWeight: 500 }} data-testid="timer-countdown">
                {formatCountdown(remaining)}
              </span>
              <span style={{ color: 'var(--muted)', whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }} dir="auto">
                {t.label || 'Timer'}
              </span>
            </div>
          )
        })}

        {snoozed.slice(0, 1).map((s, i) => (
          <div key={i} className="flex items-center" style={{ gap: '2.5cqw', fontSize: '8.5cqh', color: 'var(--faint)' }}>
            <Moon style={{ width: '8cqh', height: '8cqh', flexShrink: 0 }} />
            <span>Snoozed until {formatClock(s.until.slice(11, 16), h24).time}</span>
          </div>
        ))}
      </div>
    </div>
  )
}
