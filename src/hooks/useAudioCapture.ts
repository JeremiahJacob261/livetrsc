import { useCallback, useEffect, useRef, useState } from 'react'
import { APP_CONFIG } from '../config'
import { isAudioCaptureSupported } from '../lib/audio'

export type AudioCaptureFailure =
  | 'microphone-denied'
  | 'no-microphone'
  | 'unsupported-browser'
  | 'audio-worklet-error'

export class AudioCaptureError extends Error {
  constructor(readonly kind: AudioCaptureFailure, message: string) {
    super(message)
    this.name = 'AudioCaptureError'
  }
}

interface AudioCaptureOptions {
  onAudioFrame: (frame: ArrayBuffer) => void
}

interface WorkletMessage {
  type: 'audio' | 'level'
  buffer?: ArrayBuffer
  value?: number
}

export function useAudioCapture({ onAudioFrame }: AudioCaptureOptions) {
  const callbackRef = useRef(onAudioFrame)
  const streamRef = useRef<MediaStream | null>(null)
  const contextRef = useRef<AudioContext | null>(null)
  const workletRef = useRef<AudioWorkletNode | null>(null)
  const sourceRef = useRef<MediaStreamAudioSourceNode | null>(null)
  const sinkRef = useRef<GainNode | null>(null)
  const generationRef = useRef(0)
  const [level, setLevel] = useState(0)

  useEffect(() => {
    callbackRef.current = onAudioFrame
  }, [onAudioFrame])

  const stop = useCallback(async () => {
    generationRef.current += 1
    workletRef.current?.port.postMessage({ type: 'set-enabled', enabled: false })
    workletRef.current?.disconnect()
    sourceRef.current?.disconnect()
    sinkRef.current?.disconnect()
    streamRef.current?.getTracks().forEach((track) => track.stop())

    const context = contextRef.current
    if (context && context.state !== 'closed') await context.close().catch(() => undefined)

    streamRef.current = null
    contextRef.current = null
    workletRef.current = null
    sourceRef.current = null
    sinkRef.current = null
    setLevel(0)
  }, [])

  const start = useCallback(async () => {
    if (!isAudioCaptureSupported()) {
      throw new AudioCaptureError(
        'unsupported-browser',
        'This browser does not support the required microphone audio features.',
      )
    }

    await stop()
    const generation = generationRef.current

    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          channelCount: 1,
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: true,
        },
      })
      if (generation !== generationRef.current) {
        stream.getTracks().forEach((track) => track.stop())
        throw new AudioCaptureError('audio-worklet-error', 'Audio capture was cancelled.')
      }
      streamRef.current = stream

      const context = new AudioContext({ latencyHint: 'interactive' })
      contextRef.current = context
      await context.audioWorklet.addModule('/audio-processor.js')

      const source = context.createMediaStreamSource(stream)
      const worklet = new AudioWorkletNode(context, 'pcm-capture-processor', {
        numberOfInputs: 1,
        numberOfOutputs: 1,
        channelCount: 1,
        processorOptions: {
          inputSampleRate: context.sampleRate,
          targetSampleRate: APP_CONFIG.targetSampleRate,
          frameMs: APP_CONFIG.audioFrameMs,
        },
      })
      const silentSink = context.createGain()
      silentSink.gain.value = 0

      worklet.port.onmessage = (message: MessageEvent<WorkletMessage>) => {
        if (message.data.type === 'audio' && message.data.buffer) {
          callbackRef.current(message.data.buffer)
        } else if (message.data.type === 'level' && typeof message.data.value === 'number') {
          setLevel(message.data.value)
        }
      }

      source.connect(worklet)
      worklet.connect(silentSink)
      silentSink.connect(context.destination)
      sourceRef.current = source
      workletRef.current = worklet
      sinkRef.current = silentSink
      worklet.port.postMessage({ type: 'set-enabled', enabled: false })
      await context.resume()
    } catch (error) {
      await stop()
      if (error instanceof AudioCaptureError) throw error
      if (error instanceof DOMException) {
        if (error.name === 'NotAllowedError' || error.name === 'SecurityError') {
          throw new AudioCaptureError('microphone-denied', 'Microphone permission was denied.')
        }
        if (error.name === 'NotFoundError' || error.name === 'DevicesNotFoundError') {
          throw new AudioCaptureError('no-microphone', 'No microphone was found.')
        }
      }
      throw new AudioCaptureError(
        'audio-worklet-error',
        'The microphone audio processor could not be initialized.',
      )
    }
  }, [stop])

  const setEnabled = useCallback((enabled: boolean) => {
    workletRef.current?.port.postMessage({ type: 'set-enabled', enabled })
    if (!enabled) setLevel(0)
  }, [])

  useEffect(() => () => void stop(), [stop])

  return { start, stop, setEnabled, level }
}
