import { useState } from 'react'
import type { FormEvent } from 'react'
import { startTransition } from 'react'
import { ApiError, startProcessing } from '../lib/api'
import type { ProcessSessionRequest, ProcessSessionResponse } from '../lib/api'
import {
  getSelectionHint,
  getSelectionLabel,
  getSelectionSummary,
  validateChannelUrl,
  validateSelectionValue,
} from '../lib/validation'

type ChannelFormProps = {
  onSessionCreated: (sessionId: string) => void
}

type FormState = {
  channelUrl: string
  option: NonNullable<ProcessSessionRequest['option']>
  value: string
  consolidate: boolean
}

type TouchedState = {
  channelUrl: boolean
  value: boolean
}

type SubmissionState = {
  response: ProcessSessionResponse
  request: Required<Pick<ProcessSessionRequest, 'channelUrl' | 'option' | 'value' | 'consolidate'>>
}

const initialFormState: FormState = {
  channelUrl: '',
  option: 'videos',
  value: '5',
  consolidate: false,
}

export default function ChannelForm({ onSessionCreated }: ChannelFormProps) {
  const [form, setForm] = useState<FormState>(initialFormState)
  const [touched, setTouched] = useState<TouchedState>({ channelUrl: false, value: false })
  const [submitAttempted, setSubmitAttempted] = useState(false)
  const [isSubmitting, setIsSubmitting] = useState(false)
  const [submission, setSubmission] = useState<SubmissionState | null>(null)
  const [requestError, setRequestError] = useState<string | null>(null)

  const channelUrlError = validateChannelUrl(form.channelUrl)
  const valueError = validateSelectionValue(form.option, form.value)
  const parsedValue = Number.parseInt(form.value, 10)

  function patchForm(patch: Partial<FormState>) {
    setForm((current) => ({ ...current, ...patch }))
    setSubmission(null)
    setRequestError(null)
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setSubmitAttempted(true)
    setTouched({ channelUrl: true, value: true })
    setRequestError(null)
    setSubmission(null)

    if (channelUrlError || valueError) {
      return
    }

    const payload = {
      channelUrl: form.channelUrl.trim(),
      option: form.option,
      value: parsedValue,
      consolidate: form.consolidate,
    } satisfies Required<
      Pick<ProcessSessionRequest, 'channelUrl' | 'option' | 'value' | 'consolidate'>
    >

    setIsSubmitting(true)

    try {
      const response = await startProcessing(payload)
      setSubmission({ response, request: payload })

      startTransition(() => {
        onSessionCreated(response.sessionId)
      })
    } catch (error) {
      if (error instanceof ApiError) {
        setRequestError(`${error.payload?.code ?? 'API_ERROR'}: ${error.message}`)
      } else if (error instanceof Error) {
        setRequestError(error.message)
      } else {
        setRequestError('Unknown error while creating a new session.')
      }
    } finally {
      setIsSubmitting(false)
    }
  }

  function showFieldError(field: keyof TouchedState) {
    return submitAttempted || touched[field]
  }

  return (
    <section className="relative overflow-hidden rounded-[2rem] border border-white/70 bg-white/90 p-5 shadow-[0_24px_80px_rgba(15,23,42,0.08)] backdrop-blur sm:p-8 md:p-10">
      <div className="absolute inset-x-0 top-0 h-32 bg-[radial-gradient(circle_at_top_left,_rgba(245,158,11,0.16),_transparent_70%)]" />
      <div className="relative flex flex-col gap-7">
        <div className="flex flex-wrap items-center gap-3 text-[11px] font-semibold uppercase tracking-[0.18em] text-slate-600">
          <span className="rounded-full bg-slate-950 px-4 py-2 text-white">Start here</span>
          <span className="rounded-full border border-amber-300 bg-amber-100/80 px-4 py-2 text-amber-900">
            Paste channel and run
          </span>
        </div>

        <div className="max-w-4xl min-w-0">
          <p className="text-sm font-medium uppercase tracking-[0.3em] text-slate-500">
            YouTube Transcript Scraper
          </p>
          <h1 className="mt-4 max-w-[10ch] break-words text-[clamp(2.6rem,6vw,4.7rem)] font-semibold leading-[0.94] tracking-[-0.05em] text-slate-950">
            Turn a YouTube channel into ready-to-use transcripts.
          </h1>
          <p className="mt-5 max-w-3xl break-words text-base leading-7 text-slate-700 sm:text-lg">
            Paste a channel URL, choose how much content to scan, and start the run. The app will
            fetch videos, collect available captions, and prepare transcripts for preview or export.
          </p>
        </div>

        <form className="grid gap-6" onSubmit={handleSubmit} noValidate>
          <div className="grid gap-3 rounded-[1.75rem] border border-amber-200 bg-[linear-gradient(180deg,rgba(255,251,235,0.95),rgba(255,255,255,0.92))] p-4 shadow-[0_18px_45px_rgba(245,158,11,0.08)] sm:p-5">
            <label
              htmlFor="channelUrl"
              className="text-sm font-semibold uppercase tracking-[0.2em] text-slate-950"
            >
              Channel URL
            </label>
            <input
              id="channelUrl"
              name="channelUrl"
              value={form.channelUrl}
              onChange={(event) => {
                patchForm({ channelUrl: event.target.value })
              }}
              onBlur={() => {
                setTouched((current) => ({ ...current, channelUrl: true }))
              }}
              placeholder="https://www.youtube.com/@cspenn"
              autoComplete="off"
              className={`w-full rounded-[1.5rem] border px-4 py-4 text-sm text-slate-950 shadow-[0_10px_30px_rgba(15,23,42,0.05),inset_0_1px_2px_rgba(15,23,42,0.03)] outline-none transition sm:text-base ${
                showFieldError('channelUrl') && channelUrlError
                  ? 'border-rose-400 bg-rose-50 focus:border-rose-500'
                  : 'border-amber-300 bg-white focus:border-slate-950'
              }`}
            />
            <p
              className={`text-sm leading-6 ${
                showFieldError('channelUrl') && channelUrlError ? 'text-rose-700' : 'text-slate-500'
              }`}
            >
              {showFieldError('channelUrl') && channelUrlError
                ? channelUrlError
                : 'Use a public youtube.com @handle URL, for example https://www.youtube.com/@cspenn.'}
            </p>
          </div>

          <div className="grid gap-5 xl:grid-cols-[minmax(0,1fr)_13.5rem] xl:items-start">
            <fieldset className="min-w-0 rounded-[1.75rem] border border-slate-200 bg-slate-50/70 p-4 sm:p-5">
              <legend className="text-sm font-semibold uppercase tracking-[0.2em] text-slate-950">
                What should we scan?
              </legend>
              <div className="mt-4 grid gap-3 md:grid-cols-2">
                {[
                  {
                    value: 'videos',
                    label: 'Recent videos',
                    description: 'Newest uploads only.',
                  },
                  {
                    value: 'months',
                    label: 'Months back',
                    description: 'Videos from the last few months.',
                  },
                ].map((option) => {
                  const isActive = form.option === option.value

                  return (
                    <button
                      key={option.value}
                      type="button"
                      onClick={() => {
                        patchForm({ option: option.value as FormState['option'] })
                      }}
                      className={`min-w-0 rounded-[1.5rem] border px-4 py-4 text-left transition ${
                        isActive
                          ? 'border-slate-950 bg-slate-950 text-white shadow-[0_12px_30px_rgba(15,23,42,0.18)]'
                          : 'border-slate-200 bg-white text-slate-900 hover:border-slate-300'
                      }`}
                    >
                      <p className="break-words text-sm font-semibold">{option.label}</p>
                      <p
                        className={`mt-2 break-words text-sm leading-6 ${
                          isActive ? 'text-slate-300' : 'text-slate-600'
                        }`}
                      >
                        {option.description}
                      </p>
                    </button>
                  )
                })}
              </div>
            </fieldset>

            <div className="grid max-w-[13.5rem] gap-2 rounded-[1.75rem] border border-slate-200 bg-slate-50/70 p-4 sm:p-5 xl:justify-self-end">
              <label
                htmlFor="value"
                className="text-sm font-semibold uppercase tracking-[0.2em] text-slate-950"
              >
                {getSelectionLabel(form.option)}
              </label>
              <input
                id="value"
                name="value"
                type="number"
                min="1"
                step="1"
                inputMode="numeric"
                value={form.value}
                onChange={(event) => {
                  patchForm({ value: event.target.value })
                }}
                onBlur={() => {
                  setTouched((current) => ({ ...current, value: true }))
                }}
                className={`w-full rounded-[1.5rem] border px-4 py-4 text-center text-3xl font-semibold tracking-[-0.05em] text-slate-950 shadow-[inset_0_1px_2px_rgba(15,23,42,0.03)] outline-none transition ${
                  showFieldError('value') && valueError
                    ? 'border-rose-400 bg-rose-50 focus:border-rose-500'
                    : 'border-slate-200 bg-white focus:border-sky-500'
                }`}
              />
              <p
                className={`text-sm leading-6 ${
                  showFieldError('value') && valueError ? 'text-rose-700' : 'text-slate-500'
                }`}
              >
                {showFieldError('value') && valueError ? valueError : getSelectionHint(form.option)}
              </p>
            </div>
          </div>

          <label className="flex items-start gap-3 rounded-[1.5rem] border border-slate-200 bg-slate-50/80 px-4 py-4 text-sm text-slate-700">
            <input
              type="checkbox"
              checked={form.consolidate}
              onChange={(event) => {
                patchForm({ consolidate: event.target.checked })
              }}
              className="mt-1 h-4 w-4 rounded border-slate-300 text-slate-950 focus:ring-slate-950"
            />
            <span className="leading-6">
              Also create <span className="font-mono">__CONSOLIDATED_TRANSCRIPTIONS.txt</span> for
              one clean file with all collected transcripts.
            </span>
          </label>

          <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
            <div className="max-w-2xl text-sm leading-6 text-slate-600">
              English is used by default. If some videos do not expose subtitles, the app skips
              them and still saves the transcripts it can collect.
            </div>
            <button
              type="submit"
              disabled={isSubmitting}
              className="w-full rounded-[1.5rem] bg-slate-950 px-6 py-4 text-sm font-semibold text-white transition hover:bg-slate-800 disabled:cursor-not-allowed disabled:opacity-60 sm:w-auto"
            >
              {isSubmitting ? 'Starting session...' : 'Start processing'}
            </button>
          </div>
        </form>

        {requestError ? (
          <p className="rounded-[1.5rem] border border-rose-300 bg-rose-50 px-4 py-4 text-sm text-rose-800">
            {requestError}
          </p>
        ) : null}

        {submission ? (
          <section className="grid gap-4 rounded-[1.75rem] border border-emerald-300 bg-emerald-50 p-5 lg:grid-cols-[0.92fr_1.08fr]">
            <div className="min-w-0">
              <p className="text-xs font-semibold uppercase tracking-[0.22em] text-emerald-800">
                Processing started
              </p>
              <h2 className="mt-3 text-2xl font-semibold tracking-[-0.04em] text-slate-950">
                Your run is now in progress.
              </h2>
              <p className="mt-3 text-sm leading-6 text-slate-700">
                {submission.response.message} The progress panel below will update automatically as
                the app checks videos and saves transcripts.
              </p>
            </div>
            <dl className="grid gap-3 sm:grid-cols-3">
              <div className="rounded-3xl border border-emerald-200 bg-white/70 p-4">
                <dt className="text-xs font-semibold uppercase tracking-[0.22em] text-slate-500">
                  Scope
                </dt>
                <dd className="mt-3 text-sm text-slate-950">
                  {getSelectionSummary(submission.request.option, submission.request.value)}
                </dd>
              </div>
              <div className="rounded-3xl border border-emerald-200 bg-white/70 p-4">
                <dt className="text-xs font-semibold uppercase tracking-[0.22em] text-slate-500">
                  Channel
                </dt>
                <dd className="mt-3 break-words text-sm leading-6 text-slate-950">
                  {submission.request.channelUrl}
                </dd>
              </div>
              <div className="rounded-3xl border border-emerald-200 bg-white/70 p-4">
                <dt className="text-xs font-semibold uppercase tracking-[0.22em] text-slate-500">
                  Extra export
                </dt>
                <dd className="mt-3 text-sm text-slate-950">
                  {submission.request.consolidate ? 'Combined transcript enabled' : 'Separate files only'}
                </dd>
              </div>
            </dl>
          </section>
        ) : null}
      </div>
    </section>
  )
}
