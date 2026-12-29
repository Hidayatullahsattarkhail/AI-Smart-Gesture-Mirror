import { AnimatePresence, motion } from 'framer-motion'
import { PersonStanding } from 'lucide-react'
import { useEffect, useState } from 'react'
import { selectLanguage, useMirror } from '../store'

const SHOW_MS = 20_000
const BAD_SCORE = 60

/** Small hint under the status chips when the posture monitor sees slouching (outside workouts). */
export function PostureChip() {
  const fitness = useMirror((s) => s.fitness)
  const language = useMirror(selectLanguage)
  const [since, setSince] = useState<number | null>(null)
  const [, tick] = useState(0)

  const posture = fitness?.posture ?? null
  const bad = !!posture && posture.score < BAD_SCORE && !fitness?.active

  useEffect(() => {
    if (!bad) {
      setSince(null)
      return
    }
    setSince((s) => s ?? Date.now())
    const t = window.setInterval(() => tick((n) => n + 1), 1000)
    return () => window.clearInterval(t)
  }, [bad])

  const visible = bad && since !== null && Date.now() - since < SHOW_MS
  const urdu = language === 'ur'
  const tip = (urdu ? posture?.tips_ur?.[0] : posture?.tips?.[0]) ?? posture?.tips?.[0] ?? ''
  const tipText = tip.replace(/[.۔]$/, '')

  return (
    <div className="pointer-events-none fixed z-[500]" style={{ left: '2vh', top: '5.4vh' }}>
      <AnimatePresence>
        {visible && posture && (
          <motion.div
            key={since}
            data-testid="posture-chip"
            className="glass flex items-center"
            dir={urdu && tipText ? 'rtl' : 'ltr'}
            style={{
              gap: '0.8vh',
              padding: '0.7vh 1.4vh',
              borderRadius: '999px',
              fontSize: 'max(10px, 1.5vh)',
              color: 'var(--muted)',
            }}
            initial={{ opacity: 0, x: -12 }}
            animate={{ opacity: 1, x: 0 }}
            exit={{ opacity: 0, x: -8 }}
            transition={{ duration: 0.35 }}
          >
            <PersonStanding style={{ width: '1.8vh', height: '1.8vh', color: 'var(--accent)' }} />
            <span style={{ letterSpacing: '0.06em' }}>
              {urdu ? 'پوزیشن' : 'Posture'} <span style={{ color: 'var(--text)' }}>{posture.score}</span>
            </span>
            {tipText && (
              <>
                <span style={{ color: 'var(--faint)' }}>·</span>
                <span className={urdu ? 'urdu' : ''}>{tipText}</span>
              </>
            )}
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  )
}
