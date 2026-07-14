import { Check, ChevronDown, Copy } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'

const preferredScrollBehavior = (): ScrollBehavior =>
  window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth'

interface DisplaySegment {
  segmentId: string
  text: string
}

interface TranscriptPanelProps {
  label: 'Original' | 'Translation'
  languageName: string
  segments: DisplaySegment[]
  partial: string
  emptyMessage: string
  isCatchingUp?: boolean
}

export function TranscriptPanel({
  label,
  languageName,
  segments,
  partial,
  emptyMessage,
  isCatchingUp = false,
}: TranscriptPanelProps) {
  const scrollRef = useRef<HTMLDivElement>(null)
  const nearBottomRef = useRef(true)
  const [showJump, setShowJump] = useState(false)
  const [copied, setCopied] = useState(false)
  const allText = [...segments.map((segment) => segment.text), partial].filter(Boolean).join(' ')

  useEffect(() => {
    const element = scrollRef.current
    if (!element) return
    if (nearBottomRef.current) {
      element.scrollTo({ top: element.scrollHeight, behavior: preferredScrollBehavior() })
      setShowJump(false)
    } else {
      setShowJump(true)
    }
  }, [segments, partial])

  const updateScrollPosition = () => {
    const element = scrollRef.current
    if (!element) return
    const nearBottom = element.scrollHeight - element.scrollTop - element.clientHeight < 64
    nearBottomRef.current = nearBottom
    if (nearBottom) setShowJump(false)
  }

  const jumpToLatest = () => {
    const element = scrollRef.current
    if (!element) return
    nearBottomRef.current = true
    element.scrollTo({ top: element.scrollHeight, behavior: preferredScrollBehavior() })
    setShowJump(false)
  }

  const copyText = async () => {
    if (!allText) return
    try {
      await navigator.clipboard.writeText(allText)
      setCopied(true)
      window.setTimeout(() => setCopied(false), 1_500)
    } catch {
      setCopied(false)
    }
  }

  return (
    <section className="relative flex min-h-[290px] flex-col overflow-hidden rounded-2xl border border-gray-200 bg-white sm:min-h-[360px]">
      <header className="flex h-14 shrink-0 items-center justify-between border-b border-gray-100 px-4 sm:px-5">
        <div className="flex items-center gap-2.5">
          <h2 className="text-sm font-semibold text-ink">{label}</h2>
          <span className="rounded-md bg-gray-100 px-2 py-1 text-[11px] font-semibold uppercase tracking-wide text-gray-600">
            {languageName}
          </span>
          {isCatchingUp && (
            <span className="inline-flex items-center gap-1" role="status">
              <span className="sr-only">Translation is catching up</span>
              {[0, 1, 2].map((dot) => (
                <span
                  key={dot}
                  className="h-1 w-1 rounded-full bg-gray-400 motion-safe:animate-pulse"
                  style={{ animationDelay: `${dot * 160}ms` }}
                />
              ))}
            </span>
          )}
        </div>
        <button
          type="button"
          onClick={() => void copyText()}
          disabled={!allText}
          aria-label={`Copy ${label.toLowerCase()}`}
          className="inline-flex h-9 w-9 items-center justify-center rounded-lg text-gray-500 transition-colors hover:bg-gray-100 hover:text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-600 focus-visible:ring-offset-2 disabled:cursor-not-allowed disabled:opacity-35"
        >
          {copied ? (
            <Check aria-hidden="true" className="h-4 w-4 text-emerald-700" />
          ) : (
            <Copy aria-hidden="true" className="h-4 w-4" />
          )}
        </button>
      </header>

      <div
        ref={scrollRef}
        onScroll={updateScrollPosition}
        tabIndex={0}
        aria-label={`${label} transcript`}
        className="transcript-scroll flex-1 overflow-y-auto px-4 py-5 text-[15px] leading-7 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-emerald-600 sm:px-5 sm:py-6 sm:text-base"
      >
        {!segments.length && !partial ? (
          <p className="text-gray-400">{emptyMessage}</p>
        ) : (
          <div className="space-y-3">
            {segments.map((segment) => (
              <p key={segment.segmentId} className="text-ink">
                {segment.text}
              </p>
            ))}
            {partial && (
              <p className="text-gray-500" aria-label={`Interim ${label.toLowerCase()}`}>
                <span className="mr-2 align-middle text-[10px] font-semibold uppercase tracking-wider text-gray-500">
                  Interim
                </span>
                {partial}
              </p>
            )}
          </div>
        )}
      </div>

      {showJump && (
        <button
          type="button"
          onClick={jumpToLatest}
          className="absolute bottom-3 left-1/2 inline-flex -translate-x-1/2 items-center gap-1 rounded-full border border-gray-200 bg-white px-3 py-1.5 text-xs font-medium text-gray-700 shadow-soft hover:bg-gray-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-600 focus-visible:ring-offset-2"
        >
          <ChevronDown aria-hidden="true" className="h-3.5 w-3.5" />
          Jump to latest
        </button>
      )}
    </section>
  )
}
