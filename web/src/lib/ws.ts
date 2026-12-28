import type { Role, ServerMsg } from './types'

export type EventListener = (topic: string, data: unknown, ts: number) => void
export type MessageListener = (msg: ServerMsg) => void
export type StatusListener = (status: 'connecting' | 'open' | 'closed') => void

const SUBSCRIBE_TOPICS = ['vision.*', 'voice.*', 'assistant.*', 'data.*', 'ui.*', 'system.*', 'alarm.*', 'fitness.*']

export function wsUrl(role: Role, token?: string): string {
  const proto = location.protocol === 'https:' ? 'wss' : 'ws'
  const params = new URLSearchParams({ role })
  if (token) params.set('token', token)
  return `${proto}://${location.host}/ws?${params.toString()}`
}

/** WebSocket client with reconnect/backoff and a tiny pub/sub for raw events. */
export class MirrorSocket {
  private ws: WebSocket | null = null
  private backoff = 500
  private closed = false
  private pingTimer: number | null = null
  private reconnectTimer: number | null = null
  private eventListeners = new Set<EventListener>()
  private messageListeners = new Set<MessageListener>()
  private statusListeners = new Set<StatusListener>()

  constructor(
    private role: Role,
    private token?: string,
  ) {}

  connect(): void {
    this.closed = false
    this.open()
  }

  close(): void {
    this.closed = true
    if (this.reconnectTimer) window.clearTimeout(this.reconnectTimer)
    if (this.pingTimer) window.clearInterval(this.pingTimer)
    this.ws?.close()
    this.ws = null
  }

  send(obj: Record<string, unknown>): boolean {
    if (this.ws && this.ws.readyState === WebSocket.OPEN) {
      this.ws.send(JSON.stringify(obj))
      return true
    }
    return false
  }

  onEvent(fn: EventListener): () => void {
    this.eventListeners.add(fn)
    return () => this.eventListeners.delete(fn)
  }

  onMessage(fn: MessageListener): () => void {
    this.messageListeners.add(fn)
    return () => this.messageListeners.delete(fn)
  }

  onStatus(fn: StatusListener): () => void {
    this.statusListeners.add(fn)
    return () => this.statusListeners.delete(fn)
  }

  private emitStatus(s: 'connecting' | 'open' | 'closed') {
    this.statusListeners.forEach((fn) => fn(s))
  }

  private open() {
    if (this.closed) return
    this.emitStatus('connecting')
    let ws: WebSocket
    try {
      ws = new WebSocket(wsUrl(this.role, this.token))
    } catch {
      this.scheduleReconnect()
      return
    }
    this.ws = ws

    ws.onopen = () => {
      this.backoff = 500
      this.emitStatus('open')
      this.send({ type: 'subscribe', topics: SUBSCRIBE_TOPICS })
      if (this.pingTimer) window.clearInterval(this.pingTimer)
      this.pingTimer = window.setInterval(() => this.send({ type: 'ping' }), 20000)
    }

    ws.onmessage = (ev) => {
      let msg: ServerMsg
      try {
        msg = JSON.parse(ev.data as string) as ServerMsg
      } catch {
        return
      }
      if (msg.type === 'event') {
        this.eventListeners.forEach((fn) => fn(msg.topic, msg.data, msg.ts))
      }
      this.messageListeners.forEach((fn) => fn(msg))
    }

    ws.onclose = () => {
      if (this.pingTimer) window.clearInterval(this.pingTimer)
      this.pingTimer = null
      this.emitStatus('closed')
      this.scheduleReconnect()
    }

    ws.onerror = () => {
      // onclose follows; nothing to do here
    }
  }

  private scheduleReconnect() {
    if (this.closed) return
    if (this.reconnectTimer) window.clearTimeout(this.reconnectTimer)
    this.reconnectTimer = window.setTimeout(() => this.open(), this.backoff)
    this.backoff = Math.min(10000, this.backoff * 2)
  }
}
