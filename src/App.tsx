import { useState } from 'react'
import { ErrorNotice } from './components/ErrorNotice'
import { Header } from './components/Header'
import { LanguageSwitcher } from './components/LanguageSwitcher'
import { RecorderDock } from './components/RecorderDock'
import { TranscriptPanel } from './components/TranscriptPanel'
import { LANGUAGES, type LanguageCode } from './config'
import { useStreamingSession } from './hooks/useStreamingSession'

function App() {
  const [sourceLanguage, setSourceLanguage] = useState<LanguageCode>('en')
  const targetLanguage: LanguageCode = sourceLanguage === 'en' ? 'yo' : 'en'
  const session = useStreamingSession({ sourceLanguage, targetLanguage })

  const originalSegments = session.transcript.asrSegments
  const translationSegments = session.translations
  const hasContent = Boolean(
    originalSegments.length ||
      translationSegments.length ||
      session.transcript.asrPartial.text ||
      session.transcript.translationPartial.text,
  )
  const translationCatchingUp =
    session.isActive &&
    (originalSegments.length > translationSegments.length ||
      (Boolean(session.transcript.asrPartial.text) &&
        !session.transcript.translationPartial.text))

  const swapLanguages = () => {
    if (!session.isActive) setSourceLanguage((language) => (language === 'en' ? 'yo' : 'en'))
  }

  return (
    <div className="min-h-screen bg-canvas text-ink">
      <div className="mx-auto flex min-h-screen w-full max-w-[1180px] flex-col px-4 sm:px-6 lg:px-8">
        <Header
          connectionStatus={session.connectionStatus}
          latencyMs={session.latencyMs}
        />

        <main className="flex-1 pb-5">
          <LanguageSwitcher
            sourceLanguage={sourceLanguage}
            targetLanguage={targetLanguage}
            disabled={session.isActive}
            onSwap={swapLanguages}
          />

          {session.error && (
            <div className="mb-4">
              <ErrorNotice error={session.error} onDismiss={session.clear} />
            </div>
          )}

          <div className="grid gap-4 md:grid-cols-2">
            <TranscriptPanel
              label="Original"
              languageName={LANGUAGES[sourceLanguage].shortName}
              segments={originalSegments}
              partial={session.transcript.asrPartial.text}
              emptyMessage="Your speech will appear here."
            />
            <TranscriptPanel
              label="Translation"
              languageName={LANGUAGES[targetLanguage].shortName}
              segments={translationSegments}
              partial={session.transcript.translationPartial.text}
              emptyMessage="The live translation will appear here."
              isCatchingUp={translationCatchingUp}
            />
          </div>

          <RecorderDock
            status={session.sessionStatus}
            level={session.level}
            elapsedSeconds={session.elapsedSeconds}
            hasContent={hasContent}
            onStart={() => void session.start()}
            onPause={session.pause}
            onResume={session.resume}
            onStop={() => void session.stop()}
            onClear={session.clear}
          />

          <p className="px-2 pt-4 text-center text-xs leading-5 text-gray-500">
            Audio is streamed for live processing and is not stored by this interface.
          </p>

          <div className="sr-only" aria-live="polite" aria-atomic="true">
            Connection {session.connectionStatus}. Recording {session.sessionStatus}.
          </div>
        </main>
      </div>
    </div>
  )
}

export default App
