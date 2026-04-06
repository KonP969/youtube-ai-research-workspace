import type { SessionError, SummarizationMode, SummarizationStatus } from '../lib/api'

type SummarizationProgressProps = {
  status: SummarizationStatus
  stage: string
  mode: SummarizationMode | null
  provider: string | null
  model: string | null
  currentVideo: number
  totalVideos: number
  currentChunk: number
  totalChunks: number
  completedOutputs: number
  message: string | null
  error: SessionError | null
  updatedAt: string | null
}

const terminalStatuses = new Set<SummarizationStatus>([
  'done',
  'partial_failure',
  'failed',
  'cancelled',
])

function formatLabel(value: string | null | undefined) {
  if (!value) {
    return 'Not started'
  }

  return value.replaceAll('_', ' ')
}

function formatTimestamp(value: string | null) {
  if (!value) {
    return 'Not available yet'
  }

  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString()
}

function getStatusTone(status: SummarizationStatus) {
  if (status === 'done') {
    return 'border-emerald-300 bg-emerald-100 text-emerald-900'
  }

  if (status === 'partial_failure') {
    return 'border-amber-300 bg-amber-100 text-amber-900'
  }

  if (status === 'failed') {
    return 'border-rose-300 bg-rose-100 text-rose-900'
  }

  if (status === 'queued' || status === 'running') {
    return 'border-sky-300 bg-sky-100 text-sky-900'
  }

  return 'border-slate-300 bg-slate-100 text-slate-700'
}

function getProgressPercent(
  status: SummarizationStatus,
  stage: string,
  currentVideo: number,
  totalVideos: number,
  currentChunk: number,
  totalChunks: number,
) {
  if (terminalStatuses.has(status)) {
    return 100
  }

  if (totalVideos <= 0) {
    return status === 'queued' ? 5 : 0
  }

  if (stage === 'aggregating') {
    return 99
  }

  const completedBeforeCurrent = Math.max(0, currentVideo - 1)
  const chunkProgress = totalChunks > 0 ? currentChunk / totalChunks : currentVideo > 0 ? 1 : 0
  return Math.min(99, Math.max(0, Math.round(((completedBeforeCurrent + chunkProgress) / totalVideos) * 100)))
}

function getHeadline(status: SummarizationStatus) {
  switch (status) {
    case 'done':
      return 'Summary files are ready'
    case 'partial_failure':
      return 'Summary finished with partial failures'
    case 'failed':
      return 'Summary run failed'
    case 'queued':
      return 'Summary is queued'
    case 'running':
      return 'Summary is being generated'
    default:
      return 'Summary workspace is idle'
  }
}

export default function SummarizationProgress({
  status,
  stage,
  mode,
  provider,
  model,
  currentVideo,
  totalVideos,
  currentChunk,
  totalChunks,
  completedOutputs,
  message,
  error,
  updatedAt,
}: SummarizationProgressProps) {
  const progressPercent = getProgressPercent(
    status,
    stage,
    currentVideo,
    totalVideos,
    currentChunk,
    totalChunks,
  )

  return (
    <section className="rounded-[1.75rem] border border-slate-200 bg-white p-5">
      <div className="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
        <div className="min-w-0">
          <p className="text-xs font-semibold uppercase tracking-[0.22em] text-slate-500">
            Progress
          </p>
          <h3 className="mt-2 text-lg font-semibold text-slate-950">{getHeadline(status)}</h3>
          <p className="mt-3 text-sm leading-6 text-slate-600">
            {error?.message ??
              message ??
              'Start a summary run to see video-level and chunk-level progress here.'}
          </p>
        </div>

        <div className={`rounded-full border px-3 py-1 text-[11px] font-semibold uppercase tracking-[0.2em] ${getStatusTone(status)}`}>
          {formatLabel(status)}
        </div>
      </div>

      <div className="mt-5 rounded-[1.5rem] border border-slate-900 bg-slate-950 p-5 text-white">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap gap-2">
            {mode ? (
              <span className="rounded-full border border-white/15 bg-white/10 px-3 py-1 text-[11px] font-semibold uppercase tracking-[0.2em] text-slate-200">
                {formatLabel(mode)}
              </span>
            ) : null}
            {provider ? (
              <span className="rounded-full border border-white/15 bg-white/10 px-3 py-1 text-[11px] font-semibold uppercase tracking-[0.2em] text-slate-200">
                {provider}
              </span>
            ) : null}
            {model ? (
              <span className="rounded-full border border-white/15 bg-white/10 px-3 py-1 text-[11px] font-semibold uppercase tracking-[0.2em] text-slate-200">
                {model}
              </span>
            ) : null}
          </div>
          <p className="text-sm font-semibold text-slate-300">{progressPercent}%</p>
        </div>

        <div className="mt-5">
          <div className="flex flex-wrap items-center justify-between gap-3 text-sm text-slate-300">
            <span>
              {totalVideos > 0 ? `${Math.min(currentVideo, totalVideos)} of ${totalVideos} transcript(s)` : 'Waiting for the first summary update'}
            </span>
            <span>{formatLabel(stage)}</span>
          </div>
          <div className="mt-3 h-3 overflow-hidden rounded-full bg-slate-800">
            <div
              className="h-full rounded-full bg-[linear-gradient(90deg,#f59e0b_0%,#0ea5e9_100%)] transition-[width] duration-500"
              style={{ width: `${progressPercent}%` }}
            />
          </div>
        </div>
      </div>

      <div className="mt-5 grid gap-4 sm:grid-cols-3">
        <article className="rounded-[1.35rem] border border-slate-200 bg-slate-50/80 p-4">
          <p className="text-xs font-semibold uppercase tracking-[0.22em] text-slate-500">
            Video progress
          </p>
          <p className="mt-3 text-2xl font-semibold tracking-[-0.04em] text-slate-950">
            {totalVideos ? `${Math.min(currentVideo, totalVideos)} / ${totalVideos}` : '0 / 0'}
          </p>
        </article>
        <article className="rounded-[1.35rem] border border-slate-200 bg-slate-50/80 p-4">
          <p className="text-xs font-semibold uppercase tracking-[0.22em] text-slate-500">
            Chunk progress
          </p>
          <p className="mt-3 text-2xl font-semibold tracking-[-0.04em] text-slate-950">
            {totalChunks ? `${Math.min(currentChunk, totalChunks)} / ${totalChunks}` : 'Waiting'}
          </p>
        </article>
        <article className="rounded-[1.35rem] border border-slate-200 bg-slate-50/80 p-4">
          <p className="text-xs font-semibold uppercase tracking-[0.22em] text-slate-500">
            Summary files
          </p>
          <p className="mt-3 text-2xl font-semibold tracking-[-0.04em] text-slate-950">
            {completedOutputs}
          </p>
          <p className="mt-2 text-xs leading-5 text-slate-500">{formatTimestamp(updatedAt)}</p>
        </article>
      </div>
    </section>
  )
}
