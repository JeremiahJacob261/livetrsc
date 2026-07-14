import {
  CircleStop,
  LoaderCircle,
  Mic,
  Pause,
  Play,
  RotateCcw,
  Trash2,
} from 'lucide-react'
import type { SessionStatus } from '../types/protocol'
import { Waveform } from './Waveform'

const STATUS_LABELS: Record<SessionStatus, string> = {
  idle: 'Ready when you are',
  'requesting-permission': 'Requesting microphone permission',
  connecting: 'Connecting to live service',
  listening: 'Listening',
  paused: 'Paused',
  reconnecting: 'Reconnecting',
  'microphone-denied': 'Microphone access denied',
  'no-microphone': 'No microphone found',
  'unsupported-browser': 'Browser not supported',
  'audio-worklet-error': 'Microphone setup failed',
  'backend-error': 'Service unavailable',
  completed: 'Session completed',
}

const formatTimer = (seconds: number): string => {
  const minutes = Math.floor(seconds / 60)
  const remainingSeconds = seconds % 60
  return `${minutes.toString().padStart(2, '0')}:${remainingSeconds.toString().padStart(2, '0')}`
}

interface RecorderDockProps {
  status: SessionStatus
  level: number
  elapsedSeconds: number
  hasContent: boolean
  onStart: () => void
  onPause: () => void
  onResume: () => void
  onStop: () => void
  onClear: () => void
}

export function RecorderDock({
  status,
  level,
  elapsedSeconds,
  hasContent,
  onStart,
  onPause,
  onResume,
  onStop,
  onClear,
}: RecorderDockProps) {
  const isListening = status === 'listening'
  const isPaused = status === 'paused'
  const isBusy =
    status === 'requesting-permission' || status === 'connecting' || status === 'reconnecting'
  const isActive = isBusy || isListening || isPaused
  const canStop = isActive && status !== 'requesting-permission'
  const canStart = !isActive
  const mainText = isListening
    ? 'Listening'
    : isPaused
      ? 'Paused'
      : isBusy
        ? STATUS_LABELS[status]
        : 'Start speaking'

  return (
    <section
      aria-label="Recording controls"
      className="sticky bottom-2 z-10 mt-4 rounded-2xl border border-gray-200 bg-white px-4 py-3 shadow-soft sm:static sm:mt-5 sm:px-5 sm:py-4"
    >
      <div className="mb-2 flex items-center justify-between text-xs sm:mb-1">
        <div className="flex min-w-0 items-center gap-2 text-gray-600">
          {isListening && (
            <span className="inline-flex items-center gap-1.5 font-medium text-emerald-800">
              <span className="h-2 w-2 rounded-full bg-emerald-600 motion-safe:animate-pulse" />
              Live
            </span>
          )}
          <span className="truncate">{STATUS_LABELS[status]}</span>
        </div>
        <time className="font-medium tabular-nums text-gray-700" dateTime={`PT${elapsedSeconds}S`}>
          {formatTimer(elapsedSeconds)}
        </time>
      </div>

      <div className="grid items-center gap-2 sm:grid-cols-[1fr_auto_1fr] sm:gap-5">
        <div className="order-2 min-w-0 sm:order-1">
          <Waveform level={level} active={isListening} />
        </div>

        <div className="order-1 flex flex-col items-center sm:order-2">
          <button
            type="button"
            onClick={onStart}
            disabled={!canStart}
            aria-label={canStart ? 'Start speaking' : mainText}
            className={`inline-flex h-16 w-16 items-center justify-center rounded-full text-white shadow-sm transition-transform focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-600 focus-visible:ring-offset-4 motion-safe:hover:scale-[1.03] motion-reduce:transition-none sm:h-[72px] sm:w-[72px] ${
              isListening
                ? 'bg-emerald-600'
                : isActive
                  ? 'cursor-default bg-gray-700'
                  : 'bg-ink hover:bg-gray-800'
            }`}
          >
            {isBusy ? (
              <LoaderCircle aria-hidden="true" className="h-6 w-6 motion-safe:animate-spin" />
            ) : (
              <Mic aria-hidden="true" className="h-6 w-6" />
            )}
          </button>
          <span className="mt-1.5 text-xs font-medium text-gray-700">{mainText}</span>
        </div>

        <div className="order-3 flex items-center justify-center gap-2 sm:justify-end">
          <button
            type="button"
            onClick={isPaused ? onResume : onPause}
            disabled={!isListening && !isPaused}
            aria-label={isPaused ? 'Resume recording' : 'Pause recording'}
            title={isPaused ? 'Resume' : 'Pause'}
            className="control-button"
          >
            {isPaused ? (
              <Play aria-hidden="true" className="h-4 w-4" />
            ) : (
              <Pause aria-hidden="true" className="h-4 w-4" />
            )}
          </button>
          <button
            type="button"
            onClick={onStop}
            disabled={!canStop}
            aria-label="Stop recording"
            title="Stop"
            className="control-button"
          >
            <CircleStop aria-hidden="true" className="h-4 w-4" />
          </button>
          <button
            type="button"
            onClick={onClear}
            disabled={isActive || (!hasContent && status === 'idle')}
            aria-label="Clear session"
            title="Clear session"
            className="control-button"
          >
            {status === 'completed' ? (
              <RotateCcw aria-hidden="true" className="h-4 w-4" />
            ) : (
              <Trash2 aria-hidden="true" className="h-4 w-4" />
            )}
          </button>
        </div>
      </div>
    </section>
  )
}
