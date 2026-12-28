import { AnimatePresence, motion } from 'framer-motion'
import { QRCodeSVG } from 'qrcode.react'
import { Smartphone } from 'lucide-react'
import { useEffect, useState } from 'react'
import { api } from '../lib/api'
import type { PairCode } from '../lib/types'
import { useMirror } from '../store'

const REFRESH_MS = 5 * 60 * 1000

export function PairingCard() {
  const show = useMirror((s) => s.showPairing)
  const [code, setCode] = useState<PairCode | null>(null)

  useEffect(() => {
    if (!show) return
    let cancelled = false
    const load = async () => {
      try {
        const c = await api.get<PairCode>('/api/pair/code')
        if (!cancelled) setCode(c)
      } catch {
        if (!cancelled) setCode(null)
      }
    }
    void load()
    const t = window.setInterval(load, REFRESH_MS)
    return () => {
      cancelled = true
      window.clearInterval(t)
    }
  }, [show])

  return (
    <div className="pointer-events-none fixed z-[550]" style={{ right: '3vh', bottom: '3vh' }}>
      <AnimatePresence>
        {show && (
          <motion.div
            className="glass flex items-center"
            style={{ padding: '1.6vh', gap: '1.6vh' }}
            initial={{ opacity: 0, y: 20, scale: 0.96 }}
            animate={{ opacity: 1, y: 0, scale: 1 }}
            exit={{ opacity: 0, y: 12, scale: 0.96 }}
            transition={{ duration: 0.4 }}
          >
            <div
              className="rounded-[1.2vh] bg-white"
              style={{ width: '13vh', height: '13vh', padding: '0.8vh', boxSizing: 'border-box' }}
            >
              {code ? (
                <QRCodeSVG value={code.url} size={256} level="M" style={{ width: '100%', height: '100%' }} />
              ) : (
                <div className="h-full w-full rounded-[0.8vh]" style={{ background: 'rgba(0,0,0,0.08)' }} />
              )}
            </div>
            <div className="flex flex-col" style={{ gap: '0.6vh', maxWidth: '20vh' }}>
              <div className="flex items-center" style={{ gap: '0.8vh', color: 'var(--accent)' }}>
                <Smartphone style={{ width: '2vh', height: '2vh' }} />
                <span style={{ fontSize: 'max(12px, 1.7vh)', fontWeight: 500 }}>Pair your phone</span>
              </div>
              <span style={{ fontSize: 'max(10px, 1.35vh)', color: 'var(--muted)', lineHeight: 1.4 }}>
                Scan to add notes, events and move widgets from your phone.
              </span>
              {code && (
                <span
                  style={{
                    fontSize: 'max(14px, 2.4vh)',
                    letterSpacing: '0.3em',
                    fontWeight: 500,
                    fontVariantNumeric: 'tabular-nums',
                  }}
                >
                  {code.code}
                </span>
              )}
            </div>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  )
}
