import { motion } from 'framer-motion'
import { useEffect, useRef, useState, type PointerEvent as ReactPointerEvent, type ReactNode } from 'react'
import { useMirror } from '../store'
import type { WidgetRect } from '../lib/types'

let zCounter = 10
export const nextZ = () => ++zCounter

interface Props {
  name: string
  rect: WidgetRect
  plain?: boolean
  children: ReactNode
}

/**
 * Absolutely positioned glass card. Position/size come from the normalised layout.
 * Mouse/touch dragging is for development; gesture dragging is handled by GestureController.
 */
export function WidgetFrame({ name, rect, plain, children }: Props) {
  const dragging = useMirror((s) => s.dragging === name)
  const focus = useMirror((s) => s.focus)
  const setWidgetRect = useMirror((s) => s.setWidgetRect)
  const saveWidgetRect = useMirror((s) => s.saveWidgetRect)
  const [z, setZ] = useState(() => nextZ())
  const [pointerDrag, setPointerDrag] = useState(false)
  const [focused, setFocused] = useState(false)
  const start = useRef<{ px: number; py: number; x: number; y: number; moved: boolean } | null>(null)

  // Raise when a gesture grabs us.
  useEffect(() => {
    if (dragging) setZ(nextZ())
  }, [dragging])

  // Brief highlight on ui.command focus_widget.
  useEffect(() => {
    if (focus?.widget !== name) return
    setFocused(true)
    setZ(nextZ())
    const t = window.setTimeout(() => setFocused(false), 1800)
    return () => window.clearTimeout(t)
  }, [focus, name])

  const onPointerDown = (e: ReactPointerEvent<HTMLDivElement>) => {
    if ((e.target as HTMLElement).closest('button, a, input, textarea')) return
    e.currentTarget.setPointerCapture(e.pointerId)
    start.current = { px: e.clientX, py: e.clientY, x: rect.x, y: rect.y, moved: false }
    setPointerDrag(true)
    setZ(nextZ())
  }
  const onPointerMove = (e: ReactPointerEvent<HTMLDivElement>) => {
    const s = start.current
    if (!s) return
    const dx = (e.clientX - s.px) / window.innerWidth
    const dy = (e.clientY - s.py) / window.innerHeight
    if (Math.abs(dx) > 0.002 || Math.abs(dy) > 0.002) s.moved = true
    setWidgetRect(name, { x: s.x + dx, y: s.y + dy })
  }
  const onPointerUp = () => {
    const s = start.current
    start.current = null
    setPointerDrag(false)
    if (s?.moved) saveWidgetRect(name)
  }

  const active = dragging || pointerDrag
  return (
    <motion.div
      data-widget={name}
      className={[
        'widget',
        plain ? 'plain' : 'glass',
        active ? 'dragging' : '',
        focused ? 'focused' : '',
      ].join(' ')}
      style={{
        left: `${rect.x * 100}%`,
        top: `${rect.y * 100}%`,
        width: `${rect.w * 100}%`,
        height: `${rect.h * 100}%`,
        zIndex: z,
      }}
      initial={{ opacity: 0, scale: 0.96, filter: 'blur(6px)' }}
      animate={{ opacity: 1, scale: active ? 1.015 : 1, filter: 'blur(0px)' }}
      exit={{ opacity: 0, scale: 0.96 }}
      transition={{ duration: 0.45, ease: [0.22, 1, 0.36, 1] }}
      onPointerDown={onPointerDown}
      onPointerMove={onPointerMove}
      onPointerUp={onPointerUp}
      onPointerCancel={onPointerUp}
    >
      <div className="widget-body">{children}</div>
    </motion.div>
  )
}
