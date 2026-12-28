import { useRef } from 'react'
import { useMirror } from '../store'
import { useSocketEvents } from './useSocketEvents'
import type { GestureData } from '../lib/types'

interface Grab {
  widget: string
  dx: number
  dy: number
  moved: boolean
}

/** Headless: turns vision.gesture events into widget drags using DOM hit-testing. */
export function GestureController() {
  const grab = useRef<Grab | null>(null)

  useSocketEvents((topic, data) => {
    if (topic !== 'vision.gesture') return
    const g = data as GestureData
    const store = useMirror.getState()
    const px = g.x * window.innerWidth
    const py = g.y * window.innerHeight

    switch (g.type) {
      case 'pinch_start': {
        const hit = document
          .elementsFromPoint(px, py)
          .map((el) => (el as HTMLElement).closest<HTMLElement>('[data-widget]'))
          .find((el): el is HTMLElement => !!el)
        if (!hit) {
          grab.current = null
          return
        }
        const widget = hit.dataset.widget!
        if (store.layout[widget]?.visible === false) return
        const r = hit.getBoundingClientRect()
        grab.current = { widget, dx: px - r.left, dy: py - r.top, moved: false }
        store.setDragging(widget)
        break
      }
      case 'drag_start':
      case 'drag_move': {
        const cur = grab.current
        if (!cur) return
        cur.moved = true
        store.setWidgetRect(cur.widget, {
          x: (px - cur.dx) / window.innerWidth,
          y: (py - cur.dy) / window.innerHeight,
        })
        break
      }
      case 'drag_end':
      case 'click': {
        const cur = grab.current
        grab.current = null
        store.setDragging(null)
        if (!cur) return
        if (cur.moved) store.saveWidgetRect(cur.widget)
        else useMirror.setState({ focus: { widget: cur.widget, at: Date.now() } })
        break
      }
      case 'swipe': {
        if (g.direction === 'left') store.advanceNews(1)
        else if (g.direction === 'right') store.advanceNews(-1)
        break
      }
      default:
        break
    }
  })

  return null
}
