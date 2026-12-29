import { useEffect, useRef } from 'react'
import { useMirror } from '../store'
import type { EventListener } from '../lib/ws'

/** Subscribe to raw bus events (cursor, gestures…) without re-rendering through the store. */
export function useSocketEvents(handler: EventListener): void {
  const socket = useMirror((s) => s.socket)
  const ref = useRef(handler)
  ref.current = handler
  useEffect(() => {
    if (!socket) return
    return socket.onEvent((topic, data, ts) => ref.current(topic, data, ts))
  }, [socket])
}
