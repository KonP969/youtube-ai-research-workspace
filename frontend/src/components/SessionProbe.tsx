import { useEffect, useRef, useState } from 'react'
import { ApiError, cancelProcessing, createProgressStream, getSessionStatus } from '../lib/api'
import type { ProgressEventPayload, SessionEvent, SessionSnapshot, SessionStatus } from '../lib/api'

const querySessionId = new URLSearchParams(window.location.search).get('sessionId') ?? ''
const progressEventNames = [
  'running',
  'downloading',
  'processing',
  'error',
  'done',
  'partial_failure',
  'failed',
  'cancelled',
] as const
const terminalStatuses = new Set<SessionStatus>(['done', 'partial_failure', 'failed', 'cancelled'])

type SessionProbeProps = {
  sessionId?: string
  onSnapshotChange?: (snapshot: SessionSnapshot | null) => void
}

type StreamState = 'idle' | 'connecting' | 'live' | 'closed' | 'error'

function formatTimestamp(value: string) {
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString()
}

function formatStatusLabel(value: string) {
  return value.replaceAll('_', ' ')
}

function buildEventKey(event: SessionEvent) {
  return [
    event.created_at,
    event.status,
    event.current.toString(),
    event.total.toString(),
    event.video_title ?? '',
    event.message ?? '',
  ].join('|')
}

function mergeEvents(currentEvents: SessionEvent[], incomingEvents: SessionEvent[]) {
  const seen = new Set(currentEvents.map(buildEventKey))
  const merged = [...currentEvents]

  for (const event of incomingEvents) {
    const key = buildEventKey(event)
    if (seen.has(key)) {
      continue
    }

    seen.add(key)
    merged.push(event)
  }

  return merged.sort((left, right) => left.created_at.localeCompare(right.created_at))
}

function toSessionEvent(payload: ProgressEventPayload): SessionEvent {
  return {
    status: payload.status,
    current: payload.current,
    total: payload.total,
    video_title: payload.video_title,
    message: payload.message,
    created_at: payload.created_at,
  }
}

function getProgressPercent(snapshot: SessionSnapshot | null) {
  if (!snapshot) {
    return 0
  }

  if (snapshot.total > 0) {
    return Math.min(100, Math.round((snapshot.current / snapshot.total) * 100))
  }

  return terminalStatuses.has(snapshot.status) ? 100 : 0
}

function getConnectionTone(streamState: StreamState) {
  switch (streamState) {
    case 'live':
      return 'border-emerald-300 bg-emerald-100 text-emerald-900'
    case 'connecting':
      return 'border-sky-300 bg-sky-100 text-sky-900'
    case 'closed':
      return 'border-slate-300 bg-slate-100 text-slate-700'
    case 'error':
      return 'border-rose-300 bg-rose-100 text-rose-900'
    default:
      return 'border-slate-300 bg-slate-100 text-slate-700'
  }
}

function getConnectionLabel(streamState: StreamState) {
  switch (streamState) {
    case 'live':
      return 'Live updates'
    case 'connecting':
      return 'Connecting'
    case 'closed':
      return 'Finished'
    case 'error':
      return 'Update issue'
    default:
      return 'Waiting'
  }
}

function getStatusTone(status: string) {
  if (status === 'done') {
    return 'border-emerald-300 bg-emerald-100 text-emerald-900'
  }

  if (status === 'partial_failure') {
    return 'border-amber-300 bg-amber-100 text-amber-900'
  }

  if (status === 'failed' || status === 'error') {
    return 'border-rose-300 bg-rose-100 text-rose-900'
  }

  if (status === 'cancelled') {
    return 'border-slate-300 bg-slate-100 text-slate-700'
  }

  if (status === 'running' || status === 'processing' || status === 'downloading') {
    return 'border-sky-300 bg-sky-100 text-sky-900'
  }

  return 'border-slate-300 bg-slate-100 text-slate-700'
}

function getHeadline(snapshot: SessionSnapshot | null) {
  if (!snapshot) {
    return 'Waiting for your first run'
  }

  switch (snapshot.status) {
    case 'done':
      return 'Your transcripts are ready'
    case 'partial_failure':
      return 'Your transcripts are ready with a few skips'
    case 'failed':
      return 'This run finished without saved transcripts'
    case 'cancelled':
      return 'This run was stopped'
    case 'running':
      return 'Your channel is being prepared'
    default:
      return 'We are collecting available captions'
  }
}

function getSummary(snapshot: SessionSnapshot | null, lastEvent: SessionEvent | null) {
  if (!snapshot) {
    return 'Start a session above and this area will automatically track the progress for you.'
  }

  if (snapshot.cancel_requested && !terminalStatuses.has(snapshot.status)) {
    return 'Stop requested. The app will finish the current step and then stop the run.'
  }

  if (lastEvent?.message) {
    return lastEvent.message
  }

  switch (snapshot.status) {
    case 'done':
      return `Saved ${snapshot.outputs.length} transcript(s) from this run.`
    case 'partial_failure':
      return `Saved ${snapshot.outputs.length} transcript(s) and skipped ${snapshot.video_errors.length} video(s) without usable subtitles.`
    case 'failed':
      return snapshot.error_info?.message ?? 'No downloadable transcripts were saved from this run.'
    case 'cancelled':
      return snapshot.error_info?.message ?? 'Processing was stopped before the run finished.'
    case 'running':
      return 'The job has been accepted and the app is preparing the channel scan.'
    default:
      return `Processed ${snapshot.current} of ${snapshot.total || 0} video(s) so far.`
  }
}

export default function SessionProbe({
  sessionId: seededSessionId = '',
  onSnapshotChange,
}: SessionProbeProps) {
  const initialSessionId = seededSessionId || querySessionId
  const [trackedSessionId, setTrackedSessionId] = useState(initialSessionId)
  const [snapshot, setSnapshot] = useState<SessionSnapshot | null>(null)
  const [errorMessage, setErrorMessage] = useState<string | null>(null)
  const [streamState, setStreamState] = useState<StreamState>('idle')
  const [isLoading, setIsLoading] = useState(false)
  const [isCancelling, setIsCancelling] = useState(false)
  const eventSourceRef = useRef<EventSource | null>(null)
  const isManualCloseRef = useRef(false)

  function closeStream() {
    isManualCloseRef.current = true
    eventSourceRef.current?.close()
    eventSourceRef.current = null
  }

  async function refreshSnapshot(nextSessionId: string) {
    const nextSnapshot = await getSessionStatus(nextSessionId)

    setSnapshot((current) => {
      if (!current) {
        return nextSnapshot
      }

      return {
        ...nextSnapshot,
        events: mergeEvents(nextSnapshot.events, current.events),
      }
    })
  }

  function handleProgressEvent(payload: ProgressEventPayload, nextSessionId: string) {
    setStreamState('live')
    setErrorMessage(null)

    const nextEvent = toSessionEvent(payload)

    setSnapshot((current) => {
      if (!current) {
        return current
      }

      return {
        ...current,
        status: terminalStatuses.has(payload.status as SessionStatus)
          ? (payload.status as SessionStatus)
          : payload.status === 'running'
            ? 'running'
            : current.status,
        current: payload.current,
        total: payload.total > 0 ? payload.total : current.total,
        updated_at: payload.created_at,
        events: mergeEvents(current.events, [nextEvent]),
      }
    })

    if (terminalStatuses.has(payload.status as SessionStatus)) {
      closeStream()
      setStreamState('closed')
      void refreshSnapshot(nextSessionId)
    }
  }

  function connectProgressStream(nextSessionId: string) {
    closeStream()
    isManualCloseRef.current = false

    const source = createProgressStream(nextSessionId)
    eventSourceRef.current = source
    setStreamState('connecting')

    source.onopen = () => {
      setStreamState('live')
      setErrorMessage(null)
    }

    for (const eventName of progressEventNames) {
      source.addEventListener(eventName, (event) => {
        if (!(event instanceof MessageEvent) || typeof event.data !== 'string') {
          return
        }

        try {
          const payload = JSON.parse(event.data) as ProgressEventPayload
          handleProgressEvent(payload, nextSessionId)
        } catch {
          // Ignore malformed events and keep the stream alive.
        }
      })
    }

    source.onerror = () => {
      if (isManualCloseRef.current) {
        return
      }

      setStreamState('error')
      setErrorMessage((current) => current ?? 'Live updates were interrupted. Refresh the page or start a new run.')
    }
  }

  async function loadSession(nextSessionId: string) {
    if (!nextSessionId.trim()) {
      setTrackedSessionId('')
      setSnapshot(null)
      setStreamState('idle')
      setErrorMessage(null)
      return
    }

    closeStream()
    setIsLoading(true)
    setErrorMessage(null)
    setTrackedSessionId(nextSessionId)

    try {
      const nextSnapshot = await getSessionStatus(nextSessionId)
      setSnapshot(nextSnapshot)
      setIsCancelling(false)

      if (terminalStatuses.has(nextSnapshot.status)) {
        setStreamState('closed')
        return
      }

      connectProgressStream(nextSessionId)
    } catch (error) {
      setSnapshot(null)
      setStreamState('idle')

      if (error instanceof ApiError) {
        setErrorMessage(`${error.payload?.code ?? 'API_ERROR'}: ${error.message}`)
      } else if (error instanceof Error) {
        setErrorMessage(error.message)
      } else {
        setErrorMessage('Unknown error while fetching the current run status.')
      }
    } finally {
      setIsLoading(false)
    }
  }

  useEffect(() => {
    onSnapshotChange?.(snapshot)
  }, [snapshot, onSnapshotChange])

  useEffect(() => {
    if (!snapshot) {
      return
    }

    if (terminalStatuses.has(snapshot.status)) {
      setIsCancelling(false)
    }
  }, [snapshot])

  useEffect(() => {
    return () => {
      closeStream()
    }
  }, [])

  useEffect(() => {
    if (!seededSessionId) {
      return
    }

    if (seededSessionId !== trackedSessionId) {
      setTrackedSessionId(seededSessionId)
    }

    void loadSession(seededSessionId)
  }, [seededSessionId])

  useEffect(() => {
    if (seededSessionId || !querySessionId) {
      return
    }

    void loadSession(querySessionId)
  }, [seededSessionId])

  const lastEvent = snapshot?.events.at(-1) ?? null
  const progressPercent = getProgressPercent(snapshot)
  const outputCount = snapshot?.outputs.length ?? 0
  const skippedCount = snapshot?.video_errors.length ?? 0
  const canStop = Boolean(
    trackedSessionId &&
      snapshot &&
      !terminalStatuses.has(snapshot.status) &&
      !snapshot.cancel_requested &&
      !isCancelling,
  )

  async function handleStop() {
    if (!trackedSessionId) {
      return
    }

    setIsCancelling(true)
    setErrorMessage(null)

    try {
      await cancelProcessing(trackedSessionId)
      setSnapshot((current) =>
        current
          ? {
              ...current,
              cancel_requested: true,
            }
          : current,
      )
    } catch (error) {
      setIsCancelling(false)

      if (error instanceof ApiError) {
        setErrorMessage(`${error.payload?.code ?? 'API_ERROR'}: ${error.message}`)
      } else if (error instanceof Error) {
        setErrorMessage(error.message)
      } else {
        setErrorMessage('Unknown error while trying to stop the current run.')
      }
    }
  }

  return (
    <section className="rounded-[2rem] border border-slate-200 bg-white/90 p-5 shadow-[0_20px_70px_rgba(15,23,42,0.06)] sm:p-8">
      <div className="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
        <div className="min-w-0">
          <p className="text-sm font-medium uppercase tracking-[0.24em] text-slate-500">
            Processing status
          </p>
          <h2 className="mt-3 text-2xl font-semibold tracking-[-0.04em] text-slate-950">
            Follow the current run without reading backend logs.
          </h2>
          <p className="mt-3 max-w-2xl text-sm leading-6 text-slate-600">
            Once you start a run, this area refreshes automatically and shows only the progress you
            actually need: what is happening now, how far it got, and whether transcripts are ready.
          </p>
        </div>

        <div className="flex shrink-0 flex-wrap items-center gap-3">
          {canStop ? (
            <button
              type="button"
              onClick={() => void handleStop()}
              className="rounded-full border border-rose-300 bg-rose-50 px-4 py-2 text-sm font-semibold text-rose-900 transition hover:bg-rose-100"
            >
              Stop run
            </button>
          ) : null}
          {snapshot?.cancel_requested && !terminalStatuses.has(snapshot.status) ? (
            <div className="rounded-full border border-amber-300 bg-amber-100 px-3 py-1 text-[11px] font-semibold uppercase tracking-[0.2em] text-amber-900">
              Stopping...
            </div>
          ) : null}
          <div
            className={`rounded-full border px-3 py-1 text-[11px] font-semibold uppercase tracking-[0.2em] ${getConnectionTone(
              streamState,
            )}`}
          >
            {getConnectionLabel(streamState)}
          </div>
        </div>
      </div>

      {errorMessage ? (
        <p className="mt-6 rounded-[1.5rem] border border-rose-300 bg-rose-50 px-4 py-4 text-sm leading-6 text-rose-800">
          {errorMessage}
        </p>
      ) : null}

      {!trackedSessionId && !snapshot ? (
        <div className="mt-6 rounded-[1.75rem] border border-dashed border-slate-300 bg-slate-50 px-5 py-5 text-sm leading-6 text-slate-600">
          Start a session above and this section will switch into a live progress view automatically.
        </div>
      ) : null}

      {trackedSessionId && !snapshot && isLoading ? (
        <div className="mt-6 rounded-[1.75rem] border border-slate-200 bg-slate-50 px-5 py-5 text-sm leading-6 text-slate-600">
          Preparing the live status view for this run.
        </div>
      ) : null}

      {snapshot ? (
        <div className="mt-6 space-y-6">
          <div className="grid gap-6 xl:grid-cols-[1.12fr_0.88fr]">
            <section className="rounded-[1.75rem] border border-slate-900 bg-slate-950 p-5 text-white sm:p-6">
              <div className="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
                <div className="min-w-0">
                  <div
                    className={`inline-flex rounded-full border px-3 py-1 text-[11px] font-semibold uppercase tracking-[0.2em] ${getStatusTone(
                      snapshot.status,
                    )}`}
                  >
                    {formatStatusLabel(snapshot.status)}
                  </div>
                  <h3 className="mt-4 text-2xl font-semibold tracking-[-0.04em] text-white">
                    {getHeadline(snapshot)}
                  </h3>
                  <p className="mt-3 break-words text-sm leading-6 text-slate-300">
                    {getSummary(snapshot, lastEvent)}
                  </p>
                </div>
                <p className="text-sm font-semibold text-slate-300">{progressPercent}%</p>
              </div>

              <div className="mt-6">
                <div className="flex flex-wrap items-center justify-between gap-3 text-sm text-slate-300">
                  <span>
                    {snapshot.current} of {snapshot.total || 0} videos checked
                  </span>
                  <span className="break-words text-right">
                    {snapshot.total
                      ? `${Math.min(snapshot.current, snapshot.total)} / ${snapshot.total}`
                      : 'Waiting for the first update'}
                  </span>
                </div>
                <div className="mt-3 h-3 overflow-hidden rounded-full bg-slate-800">
                  <div
                    className="h-full rounded-full bg-[linear-gradient(90deg,#f59e0b_0%,#0ea5e9_100%)] transition-[width] duration-500"
                    style={{ width: `${progressPercent}%` }}
                  />
                </div>
              </div>
            </section>

            <div className="grid gap-4 sm:grid-cols-3 xl:grid-cols-1">
              <article className="rounded-[1.5rem] border border-slate-200 bg-slate-50/80 p-4">
                <p className="text-xs font-semibold uppercase tracking-[0.22em] text-slate-500">
                  Ready files
                </p>
                <p className="mt-3 text-3xl font-semibold tracking-[-0.04em] text-slate-950">
                  {outputCount}
                </p>
              </article>
              <article className="rounded-[1.5rem] border border-slate-200 bg-slate-50/80 p-4">
                <p className="text-xs font-semibold uppercase tracking-[0.22em] text-slate-500">
                  Skipped videos
                </p>
                <p className="mt-3 text-3xl font-semibold tracking-[-0.04em] text-slate-950">
                  {skippedCount}
                </p>
              </article>
              <article className="rounded-[1.5rem] border border-slate-200 bg-slate-50/80 p-4">
                <p className="text-xs font-semibold uppercase tracking-[0.22em] text-slate-500">
                  Last update
                </p>
                <p className="mt-3 break-words text-sm leading-6 text-slate-700">
                  {formatTimestamp(snapshot.updated_at)}
                </p>
              </article>
            </div>
          </div>
        </div>
      ) : null}
    </section>
  )
}
