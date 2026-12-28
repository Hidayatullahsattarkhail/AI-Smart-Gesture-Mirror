import { Music2, Pause, Play } from 'lucide-react'
import { useEffect, useState, type MouseEvent } from 'react'
import { useMirror } from '../../store'
import { clamp, formatCountdown } from '../../lib/utils'

function Equalizer({ playing }: { playing: boolean }) {
  return (
    <div
      className="flex items-end justify-center rounded-2xl"
      style={{
        width: '100%',
        height: '100%',
        gap: '6%',
        padding: '18% 22%',
        background: 'linear-gradient(135deg, var(--card-strong), transparent)',
        border: '1px solid var(--border)',
      }}
    >
      {[0, 1, 2, 3].map((i) => (
        <span
          key={i}
          className="block flex-1 rounded-full"
          style={{
            height: '100%',
            transformOrigin: 'bottom',
            background: 'linear-gradient(180deg, var(--accent), var(--accent-2))',
            animation: playing ? `eq-bar ${0.9 + i * 0.17}s ease-in-out ${i * 0.12}s infinite` : 'none',
            transform: playing ? undefined : `scaleY(${[0.35, 0.6, 0.45, 0.3][i]})`,
            opacity: playing ? 1 : 0.55,
          }}
        />
      ))}
    </div>
  )
}

export function MusicWidget() {
  const music = useMirror((s) => s.music)
  const receivedAt = useMirror((s) => s.musicAt)
  const command = useMirror((s) => s.command)
  const [, tick] = useState(0)

  const playing = music?.state === 'playing'
  useEffect(() => {
    if (!playing) return
    const t = window.setInterval(() => tick((n) => n + 1), 1000)
    return () => window.clearInterval(t)
  }, [playing])

  const toggle = (e?: MouseEvent) => {
    e?.stopPropagation()
    if (!music || music.state === 'stopped') command('music_play')
    else command(music.state === 'playing' ? 'music_pause' : 'music_resume')
  }

  if (!music || music.state === 'stopped' || !music.title) {
    return (
      <div className="flex h-full flex-col" data-gesture-click onClick={toggle}>
        <span className="widget-label">Music</span>
        <div className="flex flex-1 items-center" style={{ gap: '5cqw', minHeight: 0 }}>
          <Music2 style={{ width: '16cqh', height: '16cqh', color: 'var(--faint)', flexShrink: 0 }} />
          <div style={{ minWidth: 0 }}>
            <div style={{ fontSize: '11cqh', color: 'var(--faint)', lineHeight: 1.35 }}>
              Say “Hey Mirror, play some music”
            </div>
            <div className="urdu" dir="rtl" style={{ fontSize: '9cqh', color: 'var(--faint)', lineHeight: 1.9 }}>
              «ہے مرر، گانا چلاؤ»
            </div>
          </div>
        </div>
      </div>
    )
  }

  const elapsed = playing ? (music.position ?? 0) + (Date.now() - receivedAt) / 1000 : (music.position ?? 0)
  const duration = music.duration ?? null
  const position = duration ? clamp(elapsed, 0, duration) : elapsed
  const pct = duration ? (position / duration) * 100 : null

  return (
    <div className="flex h-full flex-col" data-gesture-click onClick={toggle}>
      <div className="flex items-center justify-between">
        <span className="widget-label">Now playing</span>
        <span
          style={{
            fontSize: '6.5cqh',
            letterSpacing: '0.18em',
            color: 'var(--accent)',
            border: '1px solid var(--border-strong)',
            borderRadius: '999px',
            padding: '0.6cqh 2cqw',
          }}
        >
          {music.source === 'spotify' ? 'SPOTIFY' : 'LIBRARY'}
        </span>
      </div>

      <div className="flex flex-1 items-center" style={{ gap: '4cqw', marginTop: '3cqh', minHeight: 0 }}>
        <div style={{ width: '38cqh', height: '38cqh', flexShrink: 0 }}>
          {music.art_url ? (
            <img
              src={music.art_url}
              alt=""
              className="rounded-2xl"
              style={{ width: '100%', height: '100%', objectFit: 'cover', boxShadow: '0 0 3cqh var(--glow)' }}
            />
          ) : (
            <Equalizer playing={playing} />
          )}
        </div>
        <div className="flex-1" style={{ minWidth: 0 }}>
          <div
            style={{
              fontSize: '14cqh',
              fontWeight: 400,
              lineHeight: 1.2,
              whiteSpace: 'nowrap',
              overflow: 'hidden',
              textOverflow: 'ellipsis',
            }}
            dir="auto"
          >
            {music.title}
          </div>
          <div
            style={{
              fontSize: '9.5cqh',
              color: 'var(--muted)',
              marginTop: '1.5cqh',
              whiteSpace: 'nowrap',
              overflow: 'hidden',
              textOverflow: 'ellipsis',
            }}
            dir="auto"
          >
            {music.artist || music.album || ' '}
          </div>
        </div>
        <button
          type="button"
          aria-label={playing ? 'Pause' : 'Play'}
          onClick={toggle}
          className="flex items-center justify-center rounded-full"
          style={{
            width: '22cqh',
            height: '22cqh',
            flexShrink: 0,
            background: 'var(--card-strong)',
            border: '1px solid var(--border-strong)',
            color: 'var(--text)',
          }}
        >
          {playing ? (
            <Pause style={{ width: '50%', height: '50%' }} fill="currentColor" />
          ) : (
            <Play style={{ width: '50%', height: '50%', marginLeft: '6%' }} fill="currentColor" />
          )}
        </button>
      </div>

      <div className="flex items-center" style={{ gap: '3cqw', marginTop: '3cqh' }}>
        <span style={{ fontSize: '7cqh', color: 'var(--faint)', fontVariantNumeric: 'tabular-nums', minWidth: '9cqw' }}>
          {formatCountdown(position)}
        </span>
        <div
          className="flex-1 overflow-hidden rounded-full"
          style={{ height: '2.2cqh', background: 'var(--border)' }}
          data-testid="music-progress-track"
        >
          <div
            data-testid="music-progress"
            className="h-full rounded-full"
            style={{
              width: pct === null ? '35%' : `${pct}%`,
              background: 'linear-gradient(90deg, var(--accent), var(--accent-2))',
              transition: 'width 900ms linear',
              opacity: pct === null ? 0.35 : 1,
            }}
          />
        </div>
        <span style={{ fontSize: '7cqh', color: 'var(--faint)', fontVariantNumeric: 'tabular-nums', minWidth: '9cqw', textAlign: 'right' }}>
          {duration ? formatCountdown(duration) : '—'}
        </span>
      </div>
    </div>
  )
}
