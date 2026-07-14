import { AlertCircle, X } from 'lucide-react'
import type { SessionError } from '../types/protocol'

interface ErrorNoticeProps {
  error: SessionError
  onDismiss?: () => void
}

export function ErrorNotice({ error, onDismiss }: ErrorNoticeProps) {
  return (
    <div
      role="alert"
      className="flex items-start gap-3 rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-950"
    >
      <AlertCircle aria-hidden="true" className="mt-0.5 h-4 w-4 shrink-0 text-red-700" />
      <div className="min-w-0 flex-1">
        <p className="font-medium">{error.message}</p>
        <p className="mt-0.5 text-xs leading-5 text-red-800">{error.action}</p>
      </div>
      {onDismiss && (
        <button
          type="button"
          onClick={onDismiss}
          aria-label="Dismiss error"
          className="inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-md text-red-700 hover:bg-red-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-red-700"
        >
          <X aria-hidden="true" className="h-4 w-4" />
        </button>
      )}
    </div>
  )
}
