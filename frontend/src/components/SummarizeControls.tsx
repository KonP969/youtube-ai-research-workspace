import type { SummarizationMode, SummarizationStatus } from '../lib/api'

type SummarizeControlsProps = {
  mode: SummarizationMode
  transcriptCount: number
  selectedTranscriptCount: number
  summaryCount: number
  summarizationStatus: SummarizationStatus
  isStarting: boolean
  disabledReason: string | null
  onModeChange: (mode: SummarizationMode) => void
  onStart: () => void
}

const modeCards: Array<{
  mode: SummarizationMode
  label: string
  description: string
}> = [
  {
    mode: 'single',
    label: 'Single transcript',
    description: 'Use exactly one selected transcript file as the source.',
  },
  {
    mode: 'selection',
    label: 'Selected group',
    description: 'Merge insights from two or more selected transcript files.',
  },
  {
    mode: 'channel',
    label: 'Whole channel',
    description: 'Build one report from all transcript files in this session.',
  },
]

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

function formatStatusLabel(status: SummarizationStatus) {
  return status.replaceAll('_', ' ')
}

export default function SummarizeControls({
  mode,
  transcriptCount,
  selectedTranscriptCount,
  summaryCount,
  summarizationStatus,
  isStarting,
  disabledReason,
  onModeChange,
  onStart,
}: SummarizeControlsProps) {
  return (
    <section className="rounded-[1.75rem] border border-slate-200 bg-white p-5">
      <div className="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
        <div className="min-w-0">
          <p className="text-xs font-semibold uppercase tracking-[0.22em] text-slate-500">
            Summaries
          </p>
          <h3 className="mt-2 text-lg font-semibold text-slate-950">
            Choose the report scope
          </h3>
          <p className="mt-3 text-sm leading-6 text-slate-600">
            Current transcript selection controls the single and selected-group modes.
          </p>
        </div>

        <div
          className={`rounded-full border px-3 py-1 text-[11px] font-semibold uppercase tracking-[0.2em] ${getStatusTone(
            summarizationStatus,
          )}`}
        >
          {formatStatusLabel(summarizationStatus)}
        </div>
      </div>

      <div className="mt-5 grid gap-3 lg:grid-cols-3">
        {modeCards.map((card) => {
          const isActive = card.mode === mode
          return (
            <button
              key={card.mode}
              type="button"
              onClick={() => onModeChange(card.mode)}
              className={`rounded-[1.35rem] border px-4 py-4 text-left transition ${
                isActive
                  ? 'border-slate-950 bg-slate-950 text-white'
                  : 'border-slate-200 bg-slate-50 text-slate-800 hover:border-slate-300 hover:bg-white'
              }`}
            >
              <p className="text-sm font-semibold">{card.label}</p>
              <p className={`mt-2 text-xs leading-5 ${isActive ? 'text-slate-300' : 'text-slate-500'}`}>
                {card.description}
              </p>
            </button>
          )
        })}
      </div>

      <div className="mt-5 grid gap-4 sm:grid-cols-3">
        <article className="rounded-[1.35rem] border border-slate-200 bg-slate-50/80 p-4">
          <p className="text-xs font-semibold uppercase tracking-[0.22em] text-slate-500">
            Transcript files
          </p>
          <p className="mt-3 text-3xl font-semibold tracking-[-0.04em] text-slate-950">
            {transcriptCount}
          </p>
        </article>
        <article className="rounded-[1.35rem] border border-slate-200 bg-slate-50/80 p-4">
          <p className="text-xs font-semibold uppercase tracking-[0.22em] text-slate-500">
            Selected transcripts
          </p>
          <p className="mt-3 text-3xl font-semibold tracking-[-0.04em] text-slate-950">
            {selectedTranscriptCount}
          </p>
        </article>
        <article className="rounded-[1.35rem] border border-slate-200 bg-slate-50/80 p-4">
          <p className="text-xs font-semibold uppercase tracking-[0.22em] text-slate-500">
            Existing summary files
          </p>
          <p className="mt-3 text-3xl font-semibold tracking-[-0.04em] text-slate-950">
            {summaryCount}
          </p>
        </article>
      </div>

      <div className="mt-5 rounded-[1.35rem] border border-slate-200 bg-slate-50/80 p-4">
        <p className="text-sm leading-6 text-slate-600">
          {disabledReason ?? 'The current selection is valid. You can start the summary run now.'}
        </p>
        <button
          type="button"
          onClick={onStart}
          disabled={Boolean(disabledReason) || isStarting || summarizationStatus === 'queued' || summarizationStatus === 'running'}
          className="mt-4 rounded-full bg-slate-950 px-5 py-3 text-sm font-semibold text-white transition hover:bg-slate-800 disabled:cursor-not-allowed disabled:opacity-60"
        >
          {isStarting
            ? 'Starting summary...'
            : summarizationStatus === 'queued' || summarizationStatus === 'running'
              ? 'Summary in progress'
              : 'Generate summary'}
        </button>
      </div>
    </section>
  )
}
