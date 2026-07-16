/// <reference types="vite/client" />

interface ImportMetaEnv {
  readonly VITE_MODAL_API_URL?: string
  readonly VITE_MODAL_WS_URL?: string
  readonly VITE_USE_MOCK_BACKEND?: string
}

interface ImportMeta {
  readonly env: ImportMetaEnv
}
