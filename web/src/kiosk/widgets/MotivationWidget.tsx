import { AnimatePresence, motion } from 'framer-motion'
import { useEffect, useState } from 'react'
import { MOTIVATION_LINES } from '../../lib/utils'

const ROTATE_MS = 30000

export function MotivationWidget() {
  const [i, setI] = useState(() => Math.floor(Math.random() * MOTIVATION_LINES.length))
  useEffect(() => {
    const t = window.setInterval(() => setI((n) => (n + 1) % MOTIVATION_LINES.length), ROTATE_MS)
    return () => window.clearInterval(t)
  }, [])
  return (
    <div className="flex h-full items-center justify-center text-center">
      <AnimatePresence mode="wait">
        <motion.span
          key={i}
          style={{
            fontSize: '40cqh',
            fontWeight: 300,
            letterSpacing: '0.02em',
            color: 'var(--muted)',
            textShadow: '0 2px 20px rgba(0,0,0,0.6)',
          }}
          initial={{ opacity: 0, y: 8, filter: 'blur(4px)' }}
          animate={{ opacity: 1, y: 0, filter: 'blur(0px)' }}
          exit={{ opacity: 0, y: -8, filter: 'blur(4px)' }}
          transition={{ duration: 0.8 }}
        >
          {MOTIVATION_LINES[i]}
        </motion.span>
      </AnimatePresence>
    </div>
  )
}
