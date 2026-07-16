import type { LanguageCode } from '../config'

export interface StartMessage {
  type: 'start'
  protocol_version: 1
  session_id: string
  source_lang: LanguageCode
  target_lang: LanguageCode
  sample_rate: 16000
  encoding: 'pcm_s16le'
}

export type ClientControlMessage =
  | { type: 'pause' }
  | { type: 'resume' }
  | { type: 'stop' }
  | { type: 'ping'; timestamp: number }

export type ServerEvent =
  | { type: 'session.ready'; event_id?: number }
  | { type: 'session.resumed'; event_id?: number }
  | { type: 'session.paused'; event_id?: number }
  | { type: 'asr.partial'; text: string; revision: number; latency_ms: number; event_id?: number }
  | {
      type: 'asr.final'
      text: string
      segment_id: string
      start_ms: number
      end_ms: number
      event_id?: number
    }
  | { type: 'translation.partial'; text: string; revision: number; event_id?: number }
  | { type: 'translation.final'; text: string; segment_id: string; event_id?: number }
  | {
      type: 'metrics'
      network_ms: number | null
      asr_ms: number
      mt_ms: number
      total_ms: number
      event_id?: number
    }
  | { type: 'flow_control'; action: string; buffered_ms: number; event_id?: number }
  | { type: 'pong'; timestamp: number; event_id?: number }
  | { type: 'server.draining'; reconnect: true; event_id?: number }
  | { type: 'session.completed'; event_id?: number }
  | { type: 'error'; code: string; message: string; retryable?: boolean; event_id?: number }

export type ConnectionStatus =
  | 'offline'
  | 'connecting'
  | 'connected'
  | 'reconnecting'
  | 'error'

export type SessionStatus =
  | 'idle'
  | 'requesting-permission'
  | 'connecting'
  | 'listening'
  | 'paused'
  | 'reconnecting'
  | 'microphone-denied'
  | 'no-microphone'
  | 'unsupported-browser'
  | 'audio-worklet-error'
  | 'backend-error'
  | 'completed'

export interface SessionError {
  kind:
    | 'microphone-denied'
    | 'no-microphone'
    | 'websocket-failed'
    | 'backend-timeout'
    | 'unsupported-browser'
    | 'audio-worklet-error'
    | 'server-error'
  message: string
  action: string
}
