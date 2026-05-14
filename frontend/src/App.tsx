import { startTransition, useMemo, useState } from 'react'
import { useEffect } from 'react'
import ChannelForm from './components/ChannelForm'
import ResultsPanel from './components/ResultsPanel'
import SessionProbe from './components/SessionProbe'
import type { SessionSnapshot } from './lib/api'

const LAST_SESSION_STORAGE_KEY = 'yt_scrape_last_session_id'
const RECENT_SESSIONS_STORAGE_KEY = 'yt_scrape_recent_session_ids'
const MAX_RECENT_SESSION_IDS = 10
const terminalStatuses = new Set(['done', 'partial_failure', 'failed', 'cancelled'])

function readStoredSessionId() {
  try {
    return window.localStorage.getItem(LAST_SESSION_STORAGE_KEY) ?? ''
  } catch {
    return ''
  }
}

function persistSessionId(sessionId: string) {
  if (!sessionId) {
    return
  }

  try {
    window.localStorage.setItem(LAST_SESSION_STORAGE_KEY, sessionId)

    const rawRecent = window.localStorage.getItem(RECENT_SESSIONS_STORAGE_KEY)
    const parsedRecent = rawRecent ? (JSON.parse(rawRecent) as string[]) : []
    const nextRecent = [sessionId, ...parsedRecent.filter((value) => value !== sessionId)].slice(
      0,
      MAX_RECENT_SESSION_IDS,
    )
    window.localStorage.setItem(RECENT_SESSIONS_STORAGE_KEY, JSON.stringify(nextRecent))
  } catch {
    // Ignore storage failures and keep the current session in memory only.
  }
}

const initialSessionId =
  new URLSearchParams(window.location.search).get('sessionId') ?? readStoredSessionId()

type ViewName = 'setup' | 'run' | 'results'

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

  useEffect(() => {
    if (!activeSessionId) {
      return
    }

    persistSessionId(activeSessionId)
    updateSessionRoute(activeSessionId)
  }, [activeSessionId])

  const currentView = useMemo<ViewName>(() => {
    if (showSetup) {
      return 'setup'
    }

    if (
      activeSnapshot &&
      terminalStatuses.has(activeSnapshot.status) &&
      !activeSnapshot.resume.can_resume
    ) {
      return 'results'
    }

    return 'run'
  }, [activeSnapshot, showSetup])

  return (
    <div className="app-shell">
      <div className="proto-switcher">
        {([
          ['setup', 'Setup'],
          ['run', 'Run'],
          ['results', 'Results'],
        ] as const).map(([view, label]) => (
          <button
            key={view}
            type="button"
            className="proto-switcher__button"
            data-active={currentView === view}
            onClick={() => {
              if (view === 'setup') {
                handleReturnToSetup()
              }
            }}
          >
            {label}
          </button>
        ))}
        <div className="proto-switcher__divider" />
        <div className="proto-switcher__label">prototype</div>
      </div>

      {currentView === 'setup' ? (
        <ChannelForm onSessionCreated={handleSessionCreated} />
      ) : currentView === 'run' ? (
        <SessionProbe sessionId={activeSessionId} onSnapshotChange={setActiveSnapshot} onNewRun={handleReturnToSetup} />
      ) : (
        <ResultsPanel
          sessionId={activeSessionId}
          snapshot={activeSnapshot}
          onNewRun={handleReturnToSetup}
        />
      )}
    </div>
  )
}
