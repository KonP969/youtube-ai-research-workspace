import { useEffect, useRef, useState } from 'react'
import {
  ApiError,
  cancelProcessing,
  createProgressStream,
  getSessionStatus,
  resumeProcessing,
} from '../lib/api'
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
  onNewRun?: () => void
}

type StreamState = 'idle' | 'connecting' | 'live' | 'closed' | 'error'

function formatTimestamp(value: string) {
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString()
}

function formatRemainingCooldown(targetTimestamp: string, nowMs: number) {
  const targetMs = new Date(targetTimestamp).getTime()
  if (Number.isNaN(targetMs) || targetMs <= nowMs) {
    return null
  }

  const remainingSeconds = Math.ceil((targetMs - nowMs) / 1000)
  if (remainingSeconds < 60) {
    return `${remainingSeconds.toString()}s`
  }

  const minutes = Math.floor(remainingSeconds / 60)
  const seconds = remainingSeconds % 60
  return seconds === 0 ? `${minutes.toString()}m` : `${minutes.toString()}m ${seconds.toString()}s`
}

function formatRemainingCooldownLong(targetTimestamp: string, nowMs: number) {
  const targetMs = new Date(targetTimestamp).getTime()
  if (Number.isNaN(targetMs) || targetMs <= nowMs) {
    return null
  }

  const remainingSeconds = Math.ceil((targetMs - nowMs) / 1000)
  const hours = Math.floor(remainingSeconds / 3600)
  const minutes = Math.floor((remainingSeconds % 3600) / 60)
  const seconds = remainingSeconds % 60
  const segments = []

  if (hours > 0) {
    segments.push(`${hours.toString()}h`)
  }
  if (minutes > 0 || hours > 0) {
    segments.push(`${minutes.toString()}m`)
  }
  segments.push(`${seconds.toString()}s`)

  return segments.join(' ')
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

function getEffectiveProgress(snapshot: SessionSnapshot | null) {
  if (!snapshot) {
    return { current: 0, total: 0 }
  }

  const resumeBaseline =
    snapshot.run_context.is_resume_run && snapshot.status === 'running'
      ? snapshot.run_context.completed_videos_before_resume
      : 0
  const effectiveCurrent = Math.max(snapshot.current, resumeBaseline)
  const effectiveTotal =
    snapshot.total > 0
      ? snapshot.total
      : snapshot.run_context.is_resume_run
        ? snapshot.run_context.total_videos
        : 0

  return {
    current: effectiveCurrent,
    total: effectiveTotal,
  }
}

function getProgressPercent(snapshot: SessionSnapshot | null) {
  if (!snapshot) {
    return 0
  }

  const { current, total } = getEffectiveProgress(snapshot)
  if (total > 0) {
    return Math.min(100, Math.round((current / total) * 100))
  }

  return terminalStatuses.has(snapshot.status) ? 100 : 0
}

function describeEvent(event: SessionEvent) {
  if (event.message) {
    return event.message
  }

  if (event.video_title) {
    return event.video_title
  }

  return `${formatStatusLabel(event.status)} update`
}

function getStatusBadgeClass(status: SessionStatus) {
  if (status === 'done') {
    return 'pill-badge pill-badge--emerald'
  }
  if (status === 'partial_failure') {
    return 'pill-badge pill-badge--accent'
  }
  if (status === 'failed') {
    return 'pill-badge pill-badge--rose'
  }
  return 'pill-badge pill-badge--sky'
}

export default function SessionProbe({
  sessionId: seededSessionId = '',
  onSnapshotChange,
  onNewRun,
}: SessionProbeProps) {
  const initialSessionId = seededSessionId || querySessionId
  const [trackedSessionId, setTrackedSessionId] = useState(initialSessionId)
  const [snapshot, setSnapshot] = useState<SessionSnapshot | null>(null)
  const [errorMessage, setErrorMessage] = useState<string | null>(null)
  const [streamState, setStreamState] = useState<StreamState>('idle')
  const [isLoading, setIsLoading] = useState(false)
  const [isCancelling, setIsCancelling] = useState(false)
  const [isResuming, setIsResuming] = useState(false)
  const [nowMs, setNowMs] = useState(() => Date.now())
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
        cancel_requested: payload.cancel_requested ?? current.cancel_requested,
        current: payload.current,
        total: payload.total > 0 ? payload.total : current.total,
        error_info: payload.error_info ?? current.error_info,
        outputs: payload.outputs ?? current.outputs,
        video_errors: payload.video_errors ?? current.video_errors,
        resume: payload.resume ?? current.resume,
        run_context: payload.run_context ?? current.run_context,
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
      setErrorMessage(
        (current) => current ?? 'Live updates were interrupted. Refresh the page or start a new run.',
      )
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
    if (!snapshot?.resume.can_resume) {
      return
    }

    const intervalId = window.setInterval(() => {
      setNowMs(Date.now())
    }, 1000)

    return () => {
      window.clearInterval(intervalId)
    }
  }, [snapshot?.resume.can_resume, snapshot?.resume.resume_after])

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

  const effectiveProgress = getEffectiveProgress(snapshot)
  const progressPercent = getProgressPercent(snapshot)
  const outputCount = snapshot?.outputs.length ?? 0
  const skippedCount = snapshot?.video_errors.length ?? 0
  const resumeAfter = snapshot?.resume.resume_after ?? null
  const remainingCooldown = resumeAfter ? formatRemainingCooldown(resumeAfter, nowMs) : null
  const remainingCooldownLong = resumeAfter
    ? formatRemainingCooldownLong(resumeAfter, nowMs)
    : null
  const isCooldownActive = Boolean(remainingCooldown)
  const nextResumeVideo = snapshot?.resume.remaining_videos[0]?.title ?? null
  const activeRunContext = snapshot?.run_context ?? null
  const recentEvents = snapshot?.events.slice(-8) ?? []
  const canStop = Boolean(
    trackedSessionId &&
      snapshot &&
      !terminalStatuses.has(snapshot.status) &&
      !snapshot.cancel_requested &&
      !isCancelling,
  )
  const canResume = Boolean(
    trackedSessionId &&
      snapshot &&
      snapshot.resume.can_resume &&
      terminalStatuses.has(snapshot.status) &&
      !isResuming &&
      !isCooldownActive,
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

  async function handleResume() {
    if (!trackedSessionId) {
      return
    }

    setIsResuming(true)
    setErrorMessage(null)

    try {
      await resumeProcessing(trackedSessionId)
      setSnapshot((current) =>
        current
          ? {
              ...current,
              status: 'running',
              error: null,
              error_info: null,
              resume: {
                ...current.resume,
                can_resume: false,
                updated_at: new Date().toISOString(),
              },
              run_context: {
                ...current.run_context,
                is_resume_run: true,
                resumed_from_video: current.resume.completed_videos + 1,
                completed_videos_before_resume: current.resume.completed_videos,
                total_videos: current.resume.total_videos,
                pending_videos: current.resume.remaining_videos.length,
                next_video_title: current.resume.remaining_videos[0]?.title ?? null,
                resume_strategy: current.resume.resume_strategy,
                message:
                  current.resume.message ??
                  `Resuming from video ${(current.resume.completed_videos + 1).toString()} without re-scraping the saved transcripts.`,
                started_at: new Date().toISOString(),
                last_blocked_at: current.resume.blocked_at,
                risk_level: current.resume.risk_level,
                suggested_max_videos: current.resume.suggested_max_videos,
                updated_at: new Date().toISOString(),
              },
            }
          : current,
      )
      await new Promise((resolve) => {
        window.setTimeout(resolve, 250)
      })
      await loadSession(trackedSessionId)
    } catch (error) {
      if (error instanceof ApiError) {
        setErrorMessage(`${error.payload?.code ?? 'API_ERROR'}: ${error.message}`)
      } else if (error instanceof Error) {
        setErrorMessage(error.message)
      } else {
        setErrorMessage('Unknown error while trying to resume the blocked run.')
      }
    } finally {
      setIsResuming(false)
    }
  }

  if (!trackedSessionId && !snapshot) {
    return (
      <div className="app-frame">
        <div className="rounded-[10px] border border-dashed border-slate-300 bg-slate-50 px-5 py-5 text-sm leading-6 text-slate-600">
          Start a session above and this section will switch into a live progress view automatically.
        </div>
      </div>
    )
  }

  if (trackedSessionId && !snapshot && isLoading) {
    return (
      <div className="app-frame">
        <div className="rounded-[10px] border border-slate-200 bg-slate-50 px-5 py-5 text-sm leading-6 text-slate-600">
          Preparing the live status view for this run.
        </div>
      </div>
    )
  }

  return (
    <div className="app-frame">
      <div className="mb-5 flex items-center justify-between gap-4">
        <div className="flex items-center gap-2">
          <span className="brand-mark">
            <svg width="10" height="10" viewBox="0 0 10 10" fill="none" aria-hidden="true">
              <polygon points="3.5,2 8.5,5 3.5,8" fill="white" />
            </svg>
          </span>
          <span className="text-[13px] font-semibold text-slate-500">Active run</span>
        </div>
        <button
          type="button"
          onClick={onNewRun}
          className="action-button border-transparent bg-transparent !px-0 text-slate-500 hover:!bg-transparent"
        >
          ← New scrape
        </button>
      </div>

      {errorMessage ? (
        <p className="mb-3 rounded-[10px] border border-rose-300 bg-rose-50 px-4 py-3 text-sm leading-6 text-rose-800">
          {errorMessage}
        </p>
      ) : null}

      {snapshot?.resume.can_resume ? (
        <div className="mb-3 rounded-[12px] border border-amber-300 bg-amber-50 px-4 py-4">
          <p className="editorial-label text-amber-800">Resume checkpoint</p>
          <p className="mt-3 text-sm leading-6 text-amber-900">
            {snapshot.resume.message ??
              'You can continue this run from the exact video where YouTube interrupted the requests.'}
          </p>
          <p className="mt-2 text-sm leading-6 text-amber-900">
            {isCooldownActive && resumeAfter
              ? `Recommended cooldown ends at ${formatTimestamp(resumeAfter)}.`
              : 'The recommended cooldown has passed. You can resume now.'}
            {nextResumeVideo ? ` Next video: ${nextResumeVideo}.` : ''}
          </p>
          {snapshot.resume.warning_message ? (
            <p className="mt-2 text-sm leading-6 text-amber-900">{snapshot.resume.warning_message}</p>
          ) : null}
          {snapshot.resume.original_error_message ? (
            <p className="mt-2 text-xs leading-6 text-amber-800">
              Backend signal: {snapshot.resume.original_error_message}
            </p>
          ) : null}
          {remainingCooldownLong ? (
            <div className="mt-4 inline-flex rounded-full border border-amber-300 bg-white px-4 py-2 text-sm font-semibold text-amber-950">
              Cooldown countdown: {remainingCooldownLong}
            </div>
          ) : null}
          <div className="mt-4">
            <button
              type="button"
              onClick={() => void handleResume()}
              disabled={!canResume}
              className="action-button action-button--accent"
            >
              {isResuming
                ? 'Resuming...'
                : isCooldownActive
                  ? `Resume from the last video in ${remainingCooldown}`
                  : 'Resume from the last video now'}
            </button>
          </div>
        </div>
      ) : null}

      {activeRunContext?.is_resume_run &&
      snapshot &&
      !snapshot.resume.can_resume &&
      !terminalStatuses.has(snapshot.status) ? (
        <div className="mb-3 rounded-[12px] border border-sky-300 bg-sky-50 px-4 py-4">
          <p className="editorial-label text-sky-800">Resume in progress</p>
          <p className="mt-3 text-sm leading-6 text-sky-900">
            {activeRunContext.message ??
              'The session resumed from the saved checkpoint and is skipping already saved transcripts.'}
          </p>
        </div>
      ) : null}

      {snapshot ? (
        <div className="space-y-3">
          <section className="paper-panel p-4">
            <div className="mb-3 flex items-start justify-between gap-3">
              <div>
                <div className="text-[15px] font-semibold tracking-[-0.02em] text-slate-950">
                  {snapshot.status === 'done'
                    ? 'Transcripts ready'
                    : snapshot.status === 'running'
                      ? 'Collecting captions...'
                      : 'Processing'}
                </div>
                <div className="text-[13px] text-slate-500">
                  {snapshot.status === 'done'
                    ? `Saved ${outputCount} transcript files.`
                    : `Checked ${effectiveProgress.current} of ${effectiveProgress.total || 0} videos so far.`}
                </div>
              </div>
              <span className={getStatusBadgeClass(snapshot.status)}>
                {formatStatusLabel(snapshot.status)}
              </span>
            </div>

            <div className="h-1 overflow-hidden rounded-full bg-slate-200">
              <div
                className={`h-full rounded-full ${snapshot.status === 'done' ? 'bg-emerald-600' : 'bg-amber-500'} transition-[width] duration-500`}
                style={{ width: `${progressPercent}%` }}
              />
            </div>
            <div className="mt-1.5 flex justify-between">
              <span className="text-[12px] text-slate-500">
                {effectiveProgress.current} / {effectiveProgress.total || 0} videos
              </span>
              <span className="text-[12px] font-semibold text-slate-500">{progressPercent}%</span>
            </div>
          </section>

          <div className="metric-grid grid-cols-3">
            <article className="metric-card">
              <p className="metric-card__label">Ready files</p>
              <p className="metric-card__value">{outputCount}</p>
            </article>
            <article className="metric-card">
              <p className="metric-card__label">Skipped</p>
              <p className="metric-card__value">{skippedCount}</p>
            </article>
            <article className="metric-card">
              <p className="metric-card__label">Last update</p>
              <p className="metric-card__meta">{formatTimestamp(snapshot.updated_at)}</p>
            </article>
          </div>

          <section className="paper-panel p-4">
            <div className="terminal-panel">
              {recentEvents.length ? (
                recentEvents.map((event) => (
                  <div key={`${event.created_at}-${event.status}-${event.current}`} className="terminal-line">
                    <span className="terminal-line__content">
                      {terminalStatuses.has(event.status as SessionStatus)
                        ? '✓'
                        : event.status === 'running'
                          ? '↻'
                          : '•'}{' '}
                      {describeEvent(event)}
                    </span>
                  </div>
                ))
              ) : (
                <div className="terminal-line">
                  <span className="terminal-line__content">Waiting for the first live update...</span>
                </div>
              )}
            </div>
          </section>

          {canStop ? (
            <div className="text-right">
              <button type="button" onClick={() => void handleStop()} className="action-button action-button--danger">
                Stop run
              </button>
            </div>
          ) : null}
        </div>
      ) : null}

      {snapshot?.cancel_requested && snapshot && !terminalStatuses.has(snapshot.status) ? (
        <div className="mt-3">
          <span className="pill-badge pill-badge--accent">Stopping...</span>
        </div>
      ) : null}

      {streamState === 'error' ? (
        <div className="mt-3">
          <span className="pill-badge pill-badge--rose">Update issue</span>
        </div>
      ) : null}
    </div>
  )
}
