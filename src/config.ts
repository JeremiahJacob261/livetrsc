export const APP_CONFIG = {
  productName: 'The TRanslateProject',
  subtitle: 'Live English ↔ Yorùbá transcription',
  backendUrl: import.meta.env.VITE_MODAL_API_URL ?? import.meta.env.VITE_MODAL_WS_URL ?? '',
  useMockBackend: import.meta.env.VITE_USE_MOCK_BACKEND === 'true',
  targetSampleRate: 16_000,
  audioFrameMs: 20,
  maxReconnectAttempts: 5,
  readyTimeoutMs: 12_000,
} as const

export type LanguageCode = 'en' | 'yo'

export const LANGUAGES: Record<LanguageCode, { name: string; shortName: string }> = {
  en: { name: 'English', shortName: 'EN' },
  yo: { name: 'Yorùbá', shortName: 'YO' },
}
