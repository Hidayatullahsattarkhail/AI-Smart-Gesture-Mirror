import { AnimatePresence, motion } from 'framer-motion'
import { useMirror } from '../store'

export function Toasts() {
  const toasts = useMirror((s) => s.toasts)
  return (
    <div
      className="pointer-events-none fixed z-[700] flex flex-col items-end"
      style={{ right: '3vh', top: '3vh', gap: '1vh' }}
    >
      <AnimatePresence>
        {toasts.map((t) => (
          <motion.div
            key={t.id}
            className="glass glass-strong"
            style={{ padding: '1.1vh 1.8vh', fontSize: 'max(12px, 1.7vh)', maxWidth: '36vw' }}
            initial={{ opacity: 0, x: 30 }}
            animate={{ opacity: 1, x: 0 }}
            exit={{ opacity: 0, x: 20 }}
            transition={{ duration: 0.3 }}
          >
            {t.text}
          </motion.div>
        ))}
      </AnimatePresence>
    </div>
  )
}
