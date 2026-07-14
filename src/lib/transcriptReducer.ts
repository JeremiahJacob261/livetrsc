import type { ServerEvent } from '../types/protocol'

export interface TranscriptSegment {
  segmentId: string
  text: string
  startMs: number
  endMs: number
}

export interface TranslationSegment {
  segmentId: string
  text: string
}

interface PartialText {
  text: string
  revision: number
}

export interface TranscriptState {
  asrSegments: TranscriptSegment[]
  translationsById: Record<string, TranslationSegment>
  translationArrivalOrder: string[]
  asrPartial: PartialText
  translationPartial: PartialText
}

export const initialTranscriptState: TranscriptState = {
  asrSegments: [],
  translationsById: {},
  translationArrivalOrder: [],
  asrPartial: { text: '', revision: -1 },
  translationPartial: { text: '', revision: -1 },
}

export type TranscriptAction =
  | { type: 'server-event'; event: ServerEvent }
  | { type: 'clear' }

const replacePartial = (current: PartialText, text: string, revision: number): PartialText =>
  revision > current.revision ? { text, revision } : current

export const selectOrderedTranslations = (state: TranscriptState): TranslationSegment[] => {
  const asrIds = state.asrSegments.map((segment) => segment.segmentId)
  const unmatchedIds = state.translationArrivalOrder.filter((id) => !asrIds.includes(id))
  return [...asrIds, ...unmatchedIds]
    .map((id) => state.translationsById[id])
    .filter((segment): segment is TranslationSegment => Boolean(segment))
}

export function transcriptReducer(
  state: TranscriptState,
  action: TranscriptAction,
): TranscriptState {
  if (action.type === 'clear') return initialTranscriptState

  const event = action.event
  switch (event.type) {
    case 'asr.partial':
      return {
        ...state,
        asrPartial: replacePartial(state.asrPartial, event.text, event.revision),
      }
    case 'asr.final': {
      const exists = state.asrSegments.some((segment) => segment.segmentId === event.segment_id)
      return {
        ...state,
        asrSegments: exists
          ? state.asrSegments
          : [
              ...state.asrSegments,
              {
                segmentId: event.segment_id,
                text: event.text,
                startMs: event.start_ms,
                endMs: event.end_ms,
              },
            ],
        asrPartial: { text: '', revision: -1 },
      }
    }
    case 'translation.partial':
      return {
        ...state,
        translationPartial: replacePartial(
          state.translationPartial,
          event.text,
          event.revision,
        ),
      }
    case 'translation.final': {
      const exists = Boolean(state.translationsById[event.segment_id])
      return {
        ...state,
        translationsById: exists
          ? state.translationsById
          : {
              ...state.translationsById,
              [event.segment_id]: {
                segmentId: event.segment_id,
                text: event.text,
              },
            },
        translationArrivalOrder: exists
          ? state.translationArrivalOrder
          : [...state.translationArrivalOrder, event.segment_id],
        translationPartial: { text: '', revision: -1 },
      }
    }
    default:
      return state
  }
}
