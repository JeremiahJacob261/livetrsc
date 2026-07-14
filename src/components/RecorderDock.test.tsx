import { render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import type { SessionStatus } from '../types/protocol'
import { RecorderDock } from './RecorderDock'

const statuses: SessionStatus[] = [
  'idle',
  'requesting-permission',
  'connecting',
  'listening',
  'paused',
  'reconnecting',
  'microphone-denied',
  'no-microphone',
  'unsupported-browser',
  'audio-worklet-error',
  'backend-error',
  'completed',
]

describe('RecorderDock states', () => {
  it.each(statuses)('renders the %s state with accessible controls', (status) => {
    const { unmount } = render(
      <RecorderDock
        status={status}
        level={0.2}
        elapsedSeconds={65}
        hasContent={status === 'completed'}
        onStart={vi.fn()}
        onPause={vi.fn()}
        onResume={vi.fn()}
        onStop={vi.fn()}
        onClear={vi.fn()}
      />,
    )

    expect(screen.getByRole('region', { name: 'Recording controls' })).toBeInTheDocument()
    expect(screen.getByLabelText(/start speaking|listening|paused|requesting|connecting|reconnecting/i)).toBeInTheDocument()
    expect(screen.getByLabelText('Stop recording')).toBeInTheDocument()
    expect(screen.getByLabelText('Clear session')).toBeInTheDocument()
    unmount()
  })
})
