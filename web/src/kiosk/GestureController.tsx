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

/** Top-most clickable element (button or [data-gesture-click]) under a screen point. */
function clickableAt(px: number, py: number): HTMLElement | null {
  for (const el of document.elementsFromPoint(px, py)) {
    const hit = (el as HTMLElement).closest<HTMLElement>('button, [data-gesture-click]')
    if (hit) return hit
  }
  return null
}

/** A widget whose body opts into taps (data-gesture-click on its root) reacts to a pinch-click anywhere on the card. */
function widgetTapTarget(px: number, py: number): HTMLElement | null {
  for (const el of document.elementsFromPoint(px, py)) {
    const frame = (el as HTMLElement).closest<HTMLElement>('[data-widget]')
    if (frame) return frame.querySelector<HTMLElement>(':scope > .widget-body > [data-gesture-click]')
  }
  return null
}

/** Headless: turns vision.gesture events into widget drags and clicks using DOM hit-testing. */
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
        if (g.type === 'click' && !cur?.moved) {
          // Pinch-release without movement: press whatever is under the cursor (overlay buttons,
          // the music card…), otherwise just highlight the widget.
          const target = clickableAt(px, py) ?? widgetTapTarget(px, py)
          if (target) {
            target.click()
            return
          }
        }
        if (!cur) return
        if (cur.moved) store.saveWidgetRect(cur.widget)
        else useMirror.setState({ focus: { widget: cur.widget, at: Date.now() } })
        break
      }
      case 'swipe': {
        const musicPlaying = store.music?.state === 'playing'
        if (g.direction === 'left') musicPlaying ? store.command('music_next') : store.advanceNews(1)
        else if (g.direction === 'right') musicPlaying ? store.command('music_prev') : store.advanceNews(-1)
        break
      }
      default:
        break
    }
  })

  return null
}
