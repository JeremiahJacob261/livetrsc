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

interface SessionTokenResponse {
  session_id: string
  websocket_url: string
}

const SERVER_EVENT_TYPES = new Set([
  'session.ready',
  'session.resumed',
  'session.paused',
  'asr.partial',
  'asr.final',
  'translation.partial',
  'translation.final',
  'metrics',
  'flow_control',
  'pong',
  'server.draining',
  'session.completed',
  'error',
])

const isServerEvent = (value: unknown): value is ServerEvent => {
  if (!value || typeof value !== 'object' || !('type' in value)) return false
  return SERVER_EVENT_TYPES.has(String((value as { type: unknown }).type))
}

export const normalizeBackendUrl = (configuredUrl: string): string => {
  const value = configuredUrl.trim()
  if (!value) throw new Error('No Modal backend URL is configured.')

  let url: URL
  try {
    url = new URL(value)
  } catch {
    throw new Error('The Modal backend URL is invalid.')
  }

  if (url.protocol === 'wss:') url.protocol = 'https:'
  else if (url.protocol === 'ws:') url.protocol = 'http:'
  else if (url.protocol !== 'https:' && url.protocol !== 'http:') {
    throw new Error('The Modal backend URL must use https:// or wss://.')
  }

  if (url.username || url.password) {
    throw new Error('The Modal backend URL must not contain credentials.')
  }

  return url.origin
}

const errorDetail = async (response: Response): Promise<string> => {
  try {
    const body: unknown = await response.json()
    if (body && typeof body === 'object' && 'detail' in body) {
      const detail = (body as { detail: unknown }).detail
      if (typeof detail === 'string' && detail) return detail
    }
  } catch {
    // The status text below is sufficient when Modal did not return JSON.
  }
  return response.statusText || `HTTP ${response.status}`
}

export const requestWebSocketUrl = async (
  configuredUrl: string,
  sessionId: string,
  signal?: AbortSignal,
): Promise<string> => {
  const backendUrl = normalizeBackendUrl(configuredUrl)
  const response = await fetch(`${backendUrl}/v1/sessions`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ session_id: sessionId }),
    credentials: 'omit',
    signal,
  })

  if (!response.ok) {
    throw new Error(`Session request failed: ${await errorDetail(response)}`)
  }

  const payload: unknown = await response.json()
  if (
    !payload ||
    typeof payload !== 'object' ||
    !('session_id' in payload) ||
    !('websocket_url' in payload) ||
    (payload as SessionTokenResponse).session_id !== sessionId ||
    typeof (payload as SessionTokenResponse).websocket_url !== 'string'
  ) {
    throw new Error('The backend returned an invalid session response.')
  }

  const websocketUrl = (payload as SessionTokenResponse).websocket_url
  let parsedWebSocketUrl: URL
  try {
    parsedWebSocketUrl = new URL(websocketUrl)
  } catch {
    throw new Error('The backend returned an invalid WebSocket URL.')
  }
  if (parsedWebSocketUrl.protocol !== 'wss:' && parsedWebSocketUrl.protocol !== 'ws:') {
    throw new Error('The backend returned an invalid WebSocket URL.')
  }

  return websocketUrl
}

export class WebSocketTransport implements StreamingTransport {
  private readonly configuredUrl: string
  private socket: WebSocket | null = null
  private requestController: AbortController | null = null
  private requestTimeout: ReturnType<typeof setTimeout> | null = null
  private heartbeat: ReturnType<typeof setInterval> | null = null
  private closedIntentionally = false
  private connectionId = 0

  constructor(configuredUrl: string) {
    this.configuredUrl = configuredUrl
  }

  connect(startMessage: StartMessage, callbacks: TransportCallbacks): void {
    this.closedIntentionally = false
    const connectionId = ++this.connectionId
    let notifiedClosed = false
    const notifyClosed = (reason?: string) => {
      if (notifiedClosed || this.closedIntentionally || connectionId !== this.connectionId) return
      notifiedClosed = true
      this.clearHeartbeat()
      callbacks.onState('closed', reason)
    }

    const controller = new AbortController()
    this.requestController = controller
    this.requestTimeout = setTimeout(() => controller.abort(), 10_000)

    void requestWebSocketUrl(this.configuredUrl, startMessage.session_id, controller.signal)
      .then((url) => {
        this.clearRequest()
        if (this.closedIntentionally || connectionId !== this.connectionId) return

        const socket = new WebSocket(url)
        this.socket = socket
        socket.binaryType = 'arraybuffer'

        socket.onopen = () => {
          if (this.closedIntentionally || connectionId !== this.connectionId) {
            socket.close(1000, 'Connection superseded')
            return
          }
          socket.send(JSON.stringify(startMessage))
          this.heartbeat = setInterval(() => {
            this.sendControl({ type: 'ping', timestamp: Date.now() })
          }, 10_000)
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
      })
      .catch((error: unknown) => {
        this.clearRequest()
        if (this.closedIntentionally || connectionId !== this.connectionId) return
        const reason =
          error instanceof DOMException && error.name === 'AbortError'
            ? 'The backend session request timed out.'
            : error instanceof Error
              ? error.message
              : 'The backend session request failed.'
        notifyClosed(reason)
      })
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
    this.connectionId += 1
    this.clearRequest()
    this.clearHeartbeat()
    if (this.socket && this.socket.readyState < WebSocket.CLOSING) {
      this.socket.close(1000, 'Client ended the session')
    }
    this.socket = null
  }

  private clearRequest(): void {
    if (this.requestTimeout) clearTimeout(this.requestTimeout)
    this.requestTimeout = null
    this.requestController?.abort()
    this.requestController = null
  }

  private clearHeartbeat(): void {
    if (this.heartbeat) clearInterval(this.heartbeat)
    this.heartbeat = null
  }
}
