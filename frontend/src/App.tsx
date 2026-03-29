import { startTransition, useState } from 'react'
import ChannelForm from './components/ChannelForm'
import ResultsPanel from './components/ResultsPanel'
import SessionProbe from './components/SessionProbe'
import type { SessionSnapshot } from './lib/api'

const initialSessionId = new URLSearchParams(window.location.search).get('sessionId') ?? ''

const quickSteps = [
  {
    title: 'Paste a channel',
    description: 'Use a public YouTube channel URL in the @handle format.',
  },
  {
    title: 'Choose the range',
    description: 'Pick recent videos or a month window, then start the run.',
  },
  {
    title: 'Read and download',
    description: 'Preview transcripts in the browser or export them one by one or as ZIP.',
  },
] as const

const helpfulNotes = [
  'The app keeps working even if some videos do not expose subtitles.',
  'A new run automatically becomes the active workspace below.',
  'Best first test: start with 3 recent videos to get a quick result.',
] as const

export default function App() {
  const [activeSessionId, setActiveSessionId] = useState(initialSessionId)
  const [activeSnapshot, setActiveSnapshot] = useState<SessionSnapshot | null>(null)
  const [showSetup, setShowSetup] = useState(!initialSessionId)

  function updateSessionRoute(sessionId: string) {
    const nextUrl = new URL(window.location.href)
    if (sessionId) {
      nextUrl.searchParams.set('sessionId', sessionId)
    } else {
      nextUrl.searchParams.delete('sessionId')
      nextUrl.searchParams.delete('preview')
    }
    window.history.replaceState({}, '', nextUrl)
  }

  function handleSessionCreated(sessionId: string) {
    startTransition(() => {
      setActiveSessionId(sessionId)
      setActiveSnapshot(null)
      setShowSetup(false)
    })

    updateSessionRoute(sessionId)
  }

  function handleReturnToSetup() {
    startTransition(() => {
      setActiveSessionId('')
      setActiveSnapshot(null)
      setShowSetup(true)
    })

    updateSessionRoute('')
  }

  return (
    <div className="min-h-screen bg-[radial-gradient(circle_at_top_left,_rgba(245,158,11,0.18),_transparent_26%),radial-gradient(circle_at_top_right,_rgba(14,165,233,0.18),_transparent_24%),linear-gradient(180deg,_#fffdf8_0%,_#f5efe4_100%)] text-slate-950">
      <div className="mx-auto flex min-h-screen w-full max-w-7xl flex-col px-4 py-6 sm:px-8 sm:py-8 lg:px-10">
        {showSetup ? (
          <header className="grid items-start gap-6 xl:grid-cols-[minmax(0,1.45fr)_22rem]">
            <ChannelForm onSessionCreated={handleSessionCreated} />

            <aside className="relative overflow-hidden rounded-[2rem] border border-slate-200 bg-slate-950 p-6 text-white shadow-[0_20px_70px_rgba(15,23,42,0.16)] sm:p-8">
              <div className="absolute inset-x-0 top-0 h-40 bg-[radial-gradient(circle_at_top,_rgba(245,158,11,0.28),_transparent_70%)]" />
              <div className="relative min-w-0">
                <p className="text-sm font-medium uppercase tracking-[0.24em] text-slate-300">
                  Transcript workflow
                </p>
                <h2 className="mt-4 text-3xl font-semibold leading-tight tracking-[-0.04em] text-white">
                  From channel link to usable transcript files.
                </h2>
                <div className="mt-7 grid gap-4">
                  {quickSteps.map((step, index) => (
                    <article
                      key={step.title}
                      className="min-w-0 rounded-[1.6rem] border border-white/10 bg-white/5 p-4 backdrop-blur"
                    >
                      <div className="flex items-start gap-4">
                        <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-amber-300 text-sm font-semibold text-slate-950">
                          {index + 1}
                        </div>
                        <div className="min-w-0">
                          <h3 className="text-base font-semibold text-white">{step.title}</h3>
                          <p className="mt-2 text-sm leading-6 text-slate-300">{step.description}</p>
                        </div>
                      </div>
                    </article>
                  ))}
                </div>

                <div className="mt-7 rounded-[1.6rem] border border-white/10 bg-slate-900/80 p-5">
                  <p className="text-xs font-semibold uppercase tracking-[0.22em] text-slate-400">
                    Good to know
                  </p>
                  <div className="mt-4 space-y-3">
                    {helpfulNotes.map((note) => (
                      <p key={note} className="rounded-2xl bg-white/5 px-4 py-3 text-sm leading-6 text-slate-300">
                        {note}
                      </p>
                    ))}
                  </div>
                </div>
              </div>
            </aside>
          </header>
        ) : (
          <header className="rounded-[2rem] border border-slate-200 bg-white/85 p-5 shadow-[0_20px_70px_rgba(15,23,42,0.06)] backdrop-blur sm:p-6">
            <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
              <div className="min-w-0">
                <p className="text-sm font-medium uppercase tracking-[0.24em] text-slate-500">
                  Active run
                </p>
                <h1 className="mt-3 text-2xl font-semibold tracking-[-0.04em] text-slate-950">
                  Processing and results
                </h1>
                <p className="mt-2 max-w-2xl text-sm leading-6 text-slate-600">
                  Follow the current run below and jump back to the form only when you want to start
                  another scrape.
                </p>
              </div>
              <button
                type="button"
                onClick={handleReturnToSetup}
                className="w-full rounded-full border border-slate-300 px-5 py-3 text-sm font-semibold text-slate-700 transition hover:border-slate-400 hover:bg-white sm:w-auto"
              >
                Start another scrape
              </button>
            </div>
          </header>
        )}

        {!showSetup ? (
          <main className="mt-8 space-y-8">
            <SessionProbe sessionId={activeSessionId} onSnapshotChange={setActiveSnapshot} />
            <ResultsPanel sessionId={activeSessionId} snapshot={activeSnapshot} />
          </main>
        ) : null}
      </div>
    </div>
  )
}
