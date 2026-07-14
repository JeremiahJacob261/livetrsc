import type { LanguageCode } from '../config'

export interface StartMessage {
  type: 'start'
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

export type ServerEvent =
  | { type: 'session.ready' }
  | { type: 'asr.partial'; text: string; revision: number; latency_ms: number }
  | {
      type: 'asr.final'
      text: string
      segment_id: string
      start_ms: number
      end_ms: number
    }
  | { type: 'translation.partial'; text: string; revision: number }
  | { type: 'translation.final'; text: string; segment_id: string }
  | {
      type: 'metrics'
      network_ms: number
      asr_ms: number
      mt_ms: number
      total_ms: number
    }
  | { type: 'error'; code: string; message: string }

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
