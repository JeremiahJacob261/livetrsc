import type { StartMessage, ClientControlMessage, ServerEvent } from '../types/protocol'

export type TransportState = 'open' | 'closed'

export interface TransportCallbacks {
  onEvent: (event: ServerEvent) => void
  onState: (state: TransportState, reason?: string) => void
}

export interface StreamingTransport {
  connect: (startMessage: StartMessage, callbacks: TransportCallbacks) => void
  sendAudio: (frame: ArrayBuffer) => boolean
  sendControl: (message: ClientControlMessage) => boolean
  close: () => void
}

const isServerEvent = (value: unknown): value is ServerEvent => {
  if (!value || typeof value !== 'object' || !('type' in value)) return false
  const type = (value as { type: unknown }).type
  return (
    type === 'session.ready' ||
    type === 'asr.partial' ||
    type === 'asr.final' ||
    type === 'translation.partial' ||
    type === 'translation.final' ||
    type === 'metrics' ||
    type === 'error'
  )
}

export class WebSocketTransport implements StreamingTransport {
  private socket: WebSocket | null = null
  private closedIntentionally = false

  constructor(private readonly url: string) {}

  connect(startMessage: StartMessage, callbacks: TransportCallbacks): void {
    this.closedIntentionally = false
    let notifiedClosed = false
    const notifyClosed = (reason?: string) => {
      if (notifiedClosed || this.closedIntentionally) return
      notifiedClosed = true
      callbacks.onState('closed', reason)
    }

    try {
      const socket = new WebSocket(this.url)
      this.socket = socket
      socket.binaryType = 'arraybuffer'

      socket.onopen = () => {
        socket.send(JSON.stringify(startMessage))
        callbacks.onState('open')
      }
      socket.onmessage = (message) => {
        if (typeof message.data !== 'string') return
        try {
          const event: unknown = JSON.parse(message.data)
          if (isServerEvent(event)) callbacks.onEvent(event)
        } catch {
          callbacks.onEvent({
            type: 'error',
            code: 'INVALID_SERVER_MESSAGE',
            message: 'The server returned an unreadable message.',
          })
        }
      }
      socket.onerror = () => notifyClosed('The WebSocket connection failed.')
      socket.onclose = (event) =>
        notifyClosed(event.reason || `The connection closed (code ${event.code}).`)
    } catch {
      notifyClosed('The WebSocket endpoint could not be opened.')
    }
  }

  sendAudio(frame: ArrayBuffer): boolean {
    if (!this.socket || this.socket.readyState !== WebSocket.OPEN) return false
    this.socket.send(frame)
    return true
  }

  sendControl(message: ClientControlMessage): boolean {
    if (!this.socket || this.socket.readyState !== WebSocket.OPEN) return false
    this.socket.send(JSON.stringify(message))
    return true
  }

  close(): void {
    this.closedIntentionally = true
    if (this.socket && this.socket.readyState < WebSocket.CLOSING) {
      this.socket.close(1000, 'Client ended the session')
    }
    this.socket = null
  }
}
