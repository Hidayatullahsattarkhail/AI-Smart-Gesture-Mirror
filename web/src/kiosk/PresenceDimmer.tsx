import { useEffect, useMemo, useState } from 'react'
import { useMirror } from '../store'
import { useSocketEvents } from './useSocketEvents'

const DEFAULT_DIM_AFTER_MS = 60_000

/**
 * Fades the mirror to ~12 % brightness when nobody has been in front of it for a while.
 * Any sign of life (presence, cursor, voice, alarm, reply) restores it immediately.
 * `?dim_after=<seconds>` overrides the idle delay (used by tests and demos).
 */
export function PresenceDimmer() {
  const presence = useMirror((s) => s.presence)
  const activityAt = useMirror((s) => s.activityAt)
  const camera = useMirror((s) => s.systemStatus?.camera)
  const ringing = useMirror((s) => !!s.alarms?.ringing)
  const workout = useMirror((s) => s.fitness?.active ?? false)
  const markActivity = useMirror((s) => s.markActivity)
  const [dimmed, setDimmed] = useState(false)

  const dimAfter = useMemo(() => {
    const raw = new URLSearchParams(location.search).get('dim_after')
    const n = raw ? Number(raw) : NaN
    return Number.isFinite(n) && n > 0 ? n * 1000 : DEFAULT_DIM_AFTER_MS
  }, [])

  useSocketEvents((topic) => {
    if (topic === 'vision.cursor' || topic === 'vision.gesture' || topic === 'vision.hand') markActivity()
  })

  useEffect(() => {
    const evaluate = () => {
      const absent = presence?.present === false && camera !== false && !ringing && !workout
      const idleFor = Date.now() - Math.max(presence?.at ?? 0, activityAt)
      setDimmed(absent && idleFor > dimAfter)
    }
    evaluate()
    const t = window.setInterval(evaluate, 1000)
    return () => window.clearInterval(t)
  }, [presence, activityAt, camera, ringing, workout, dimAfter])

  useEffect(() => {
    document.documentElement.dataset.dimmed = dimmed ? '1' : '0'
  }, [dimmed])

  return (
    <div
      data-testid="dimmer"
      aria-hidden
      className="pointer-events-none fixed inset-0 z-[850]"
      style={{
        background: '#000',
        opacity: dimmed ? 0.88 : 0,
        transition: dimmed ? 'opacity 2s ease' : 'opacity 0.3s ease',
      }}
    />
  )
}
