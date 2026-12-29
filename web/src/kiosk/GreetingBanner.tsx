import { AnimatePresence, motion } from 'framer-motion'
import { useEffect, useState } from 'react'
import { selectLanguage, useMirror } from '../store'
import { greetingFor } from '../lib/utils'

const SHOW_MS = 6000

export function GreetingBanner() {
  const identity = useMirror((s) => s.identity)
  const language = useMirror(selectLanguage)
  const [visible, setVisible] = useState(false)

  useEffect(() => {
    if (!identity) return
    setVisible(true)
    const t = window.setTimeout(() => setVisible(false), SHOW_MS)
    return () => window.clearTimeout(t)
  }, [identity])

  const urdu = language === 'ur'
  return (
    <div className="pointer-events-none fixed inset-x-0 z-[500] flex justify-center" style={{ top: '2.2vh' }}>
      <AnimatePresence>
        {visible && identity && (
          <motion.div
            key={identity.at}
            dir={urdu ? 'rtl' : 'ltr'}
            className={urdu ? 'urdu' : ''}
            style={{
              fontSize: 'max(1.2rem, 3.4vh)',
              fontWeight: 300,
              letterSpacing: urdu ? 0 : '0.01em',
              textShadow: '0 2px 24px rgba(0,0,0,0.7)',
            }}
            initial={{ opacity: 0, y: -18, filter: 'blur(8px)' }}
            animate={{ opacity: 1, y: 0, filter: 'blur(0px)' }}
            exit={{ opacity: 0, y: -12, filter: 'blur(6px)' }}
            transition={{ duration: 0.6, ease: [0.22, 1, 0.36, 1] }}
          >
            {greetingFor(new Date(), urdu ? 'ur' : 'en')}
            {urdu ? '، ' : ', '}
            <span className="accent-text" style={{ fontWeight: 500 }}>
              {identity.name}
            </span>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  )
}
