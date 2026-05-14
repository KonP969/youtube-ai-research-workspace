import { useState } from 'react'
import type { FormEvent } from 'react'
import { startTransition } from 'react'
import { ApiError, startProcessing } from '../lib/api'
import type { ProcessSessionRequest } from '../lib/api'
import {
  getSelectionHint,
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

const initialFormState: FormState = {
  channelUrl: '',
  option: 'videos',
  value: '5',
  consolidate: false,
}

function formatRequestError(error: ApiError) {
  const code = error.payload?.code ?? 'API_ERROR'
  const details = error.payload?.details

  if (code === 'MONTH_SCOPE_EXCEEDS_SAFE_LIMIT' && details) {
    const requestedMonths =
      typeof details.requestedMonths === 'number' ? details.requestedMonths : null
    const detectedVideos =
      typeof details.detectedVideos === 'number' ? details.detectedVideos : null
    const recommendedMaxVideos =
      typeof details.recommendedMaxVideos === 'number' ? details.recommendedMaxVideos : 20
    const suggestedMonths =
      typeof details.suggestedMonths === 'number' ? details.suggestedMonths : null

    if (requestedMonths && detectedVideos) {
      return suggestedMonths
        ? `This channel has about ${detectedVideos} videos in the last ${requestedMonths} month(s). To reduce block risk, narrow the range to about ${suggestedMonths} month(s) or switch to recent videos and stay near ${recommendedMaxVideos} videos.`
        : `This channel has about ${detectedVideos} videos in the recent month range. To reduce block risk, switch to recent videos and stay near ${recommendedMaxVideos} videos.`
    }
  }

  return `${code}: ${error.message}`
}

export default function ChannelForm({ onSessionCreated }: ChannelFormProps) {
  const [form, setForm] = useState<FormState>(initialFormState)
  const [touched, setTouched] = useState<TouchedState>({ channelUrl: false, value: false })
  const [submitAttempted, setSubmitAttempted] = useState(false)
  const [isSubmitting, setIsSubmitting] = useState(false)
  const [requestError, setRequestError] = useState<string | null>(null)

  const channelUrlError = validateChannelUrl(form.channelUrl)
  const valueError = validateSelectionValue(form.option, form.value)
  const parsedValue = Number.parseInt(form.value, 10)

  function patchForm(patch: Partial<FormState>) {
    setForm((current) => ({ ...current, ...patch }))
    setRequestError(null)
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setSubmitAttempted(true)
    setTouched({ channelUrl: true, value: true })
    setRequestError(null)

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

      startTransition(() => {
        onSessionCreated(response.sessionId)
      })
    } catch (error) {
      if (error instanceof ApiError) {
        setRequestError(formatRequestError(error))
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
    <div className="app-frame">
      <div className="mb-6">
        <div className="mb-2 flex items-center gap-2">
          <span className="brand-mark">
            <svg width="10" height="10" viewBox="0 0 10 10" fill="none" aria-hidden="true">
              <polygon points="3.5,2 8.5,5 3.5,8" fill="white" />
            </svg>
          </span>
          <span className="text-[13px] font-semibold text-slate-500">YouTube Transcript Scraper</span>
        </div>
        <h1 className="text-[20px] font-semibold tracking-[-0.03em] text-slate-950">
          Turn a channel into transcript files
        </h1>
      </div>

      <section className="paper-panel p-4">
        <form onSubmit={handleSubmit} noValidate>
          <div className="mb-4">
            <label htmlFor="channelUrl" className="editorial-label">
              Channel URL
            </label>
            <div className="mt-1.5">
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
                placeholder="https://www.youtube.com/@handle"
                autoComplete="off"
                className={`form-input ${
                  showFieldError('channelUrl') && channelUrlError ? 'border-rose-400' : ''
                }`}
              />
            </div>
            <div
              className={`mt-1 text-[12px] ${
                showFieldError('channelUrl') && channelUrlError ? 'text-rose-700' : 'text-slate-500'
              }`}
            >
              {showFieldError('channelUrl') && channelUrlError ? (
                channelUrlError
              ) : (
                <>
                  Public @handle URL - e.g. <span className="font-mono text-slate-950">youtube.com/@cspenn</span>
                </>
              )}
            </div>
          </div>

          <div className="my-0 h-px bg-[color:var(--border)]" />

          <div className="my-4">
            <div className="mb-2 flex items-center justify-between">
              <span className="editorial-label">Scan range</span>
            </div>
            <div className="mb-2 grid grid-cols-2 gap-2">
              {[
                {
                  value: 'videos',
                  label: 'Recent videos',
                  description: 'Newest uploads',
                },
                {
                  value: 'months',
                  label: 'Months back',
                  description: 'Date window',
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
                    className="option-card"
                    data-active={isActive}
                  >
                    <div className="text-[13px] font-semibold">{option.label}</div>
                    <div className={`mt-0.5 text-[12px] ${isActive ? 'text-slate-300' : 'text-slate-500'}`}>
                      {option.description}
                    </div>
                  </button>
                )
              })}
            </div>
            <div className="flex items-center gap-2">
              <div className="flex-1 text-[13px] text-slate-500">
                {form.option === 'videos' ? 'How many recent videos?' : 'How many months back?'}
              </div>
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
                className={`form-input !w-20 text-center !text-[16px] !font-semibold ${
                  showFieldError('value') && valueError ? 'border-rose-400' : ''
                }`}
              />
            </div>
            {showFieldError('value') && valueError ? (
              <div className="mt-2 text-[12px] text-rose-700">{valueError}</div>
            ) : (
              <div className="mt-2 text-[12px] text-slate-500">{getSelectionHint(form.option)}</div>
            )}
          </div>

          <div className="my-0 h-px bg-[color:var(--border)]" />

          <div className="my-3.5">
            <label className="flex cursor-pointer items-start gap-2">
              <input
                type="checkbox"
                checked={form.consolidate}
                onChange={(event) => {
                  patchForm({ consolidate: event.target.checked })
                }}
                className="mt-0.5 h-4 w-4 rounded border-slate-300 text-slate-950 focus:ring-slate-950"
              />
              <span className="text-[13px] leading-6 text-slate-950">
                Also create{' '}
                <span className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[12px]">
                  __CONSOLIDATED_TRANSCRIPTIONS.txt
                </span>
              </span>
            </label>
          </div>

          <div className="my-0 h-px bg-[color:var(--border)]" />

          <div className="mt-3.5 flex items-center justify-between gap-3">
            <div className="text-[12px] leading-5 text-slate-500">
              Keep runs near <strong className="text-slate-950">20 videos</strong> to avoid YouTube blocks.
            </div>
            <button type="submit" disabled={isSubmitting} className="action-button action-button--primary">
              {isSubmitting ? 'Starting...' : 'Start processing'}
            </button>
          </div>
        </form>
      </section>

      {requestError ? (
        <p className="mt-3 rounded-[10px] border border-rose-300 bg-rose-50 px-4 py-3 text-sm text-rose-800">
          {requestError}
        </p>
      ) : null}

      <div className="mt-4 rounded-[10px] border border-[color:var(--border)] px-3.5 py-3">
        <div className="flex gap-5">
          {[
            ['1', 'Paste a channel URL'],
            ['2', 'Choose scan range'],
            ['3', 'Preview & export'],
          ].map(([n, txt]) => (
            <div key={n} className="flex items-center gap-1.5">
              <span className="flex h-[18px] w-[18px] items-center justify-center rounded-full bg-slate-950 text-[10px] font-bold text-white">
                {n}
              </span>
              <span className="text-[12px] text-slate-500">{txt}</span>
            </div>
          ))}
        </div>
      </div>
    </div>
  )
}
