import { describe, expect, it } from 'vitest'
import {
  initialTranscriptState,
  selectOrderedTranslations,
  transcriptReducer,
} from './transcriptReducer'

describe('transcriptReducer', () => {
  it('replaces partials and ignores stale revisions', () => {
    const first = transcriptReducer(initialTranscriptState, {
      type: 'server-event',
      event: { type: 'asr.partial', text: 'Good', revision: 2, latency_ms: 200 },
    })
    const stale = transcriptReducer(first, {
      type: 'server-event',
      event: { type: 'asr.partial', text: 'Go', revision: 1, latency_ms: 180 },
    })
    const current = transcriptReducer(stale, {
      type: 'server-event',
      event: { type: 'asr.partial', text: 'Good morning', revision: 3, latency_ms: 230 },
    })

    expect(stale.asrPartial.text).toBe('Good')
    expect(current.asrPartial).toEqual({ text: 'Good morning', revision: 3 })
  })

  it('deduplicates committed segments after reconnects', () => {
    const finalEvent = {
      type: 'asr.final' as const,
      text: 'Good morning.',
      segment_id: 'segment-1',
      start_ms: 0,
      end_ms: 1_200,
    }
    const first = transcriptReducer(initialTranscriptState, {
      type: 'server-event',
      event: finalEvent,
    })
    const replayed = transcriptReducer(first, { type: 'server-event', event: finalEvent })

    expect(replayed.asrSegments).toHaveLength(1)
    expect(replayed.asrSegments[0].segmentId).toBe('segment-1')
  })

  it('orders translations by their matching ASR segment IDs', () => {
    let state = transcriptReducer(initialTranscriptState, {
      type: 'server-event',
      event: {
        type: 'translation.final',
        text: 'Èkejì',
        segment_id: 'segment-2',
      },
    })
    state = transcriptReducer(state, {
      type: 'server-event',
      event: {
        type: 'asr.final',
        text: 'First',
        segment_id: 'segment-1',
        start_ms: 0,
        end_ms: 500,
      },
    })
    state = transcriptReducer(state, {
      type: 'server-event',
      event: {
        type: 'asr.final',
        text: 'Second',
        segment_id: 'segment-2',
        start_ms: 500,
        end_ms: 1_000,
      },
    })
    state = transcriptReducer(state, {
      type: 'server-event',
      event: {
        type: 'translation.final',
        text: 'Àkọ́kọ́',
        segment_id: 'segment-1',
      },
    })

    expect(selectOrderedTranslations(state).map((segment) => segment.segmentId)).toEqual([
      'segment-1',
      'segment-2',
    ])
  })
})
