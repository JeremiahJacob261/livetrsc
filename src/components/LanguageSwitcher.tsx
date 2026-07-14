import { ArrowRight, ArrowRightLeft } from 'lucide-react'
import { LANGUAGES, type LanguageCode } from '../config'

interface LanguageSwitcherProps {
  sourceLanguage: LanguageCode
  targetLanguage: LanguageCode
  disabled: boolean
  onSwap: () => void
}

export function LanguageSwitcher({
  sourceLanguage,
  targetLanguage,
  disabled,
  onSwap,
}: LanguageSwitcherProps) {
  return (
    <section aria-labelledby="language-direction" className="py-5 sm:py-6">
      <div className="flex items-center justify-between gap-3">
        <div>
          <h1 id="language-direction" className="text-sm font-medium text-ink">
            Speaking direction
          </h1>
          <p className="mt-1 hidden text-xs text-gray-500 sm:block">
            Choose the language you will speak.
          </p>
        </div>
        <div className="flex items-center rounded-xl border border-gray-200 bg-white p-1 shadow-sm">
          <span className="min-w-[82px] rounded-lg bg-gray-50 px-3 py-2 text-center text-sm font-medium text-ink sm:min-w-[106px]">
            {LANGUAGES[sourceLanguage].name}
          </span>
          <button
            type="button"
            onClick={onSwap}
            disabled={disabled}
            aria-label={`Swap languages to ${LANGUAGES[targetLanguage].name} to ${LANGUAGES[sourceLanguage].name}`}
            title={disabled ? 'Stop the current session before switching languages' : 'Swap languages'}
            className="mx-0.5 inline-flex h-9 w-9 items-center justify-center rounded-lg text-gray-500 transition-colors hover:bg-gray-100 hover:text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-600 focus-visible:ring-offset-2 disabled:cursor-not-allowed disabled:opacity-40"
          >
            <ArrowRightLeft aria-hidden="true" className="h-4 w-4" />
          </button>
          <span className="min-w-[82px] px-3 py-2 text-center text-sm text-gray-600 sm:min-w-[106px]">
            {LANGUAGES[targetLanguage].name}
          </span>
        </div>
      </div>
      <div className="sr-only">
        {LANGUAGES[sourceLanguage].name} <ArrowRight aria-hidden="true" />{' '}
        {LANGUAGES[targetLanguage].name}
      </div>
    </section>
  )
}
