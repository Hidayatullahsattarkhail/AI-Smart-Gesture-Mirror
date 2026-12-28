import { AnimatePresence, motion } from 'framer-motion'
import { AlarmClock, BellOff, Hourglass, Moon } from 'lucide-react'
import { useMirror } from '../store'
import { formatClock } from '../lib/utils'

/** Full-screen attention card while an alarm or timer rings. Buttons work with the pointer and pinch-clicks. */
export function RingingOverlay() {
  const ringing = useMirror((s) => s.alarms?.ringing ?? null)
  const h24 = useMirror((s) => s.config?.ui.clock_24h ?? true)
  const command = useMirror((s) => s.command)

  const clock = ringing?.kind === 'alarm' && ringing.time ? formatClock(ringing.time, h24) : null

  return (
    <AnimatePresence>
      {ringing && (
        <motion.div
          key={`${ringing.kind}-${ringing.id}-${ringing.since}`}
          data-testid="ringing"
          className="fixed inset-0 z-[900] flex items-center justify-center"
          style={{ background: 'rgba(5,6,10,0.62)', backdropFilter: 'blur(14px)', WebkitBackdropFilter: 'blur(14px)' }}
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          exit={{ opacity: 0 }}
          transition={{ duration: 0.35 }}
        >
          <motion.div
            className="glass glass-strong flex flex-col items-center text-center"
            style={{
              width: 'min(60vw, 90vh)',
              padding: '5vh 4vw',
              borderRadius: '3vh',
              animation: 'ring-pulse 1.6s ease-in-out infinite',
            }}
            initial={{ scale: 0.9, y: 20 }}
            animate={{ scale: 1, y: 0 }}
            exit={{ scale: 0.95, y: 10 }}
            transition={{ duration: 0.4, ease: [0.22, 1, 0.36, 1] }}
          >
            <div className="flex items-center" style={{ gap: '1vw', color: 'var(--accent)' }}>
              {ringing.kind === 'alarm' ? (
                <AlarmClock style={{ width: '4vh', height: '4vh' }} />
              ) : (
                <Hourglass style={{ width: '4vh', height: '4vh' }} />
              )}
              <span style={{ fontSize: '2.2vh', letterSpacing: '0.3em', fontWeight: 500 }}>
                {ringing.kind === 'alarm' ? 'ALARM' : 'TIMER DONE'}
              </span>
            </div>

            {clock ? (
              <div className="flex items-baseline" style={{ gap: '1vw', marginTop: '2vh' }}>
                <span style={{ fontSize: '16vh', fontWeight: 200, lineHeight: 1, fontVariantNumeric: 'tabular-nums' }}>
                  {clock.time}
                </span>
                {clock.suffix && <span style={{ fontSize: '4vh', color: 'var(--muted)' }}>{clock.suffix}</span>}
              </div>
            ) : (
              <div style={{ fontSize: '9vh', fontWeight: 200, lineHeight: 1.1, marginTop: '2vh' }} dir="auto">
                {ringing.label || 'Time’s up'}
              </div>
            )}

            {clock && ringing.label && (
              <div style={{ fontSize: '3.4vh', color: 'var(--muted)', marginTop: '1.5vh' }} dir="auto">
                {ringing.label}
              </div>
            )}

            <div className="flex" style={{ gap: '1.5vw', marginTop: '5vh' }}>
              <button
                type="button"
                data-gesture-click
                data-testid="snooze"
                onClick={() => command('alarm_snooze')}
                className="flex items-center rounded-full"
                style={{
                  gap: '0.8vw',
                  padding: '1.8vh 3.2vw',
                  fontSize: '2.6vh',
                  border: '1px solid var(--border-strong)',
                  background: 'var(--card-strong)',
                  color: 'var(--text)',
                }}
              >
                <Moon style={{ width: '2.8vh', height: '2.8vh' }} /> Snooze
              </button>
              <button
                type="button"
                data-gesture-click
                data-testid="dismiss"
                onClick={() => command('alarm_dismiss')}
                className="accent-bg flex items-center rounded-full font-medium text-black"
                style={{ gap: '0.8vw', padding: '1.8vh 3.6vw', fontSize: '2.6vh' }}
              >
                <BellOff style={{ width: '2.8vh', height: '2.8vh' }} /> Dismiss
              </button>
            </div>

            <div style={{ marginTop: '3.5vh', fontSize: '2vh', color: 'var(--faint)' }}>
              Say “stop” or “snooze”
              <span className="urdu" dir="rtl" style={{ display: 'block', fontSize: '2vh', lineHeight: 1.9 }}>
                «بس» یا «سنوز» کہیں
              </span>
            </div>
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>
  )
}
