import type { StartMessage, ClientControlMessage, ServerEvent } from '../types/protocol'
import type { StreamingTransport, TransportCallbacks } from './socket'

interface MockSession {
  audioMs: number
  step: number
  didDisconnect: boolean
}

const sessions = new Map<string, MockSession>()

const SCRIPT: Array<{ at: number; event: ServerEvent }> = [
  {
    at: 400,
    event: { type: 'asr.partial', text: 'Good', revision: 1, latency_ms: 310 },
  },
  {
    at: 900,
    event: { type: 'asr.partial', text: 'Good morning', revision: 2, latency_ms: 350 },
  },
  {
    at: 1_200,
    event: { type: 'translation.partial', text: 'Ẹ káà', revision: 1 },
  },
  {
    at: 1_700,
    event: { type: 'translation.partial', text: 'Ẹ káàárọ̀', revision: 2 },
  },
  {
    at: 2_000,
    event: {
      type: 'asr.final',
      text: 'Good morning.',
      segment_id: 'mock-segment-1',
      start_ms: 0,
      end_ms: 2_000,
    },
  },
  {
    at: 2_350,
    event: {
      type: 'translation.final',
      text: 'Ẹ káàárọ̀.',
      segment_id: 'mock-segment-1',
    },
  },
  {
    at: 3_000,
    event: { type: 'asr.partial', text: 'How are', revision: 1, latency_ms: 330 },
  },
  {
    at: 3_550,
    event: { type: 'asr.partial', text: 'How are you today?', revision: 2, latency_ms: 390 },
  },
  {
    at: 4_100,
    event: { type: 'translation.partial', text: 'Báwo ni', revision: 1 },
  },
  {
    at: 4_700,
    event: { type: 'translation.partial', text: 'Báwo ni nǹkan lónìí?', revision: 2 },
  },
  {
    at: 5_100,
    event: {
      type: 'asr.final',
      text: 'How are you today?',
      segment_id: 'mock-segment-2',
      start_ms: 2_000,
      end_ms: 5_100,
    },
  },
  {
    at: 5_450,
    event: {
      type: 'translation.final',
      text: 'Báwo ni nǹkan lónìí?',
      segment_id: 'mock-segment-2',
    },
  },
]

const localizeScript = (event: ServerEvent, message: StartMessage): ServerEvent => {
  if (message.source_lang === 'en') return event
  const replacements: Record<string, string> = {
    Good: 'Ẹ káà',
    'Good morning': 'Ẹ káàárọ̀',
    'Ẹ káà': 'Good',
    'Ẹ káàárọ̀': 'Good morning',
    'Good morning.': 'Ẹ káàárọ̀.',
    'Ẹ káàárọ̀.': 'Good morning.',
    'How are': 'Báwo ni',
    'How are you today?': 'Báwo ni nǹkan lónìí?',
    'Báwo ni': 'How are',
    'Báwo ni nǹkan lónìí?': 'How are you today?',
  }
  if ('text' in event) return { ...event, text: replacements[event.text] ?? event.text }
  return event
}

export class MockTransport implements StreamingTransport {
  private callbacks: TransportCallbacks | null = null
  private session: MockSession | null = null
  private startMessage: StartMessage | null = null
  private timers = new Set<ReturnType<typeof setTimeout>>()
  private interval: ReturnType<typeof setInterval> | null = null
  private open = false
  private paused = false

  connect(startMessage: StartMessage, callbacks: TransportCallbacks): void {
    this.callbacks = callbacks
    this.startMessage = startMessage
    this.session = sessions.get(startMessage.session_id) ?? {
      audioMs: 0,
      step: 0,
      didDisconnect: false,
    }
    sessions.set(startMessage.session_id, this.session)

    this.addTimer(() => {
      this.open = true
      callbacks.onState('open')
    }, 450)
    this.addTimer(() => {
      if (!this.open) return
      callbacks.onEvent({ type: 'session.ready' })
      this.startEventLoop()
    }, 750)
  }

  private addTimer(callback: () => void, delay: number): void {
    const timer = setTimeout(() => {
      this.timers.delete(timer)
      callback()
    }, delay)
    this.timers.add(timer)
  }

  private startEventLoop(): void {
    this.interval = setInterval(() => {
      if (!this.open || !this.session || !this.callbacks || !this.startMessage) return

      while (
        this.session.step < SCRIPT.length &&
        this.session.audioMs >= SCRIPT[this.session.step].at
      ) {
        const item = SCRIPT[this.session.step]
        this.callbacks.onEvent(localizeScript(item.event, this.startMessage))
        this.session.step += 1
      }

      if (!this.session.didDisconnect && this.session.audioMs >= 2_800) {
        this.session.didDisconnect = true
        this.simulateDisconnect()
        return
      }

      this.callbacks.onEvent({
        type: 'metrics',
        network_ms: 64,
        asr_ms: 326,
        mt_ms: 88,
        total_ms: 478,
      })
    }, 500)
  }

  private simulateDisconnect(): void {
    this.open = false
    if (this.interval) clearInterval(this.interval)
    this.interval = null
    this.callbacks?.onState('closed', 'Mock network interruption')
  }

  sendAudio(frame: ArrayBuffer): boolean {
    if (!this.open || this.paused || !this.session) return false
    this.session.audioMs += (frame.byteLength / (16_000 * 2)) * 1_000
    return true
  }

  sendControl(message: ClientControlMessage): boolean {
    if (!this.open) return false
    if (message.type === 'pause') this.paused = true
    if (message.type === 'resume') this.paused = false
    if (message.type === 'stop' && this.startMessage) {
      sessions.delete(this.startMessage.session_id)
    }
    return true
  }

  close(): void {
    this.open = false
    this.timers.forEach(clearTimeout)
    this.timers.clear()
    if (this.interval) clearInterval(this.interval)
    this.interval = null
  }
}
