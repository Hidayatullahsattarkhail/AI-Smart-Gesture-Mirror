import { motion, useMotionValue, useSpring } from 'framer-motion'
import { useEffect, useRef, useState } from 'react'
import { useSocketEvents } from './useSocketEvents'
import type { CursorData, GestureData, HandData } from '../lib/types'

const HIDE_AFTER_MS = 3000

/** Ring that follows the hand. Driven directly by socket events (no store round-trip at 30 Hz). */
export function VirtualCursor() {
  const x = useMotionValue(window.innerWidth / 2)
  const y = useMotionValue(window.innerHeight / 2)
  const sx = useSpring(x, { stiffness: 520, damping: 38, mass: 0.5 })
  const sy = useSpring(y, { stiffness: 520, damping: 38, mass: 0.5 })
  const [visible, setVisible] = useState(false)
  const [pinching, setPinching] = useState(false)
  const hideTimer = useRef<number | null>(null)

  const poke = () => {
    setVisible(true)
    if (hideTimer.current) window.clearTimeout(hideTimer.current)
    hideTimer.current = window.setTimeout(() => setVisible(false), HIDE_AFTER_MS)
  }

  useSocketEvents((topic, data) => {
    if (topic === 'vision.cursor') {
      const c = data as CursorData
      x.set(c.x * window.innerWidth)
      y.set(c.y * window.innerHeight)
      poke()
    } else if (topic === 'vision.gesture') {
      const g = data as GestureData
      if (g.type === 'pinch_start') setPinching(true)
      else if (g.type === 'drag_end' || g.type === 'click') setPinching(false)
      poke()
    } else if (topic === 'vision.hand') {
      if (!(data as HandData).visible) {
        setVisible(false)
        setPinching(false)
      }
    }
  })

  useEffect(() => () => {
    if (hideTimer.current) window.clearTimeout(hideTimer.current)
  }, [])

  return (
    <motion.div
      className="pointer-events-none fixed left-0 top-0 z-[1000]"
      style={{ x: sx, y: sy, translateX: '-50%', translateY: '-50%' }}
      animate={{ opacity: visible ? 1 : 0, scale: visible ? (pinching ? 0.72 : 1) : 0.4 }}
      transition={{ duration: 0.18 }}
    >
      <div
        className="relative rounded-full"
        style={{
          width: '4.5vh',
          height: '4.5vh',
          border: `0.35vh solid ${pinching ? 'var(--danger)' : 'rgba(255,255,255,0.95)'}`,
          boxShadow: pinching
            ? '0 0 2.5vh var(--danger), inset 0 0 1vh rgba(251,113,133,0.5)'
            : '0 0 2.5vh var(--glow), 0 0 0.6vh rgba(255,255,255,0.6)',
          background: pinching ? 'rgba(251,113,133,0.25)' : 'rgba(255,255,255,0.06)',
          transition: 'border-color 150ms, box-shadow 150ms, background 150ms',
        }}
      >
        <div
          className="absolute left-1/2 top-1/2 rounded-full"
          style={{
            width: '0.9vh',
            height: '0.9vh',
            transform: 'translate(-50%, -50%)',
            background: pinching ? 'var(--danger)' : 'var(--accent)',
          }}
        />
      </div>
    </motion.div>
  )
}
