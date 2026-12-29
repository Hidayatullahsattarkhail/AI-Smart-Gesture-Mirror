import { useEffect, useState } from 'react'
import { useMirror } from '../../store'
import { formatDate, formatTime } from '../../lib/utils'

export function ClockWidget() {
  const h24 = useMirror((s) => s.config?.ui.clock_24h ?? true)
  const [now, setNow] = useState(() => new Date())
  useEffect(() => {
    const t = window.setInterval(() => setNow(new Date()), 1000)
    return () => window.clearInterval(t)
  }, [])
  const { time, suffix } = formatTime(now, h24)
  const seconds = now.getSeconds().toString().padStart(2, '0')
  return (
    <div className="flex h-full flex-col justify-between">
      <div className="flex items-baseline" style={{ gap: '3cqw' }}>
        <span
          style={{
            fontSize: '44cqh',
            lineHeight: 1,
            fontWeight: 200,
            letterSpacing: '-0.02em',
            fontVariantNumeric: 'tabular-nums',
          }}
        >
          {time}
        </span>
        <span className="flex flex-col" style={{ gap: '1cqh', color: 'var(--muted)' }}>
          {suffix && <span style={{ fontSize: '12cqh', fontWeight: 500 }}>{suffix}</span>}
          <span
            style={{
              fontSize: '11cqh',
              fontVariantNumeric: 'tabular-nums',
              opacity: 0.45 + 0.55 * (now.getMilliseconds() < 500 ? 1 : 0.7),
              transition: 'opacity 400ms ease',
            }}
          >
            {seconds}
          </span>
        </span>
      </div>
      <div style={{ fontSize: '12cqh', color: 'var(--muted)', letterSpacing: '0.04em' }}>{formatDate(now)}</div>
    </div>
  )
}
