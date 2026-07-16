import { useCallback, useEffect, useReducer, useRef, useState } from 'react'
import { APP_CONFIG, type LanguageCode } from '../config'
import { MockTransport } from '../lib/mockTransport'
import { WebSocketTransport, type StreamingTransport } from '../lib/socket'
import {
  initialTranscriptState,
  selectOrderedTranslations,
  transcriptReducer,
} from '../lib/transcriptReducer'
import type {
  ConnectionStatus,
  ServerEvent,
  SessionError,
  SessionStatus,
  StartMessage,
} from '../types/protocol'
import { AudioCaptureError, useAudioCapture } from './useAudioCapture'

const createSessionId = (): string => {
  if (typeof crypto.randomUUID === 'function') return crypto.randomUUID()
  return `${Date.now()}-${Math.random().toString(36).slice(2)}`
}

const captureErrorDetails = (error: AudioCaptureError): SessionError => {
  switch (error.kind) {
    case 'microphone-denied':
      return {
        kind: error.kind,
        message: 'Microphone access is blocked.',
        action: 'Allow microphone access in your browser settings, then try again.',
      }
    case 'no-microphone':
      return {
        kind: error.kind,
        message: 'No microphone was found.',
        action: 'Connect a microphone and try again.',
      }
    case 'unsupported-browser':
      return {
        kind: error.kind,
        message: 'Live audio is not supported in this browser.',
        action: 'Use a current version of Chrome, Edge, Firefox, or Safari.',
      }
    default:
      return {
        kind: 'audio-worklet-error',
        message: 'The microphone could not be prepared for streaming.',
        action: 'Reload the page and try again. If it persists, use another browser.',
      }
  }
}

const failureStatus = (error: AudioCaptureError): SessionStatus => {
  if (error.kind === 'microphone-denied') return 'microphone-denied'
  if (error.kind === 'no-microphone') return 'no-microphone'
  if (error.kind === 'unsupported-browser') return 'unsupported-browser'
  return 'audio-worklet-error'
}

interface UseStreamingSessionOptions {
  sourceLanguage: LanguageCode
  targetLanguage: LanguageCode
}

export function useStreamingSession({
  sourceLanguage,
  targetLanguage,
}: UseStreamingSessionOptions) {
  const [sessionStatus, setSessionStatus] = useState<SessionStatus>('idle')
  const [connectionStatus, setConnectionStatus] = useState<ConnectionStatus>('offline')
  const [error, setError] = useState<SessionError | null>(null)
  const [latencyMs, setLatencyMs] = useState<number | null>(null)
  const [elapsedSeconds, setElapsedSeconds] = useState(0)
  const [transcript, dispatch] = useReducer(transcriptReducer, initialTranscriptState)

  const transportRef = useRef<StreamingTransport | null>(null)
  const startMessageRef = useRef<StartMessage | null>(null)
  const activeRef = useRef(false)
  const intentionalCloseRef = useRef(false)
  const desiredPausedRef = useRef(false)
  const reconnectAttemptsRef = useRef(0)
  const reconnectTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null)
  const readyTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null)
  const mountedRef = useRef(true)
  const lastFailureRef = useRef<'websocket-failed' | 'backend-timeout'>('websocket-failed')
  const connectRef = useRef<(isReconnect: boolean) => void>(() => undefined)
  const scheduleReconnectRef = useRef<(reason?: string) => void>(() => undefined)

  const handleAudioFrame = useCallback((frame: ArrayBuffer) => {
    transportRef.current?.sendAudio(frame)
  }, [])
  const {
    start: startAudio,
    stop: stopAudio,
    setEnabled: setAudioEnabled,
    level,
  } = useAudioCapture({ onAudioFrame: handleAudioFrame })

  const clearTimers = useCallback(() => {
    if (reconnectTimerRef.current) clearTimeout(reconnectTimerRef.current)
    if (readyTimerRef.current) clearTimeout(readyTimerRef.current)
    reconnectTimerRef.current = null
    readyTimerRef.current = null
  }, [])

  const failConnection = useCallback(async () => {
    activeRef.current = false
    intentionalCloseRef.current = true
    clearTimers()
    transportRef.current?.close()
    transportRef.current = null
    setAudioEnabled(false)
    await stopAudio()
    setConnectionStatus('error')
    setSessionStatus('backend-error')

    if (lastFailureRef.current === 'backend-timeout') {
      setError({
        kind: 'backend-timeout',
        message: 'The transcription service did not become ready in time.',
        action: 'Check the backend status and try starting a new session.',
      })
    } else {
      setError({
        kind: 'websocket-failed',
        message: 'The live connection could not be restored.',
        action: 'Check your connection and the WebSocket endpoint, then try again.',
      })
    }
  }, [clearTimers, setAudioEnabled, stopAudio])

  const handleServerEvent = useCallback(
    (event: ServerEvent) => {
      if (event.type === 'session.ready') {
        if (readyTimerRef.current) clearTimeout(readyTimerRef.current)
        readyTimerRef.current = null
        reconnectAttemptsRef.current = 0
        setConnectionStatus('connected')
        setError(null)
        if (desiredPausedRef.current) {
          transportRef.current?.sendControl({ type: 'pause' })
          setAudioEnabled(false)
          setSessionStatus('paused')
        } else {
          setAudioEnabled(true)
          setSessionStatus('listening')
        }
        return
      }

      if (event.type === 'metrics') {
        setLatencyMs(event.total_ms)
        return
      }

      if (event.type === 'error') {
        activeRef.current = false
        intentionalCloseRef.current = true
        clearTimers()
        transportRef.current?.close()
        transportRef.current = null
        setAudioEnabled(false)
        void stopAudio()
        setConnectionStatus('error')
        setSessionStatus('backend-error')
        setError({
          kind: 'server-error',
          message: event.message || 'The transcription service reported an error.',
          action: 'Stop the session and try again. Contact the backend operator if it repeats.',
        })
        return
      }

      dispatch({ type: 'server-event', event })
      if (event.type === 'asr.partial' && event.latency_ms) setLatencyMs(event.latency_ms)
    },
    [clearTimers, setAudioEnabled, stopAudio],
  )

  const connectTransport = useCallback(
    (isReconnect: boolean) => {
      const startMessage = startMessageRef.current
      if (!activeRef.current || !startMessage) return

      intentionalCloseRef.current = false
      setConnectionStatus(isReconnect ? 'reconnecting' : 'connecting')
      setSessionStatus(isReconnect ? 'reconnecting' : 'connecting')
      setAudioEnabled(false)

      const transport: StreamingTransport = APP_CONFIG.useMockBackend
        ? new MockTransport()
        : new WebSocketTransport(APP_CONFIG.backendUrl)
      transportRef.current = transport

      transport.connect(startMessage, {
        onEvent: handleServerEvent,
        onState: (state, reason) => {
          if (transportRef.current !== transport) return
          if (state === 'open') {
            setConnectionStatus('connected')
            lastFailureRef.current = 'backend-timeout'
            readyTimerRef.current = setTimeout(() => {
              if (transportRef.current !== transport || !activeRef.current) return
              lastFailureRef.current = 'backend-timeout'
              transport.close()
              scheduleReconnectRef.current('The backend did not confirm readiness.')
            }, APP_CONFIG.readyTimeoutMs)
            return
          }
          if (!intentionalCloseRef.current && activeRef.current) {
            lastFailureRef.current = 'websocket-failed'
            scheduleReconnectRef.current(reason)
          }
        },
      })
    },
    [handleServerEvent, setAudioEnabled],
  )

  const scheduleReconnect = useCallback(
    () => {
      if (!activeRef.current || intentionalCloseRef.current || reconnectTimerRef.current) return
      if (readyTimerRef.current) clearTimeout(readyTimerRef.current)
      readyTimerRef.current = null
      transportRef.current?.close()
      transportRef.current = null
      setAudioEnabled(false)
      setConnectionStatus('reconnecting')
      setSessionStatus('reconnecting')

      if (reconnectAttemptsRef.current >= APP_CONFIG.maxReconnectAttempts) {
        void failConnection()
        return
      }

      const attempt = reconnectAttemptsRef.current
      reconnectAttemptsRef.current += 1
      const baseDelay = Math.min(500 * 2 ** attempt, 8_000)
      const jitteredDelay = Math.round(baseDelay * (0.8 + Math.random() * 0.4))
      reconnectTimerRef.current = setTimeout(() => {
        reconnectTimerRef.current = null
        connectRef.current(true)
      }, jitteredDelay)
    },
    [failConnection, setAudioEnabled],
  )

  useEffect(() => {
    connectRef.current = connectTransport
    scheduleReconnectRef.current = scheduleReconnect
  }, [connectTransport, scheduleReconnect])

  const start = useCallback(async () => {
    if (activeRef.current) return
    setError(null)
    setLatencyMs(null)
    setElapsedSeconds(0)
    dispatch({ type: 'clear' })
    setSessionStatus('requesting-permission')

    if (!APP_CONFIG.useMockBackend && !APP_CONFIG.backendUrl) {
      setConnectionStatus('error')
      setSessionStatus('backend-error')
      setError({
        kind: 'websocket-failed',
        message: 'No Modal backend endpoint is configured.',
        action: 'Set VITE_MODAL_API_URL and restart the application.',
      })
      return
    }

    try {
      await startAudio()
      if (!mountedRef.current) {
        await stopAudio()
        return
      }
    } catch (unknownError) {
      const captureError =
        unknownError instanceof AudioCaptureError
          ? unknownError
          : new AudioCaptureError('audio-worklet-error', 'Audio initialization failed.')
      setSessionStatus(failureStatus(captureError))
      setConnectionStatus('offline')
      setError(captureErrorDetails(captureError))
      return
    }

    activeRef.current = true
    intentionalCloseRef.current = false
    desiredPausedRef.current = false
    reconnectAttemptsRef.current = 0
    startMessageRef.current = {
      type: 'start',
      protocol_version: 1,
      session_id: createSessionId(),
      source_lang: sourceLanguage,
      target_lang: targetLanguage,
      sample_rate: 16_000,
      encoding: 'pcm_s16le',
    }
    connectTransport(false)
  }, [connectTransport, sourceLanguage, startAudio, stopAudio, targetLanguage])

  const pause = useCallback(() => {
    if (sessionStatus !== 'listening') return
    desiredPausedRef.current = true
    transportRef.current?.sendControl({ type: 'pause' })
    setAudioEnabled(false)
    setSessionStatus('paused')
  }, [sessionStatus, setAudioEnabled])

  const resume = useCallback(() => {
    if (sessionStatus !== 'paused') return
    desiredPausedRef.current = false
    transportRef.current?.sendControl({ type: 'resume' })
    setAudioEnabled(true)
    setSessionStatus('listening')
  }, [sessionStatus, setAudioEnabled])

  const stop = useCallback(async () => {
    if (!activeRef.current) return
    activeRef.current = false
    intentionalCloseRef.current = true
    clearTimers()
    transportRef.current?.sendControl({ type: 'stop' })
    transportRef.current?.close()
    transportRef.current = null
    setAudioEnabled(false)
    await stopAudio()
    setConnectionStatus('offline')
    setSessionStatus('completed')
  }, [clearTimers, setAudioEnabled, stopAudio])

  const clear = useCallback(() => {
    if (activeRef.current) return
    dispatch({ type: 'clear' })
    setElapsedSeconds(0)
    setLatencyMs(null)
    setError(null)
    setConnectionStatus('offline')
    setSessionStatus('idle')
  }, [])

  useEffect(() => {
    if (sessionStatus !== 'listening') return
    const timer = setInterval(() => setElapsedSeconds((seconds) => seconds + 1), 1_000)
    return () => clearInterval(timer)
  }, [sessionStatus])

  useEffect(
    () => {
      mountedRef.current = true
      return () => {
        mountedRef.current = false
        activeRef.current = false
        intentionalCloseRef.current = true
        clearTimers()
        transportRef.current?.close()
        setAudioEnabled(false)
      }
    },
    [clearTimers, setAudioEnabled],
  )

  const translations = selectOrderedTranslations(transcript)
  const isActive = [
    'requesting-permission',
    'connecting',
    'listening',
    'paused',
    'reconnecting',
  ].includes(sessionStatus)

  return {
    sessionStatus,
    connectionStatus,
    error,
    latencyMs,
    elapsedSeconds,
    transcript,
    translations,
    level,
    isActive,
    start,
    pause,
    resume,
    stop,
    clear,
  }
}
