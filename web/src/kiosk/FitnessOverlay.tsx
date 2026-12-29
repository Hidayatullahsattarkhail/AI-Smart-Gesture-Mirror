import { AnimatePresence, motion } from 'framer-motion'
import { useEffect, useMemo, useState } from 'react'
import { selectLanguage, useMirror } from '../store'
import { formatCountdown } from '../lib/utils'

// MediaPipe pose indices → bones to draw
const BONES: [number, number][] = [
  [11, 12],
  [11, 13], [13, 15],
  [12, 14], [14, 16],
  [11, 23], [12, 24],
  [23, 24],
  [23, 25], [25, 27],
  [24, 26], [26, 28],
]
const JOINTS = [0, 11, 12, 13, 14, 15, 16, 23, 24, 25, 26, 27, 28]
const POSE_STALE_MS = 1000
const RING_R = 46
const RING_C = 2 * Math.PI * RING_R

type Pt = [number, number, number]

function Skeleton({ landmarks, fresh }: { landmarks: Pt[]; fresh: boolean }) {
  const stroke = Math.max(3, Math.round(window.innerHeight * 0.006))
  const vis = (i: number) => (landmarks[i]?.[2] ?? 0) >= 0.5
  // The camera frame is 4:3; the viewBox keeps that ratio and `meet` letterboxes it in the 16:9 stage.
  const X = (i: number) => landmarks[i][0] * 4
  const Y = (i: number) => landmarks[i][1] * 3
  const midShoulder: Pt | null =
    vis(11) && vis(12)
      ? [(landmarks[11][0] + landmarks[12][0]) / 2, (landmarks[11][1] + landmarks[12][1]) / 2, 1]
      : null
  const lines: { x1: number; y1: number; x2: number; y2: number; key: string }[] = []
  for (const [a, b] of BONES) {
    if (landmarks[a] && landmarks[b] && vis(a) && vis(b)) lines.push({ x1: X(a), y1: Y(a), x2: X(b), y2: Y(b), key: `${a}-${b}` })
  }
  if (midShoulder && vis(0)) lines.push({ x1: X(0), y1: Y(0), x2: midShoulder[0] * 4, y2: midShoulder[1] * 3, key: 'head' })

  return (
    <svg
      data-testid="skeleton"
      className="absolute inset-0 h-full w-full"
      viewBox="0 0 4 3"
      preserveAspectRatio="xMidYMid meet"
      style={{ opacity: fresh ? 1 : 0, transition: 'opacity 0.5s ease' }}
    >
      {/* glow pass */}
      {lines.map((l) => (
        <line
          key={`g-${l.key}`}
          x1={l.x1} y1={l.y1} x2={l.x2} y2={l.y2}
          stroke="var(--accent)"
          strokeWidth={stroke * 3.2}
          strokeLinecap="round"
          opacity={0.22}
          vectorEffect="non-scaling-stroke"
        />
      ))}
      {lines.map((l) => (
        <line
          key={l.key}
          x1={l.x1} y1={l.y1} x2={l.x2} y2={l.y2}
          stroke="var(--accent)"
          strokeWidth={stroke}
          strokeLinecap="round"
          opacity={0.95}
          vectorEffect="non-scaling-stroke"
        />
      ))}
      {JOINTS.filter((i) => landmarks[i] && vis(i)).map((i) => (
        <circle key={`j-${i}`} cx={X(i)} cy={Y(i)} r={i === 0 ? 0.045 : 0.022} fill="#fff" opacity={0.95} />
      ))}
    </svg>
  )
}

/** Live workout layer: skeleton, big rep counter / hold timer, target ring, stage, cues. */
export function FitnessOverlay() {
  const fitness = useMirror((s) => s.fitness)
  const forced = useMirror((s) => s.fitnessOverlayForced)
  const fitnessAt = useMirror((s) => s.fitnessAt)
  const pose = useMirror((s) => s.pose)
  const language = useMirror(selectLanguage)
  const [, tick] = useState(0)

  const visible = !!(fitness?.active || forced)
  useEffect(() => {
    if (!visible) return
    const t = window.setInterval(() => tick((n) => n + 1), 500)
    return () => window.clearInterval(t)
  }, [visible])

  const urdu = language === 'ur'
  const poseFresh = !!pose && Date.now() - pose.at < POSE_STALE_MS
  const hold = fitness?.kind === 'hold'
  const counter = hold ? formatCountdown(fitness?.hold_seconds ?? 0) : String(fitness?.reps ?? 0)
  const target = fitness?.target ?? null
  const progress = target && !hold ? Math.min(1, (fitness?.reps ?? 0) / target) : null
  const elapsed = useMemo(() => {
    if (!fitness) return 0
    const extra = fitness.active && fitnessAt ? (Date.now() - fitnessAt) / 1000 : 0
    return Math.max(0, Math.floor(fitness.elapsed + extra))
  }, [fitness, fitnessAt])
  const feedback = (urdu ? fitness?.feedback_ur : fitness?.feedback) || fitness?.feedback || ''
  const stage = (fitness?.stage || 'idle').toUpperCase()
  const stageColor =
    stage === 'DOWN' ? 'var(--accent-2)' : stage === 'UP' || stage === 'HOLD' ? 'var(--accent)' : 'var(--faint)'
  const name = fitness?.exercise_name || fitness?.exercise || ''
  const nameUr = fitness?.exercise_name_ur || ''

  return (
    <AnimatePresence>
      {visible && fitness && (
        <motion.div
          key="fitness"
          data-testid="fitness-overlay"
          className="pointer-events-none fixed inset-0 z-[650]"
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          exit={{ opacity: 0 }}
          transition={{ duration: 0.4 }}
        >
          {pose && <Skeleton landmarks={pose.landmarks} fresh={poseFresh} />}

          {/* top-centre: counter with target ring */}
          <div className="absolute inset-x-0 flex flex-col items-center" style={{ top: '3vh', gap: '1vh' }}>
            <div
              className="relative flex items-center justify-center"
              style={{
                width: '22vh',
                height: '22vh',
                background: 'radial-gradient(circle, rgba(5,6,10,0.72) 0%, rgba(5,6,10,0.55) 55%, transparent 72%)',
                borderRadius: '50%',
              }}
            >
              {progress !== null && (
                <svg className="absolute inset-0" viewBox="0 0 100 100">
                  <circle cx="50" cy="50" r={RING_R} fill="none" stroke="var(--border-strong)" strokeWidth="3" />
                  <circle
                    cx="50" cy="50" r={RING_R} fill="none"
                    stroke="var(--accent)" strokeWidth="3.5" strokeLinecap="round"
                    strokeDasharray={RING_C}
                    strokeDashoffset={RING_C * (1 - progress)}
                    transform="rotate(-90 50 50)"
                    style={{ transition: 'stroke-dashoffset 0.4s ease', filter: 'drop-shadow(0 0 6px var(--glow))' }}
                  />
                </svg>
              )}
              <motion.span
                key={counter}
                data-testid="rep-counter"
                initial={{ scale: 1.18, opacity: 0.6 }}
                animate={{ scale: 1, opacity: 1 }}
                transition={{ duration: 0.25 }}
                style={{
                  fontSize: hold ? '7.5vh' : '12.5vh',
                  fontWeight: 200,
                  lineHeight: 1,
                  fontVariantNumeric: 'tabular-nums',
                  textShadow: '0 2px 30px rgba(0,0,0,0.8), 0 0 50px var(--glow)',
                }}
              >
                {counter}
              </motion.span>
              {target && !hold && (
                <span
                  className="absolute"
                  style={{ bottom: '1.6vh', fontSize: '1.8vh', color: 'var(--muted)', letterSpacing: '0.12em' }}
                >
                  / {target}
                </span>
              )}
            </div>
            <div className="flex flex-col items-center" style={{ gap: '0.4vh' }}>
              <span style={{ fontSize: '3.2vh', fontWeight: 300, letterSpacing: '0.04em', textTransform: 'capitalize' }}>
                {name}
              </span>
              {nameUr && (
                <span className="urdu" dir="rtl" style={{ fontSize: '2.2vh', color: 'var(--muted)', lineHeight: 1.7 }}>
                  {nameUr}
                </span>
              )}
            </div>
            <div
              className="glass flex items-center"
              style={{ gap: '1.6vh', padding: '0.6vh 1.6vh', borderRadius: '999px', fontSize: '1.7vh', color: 'var(--muted)' }}
            >
              <span
                data-testid="stage-pill"
                style={{ color: stageColor, letterSpacing: '0.28em', fontWeight: 500 }}
              >
                {stage}
              </span>
              <span style={{ color: 'var(--border-strong)' }}>|</span>
              <span>
                <span style={{ color: 'var(--faint)', letterSpacing: '0.2em', fontSize: '1.2vh' }}>TIME </span>
                <span style={{ color: 'var(--text)', fontVariantNumeric: 'tabular-nums' }}>{formatCountdown(elapsed)}</span>
              </span>
              {fitness.angle != null && (
                <span>
                  <span style={{ color: 'var(--faint)', letterSpacing: '0.2em', fontSize: '1.2vh' }}>ANGLE </span>
                  <span style={{ color: 'var(--text)', fontVariantNumeric: 'tabular-nums' }}>{Math.round(fitness.angle)}°</span>
                </span>
              )}
            </div>
            <div style={{ fontSize: '1.5vh', color: 'var(--faint)', textAlign: 'center', lineHeight: 1.6 }}>
              Say “stop” to finish
              <span className="urdu" dir="rtl" style={{ marginInlineStart: '1vh' }}>
                · «بس» کہیں
              </span>
            </div>
          </div>

          {/* right side, above the pairing card: feedback cue, pulses on change */}
          <div className="absolute" style={{ right: '3vh', bottom: '22vh', maxWidth: '30vw' }}>
            <AnimatePresence mode="wait">
              {feedback && (
                <motion.div
                  key={feedback}
                  data-testid="fitness-feedback"
                  className={`glass glass-strong ${urdu ? 'urdu' : ''}`}
                  dir="auto"
                  style={{
                    padding: '1.2vh 2.2vh',
                    fontSize: '2.6vh',
                    fontWeight: 400,
                    color: 'var(--text)',
                    borderColor: 'var(--accent)',
                    boxShadow: '0 0 30px var(--glow)',
                  }}
                  initial={{ opacity: 0, scale: 0.9, y: 10 }}
                  animate={{ opacity: 1, scale: [1.06, 1], y: 0 }}
                  exit={{ opacity: 0, y: 8 }}
                  transition={{ duration: 0.45 }}
                >
                  {feedback}
                </motion.div>
              )}
            </AnimatePresence>
          </div>
        </motion.div>
      )}
    </AnimatePresence>
  )
}
