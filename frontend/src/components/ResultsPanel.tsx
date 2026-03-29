import { useEffect, useState } from 'react'
import { ApiError, buildDownloadUrl, downloadZip, getPreview, getResults } from '../lib/api'
import type { PreviewResponse, ResultsManifest, SessionSnapshot, SessionStatus } from '../lib/api'

type ResultsPanelProps = {
  sessionId?: string
  snapshot: SessionSnapshot | null
}

const terminalStatuses = new Set<SessionStatus>(['done', 'partial_failure', 'failed', 'cancelled'])
const requestedPreviewFilename = new URLSearchParams(window.location.search).get('preview') ?? ''

function formatStatusLabel(value: string) {
  return value.replaceAll('_', ' ')
}

function formatUpdatedAt(value: string | null | undefined) {
  if (!value) {
    return 'Not available yet'
  }

  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString()
}

function getStatusTone(status: string) {
  if (status === 'done') {
    return 'border-emerald-300 bg-emerald-100 text-emerald-900'
  }

  if (status === 'partial_failure') {
    return 'border-amber-300 bg-amber-100 text-amber-900'
  }

  if (status === 'failed') {
    return 'border-rose-300 bg-rose-100 text-rose-900'
  }

  if (status === 'cancelled') {
    return 'border-slate-300 bg-slate-100 text-slate-700'
  }

  if (status === 'running' || status === 'processing' || status === 'downloading' || status === 'queued') {
    return 'border-sky-300 bg-sky-100 text-sky-900'
  }

  return 'border-slate-300 bg-slate-100 text-slate-700'
}

function triggerBlobDownload(blob: Blob, filename: string) {
  const downloadUrl = URL.createObjectURL(blob)
  const link = document.createElement('a')

  link.href = downloadUrl
  link.download = filename
  document.body.appendChild(link)
  link.click()
  link.remove()
  URL.revokeObjectURL(downloadUrl)
}

function inferZipFilename(sessionId: string, selectedCount: number, totalCount: number) {
  if (selectedCount > 0 && selectedCount < totalCount) {
    return `${sessionId}-selected-outputs.zip`
  }

  return `${sessionId}-outputs.zip`
}

export default function ResultsPanel({ sessionId = '', snapshot }: ResultsPanelProps) {
  const [manifest, setManifest] = useState<ResultsManifest | null>(null)
  const [isLoadingManifest, setIsLoadingManifest] = useState(false)
  const [manifestError, setManifestError] = useState<string | null>(null)
  const [selectedFilenames, setSelectedFilenames] = useState<string[]>([])
  const [preview, setPreview] = useState<PreviewResponse | null>(null)
  const [previewError, setPreviewError] = useState<string | null>(null)
  const [isLoadingPreview, setIsLoadingPreview] = useState(false)
  const [isDownloadingArchive, setIsDownloadingArchive] = useState(false)
  const [downloadError, setDownloadError] = useState<string | null>(null)
  const [refreshNonce, setRefreshNonce] = useState(0)

  const snapshotForSession = snapshot?.session_id === sessionId ? snapshot : null
  const refreshKey = snapshotForSession
    ? `${snapshotForSession.updated_at}-${snapshotForSession.outputs.length}-${snapshotForSession.video_errors.length}-${snapshotForSession.status}`
    : sessionId

  useEffect(() => {
    setManifest(null)
    setManifestError(null)
    setSelectedFilenames([])
    setPreview(null)
    setPreviewError(null)
    setDownloadError(null)
    setRefreshNonce(0)
  }, [sessionId])

  useEffect(() => {
    if (!sessionId || !snapshotForSession) {
      return
    }

    let cancelled = false

    async function loadResults() {
      setIsLoadingManifest(true)
      setManifestError(null)

      try {
        const nextManifest = await getResults(sessionId)
        if (cancelled) {
          return
        }

        setManifest(nextManifest)
      } catch (error) {
        if (cancelled) {
          return
        }

        if (error instanceof ApiError) {
          setManifestError(`${error.payload?.code ?? 'API_ERROR'}: ${error.message}`)
        } else if (error instanceof Error) {
          setManifestError(error.message)
        } else {
          setManifestError('Unknown error while loading the results manifest.')
        }
      } finally {
        if (!cancelled) {
          setIsLoadingManifest(false)
        }
      }
    }

    void loadResults()

    return () => {
      cancelled = true
    }
  }, [sessionId, refreshKey, refreshNonce, snapshotForSession])

  useEffect(() => {
    if (!manifest) {
      return
    }

    const availableFilenames = new Set(manifest.outputs.map((output) => output.filename))

    setSelectedFilenames((current) => current.filter((filename) => availableFilenames.has(filename)))

    if (preview && !availableFilenames.has(preview.filename)) {
      setPreview(null)
    }
  }, [manifest])

  useEffect(() => {
    if (!manifest || !requestedPreviewFilename || preview?.filename === requestedPreviewFilename) {
      return
    }

    const requestedOutput = manifest.outputs.find((output) => output.filename === requestedPreviewFilename)
    if (!requestedOutput) {
      return
    }

    void handlePreview(requestedOutput.filename)
  }, [manifest, preview?.filename, sessionId])

  async function handlePreview(filename: string) {
    if (!sessionId) {
      return
    }

    setIsLoadingPreview(true)
    setPreviewError(null)

    try {
      const nextPreview = await getPreview(sessionId, filename)
      setPreview(nextPreview)
    } catch (error) {
      setPreview(null)

      if (error instanceof ApiError) {
        setPreviewError(`${error.payload?.code ?? 'API_ERROR'}: ${error.message}`)
      } else if (error instanceof Error) {
        setPreviewError(error.message)
      } else {
        setPreviewError('Unknown error while loading the output preview.')
      }
    } finally {
      setIsLoadingPreview(false)
    }
  }

  async function handleArchiveDownload(mode: 'selected' | 'all') {
    if (!sessionId || !manifest) {
      return
    }

    setIsDownloadingArchive(true)
    setDownloadError(null)

    try {
      const filenames = mode === 'selected' ? selectedFilenames : undefined
      const blob = await downloadZip(sessionId, filenames)
      const zipName = inferZipFilename(
        sessionId,
        mode === 'selected' ? selectedFilenames.length : manifest.outputs.length,
        manifest.outputs.length,
      )
      triggerBlobDownload(blob, zipName)
    } catch (error) {
      if (error instanceof ApiError) {
        setDownloadError(`${error.payload?.code ?? 'API_ERROR'}: ${error.message}`)
      } else if (error instanceof Error) {
        setDownloadError(error.message)
      } else {
        setDownloadError('Unknown error while preparing the ZIP archive.')
      }
    } finally {
      setIsDownloadingArchive(false)
    }
  }

  function toggleSelection(filename: string) {
    setSelectedFilenames((current) =>
      current.includes(filename)
        ? current.filter((item) => item !== filename)
        : [...current, filename],
    )
  }

  function selectAllOutputs() {
    if (!manifest) {
      return
    }

    setSelectedFilenames(manifest.outputs.map((output) => output.filename))
  }

  function clearSelection() {
    setSelectedFilenames([])
  }

  const outputCount = manifest?.summary.outputCount ?? snapshotForSession?.outputs.length ?? 0
  const videoErrorCount =
    manifest?.summary.videoErrorCount ?? snapshotForSession?.video_errors.length ?? 0
  const currentStatus = manifest?.status ?? snapshotForSession?.status ?? 'queued'
  const isTerminal = terminalStatuses.has(currentStatus as SessionStatus)
  const hasAllFailedState =
    isTerminal && outputCount === 0 && (videoErrorCount > 0 || Boolean(manifest?.error))
  const hasPartialFailureState = currentStatus === 'partial_failure'

  return (
    <section className="rounded-[2rem] border border-slate-200 bg-white/90 p-5 shadow-[0_20px_70px_rgba(15,23,42,0.06)] sm:p-8">
      <div className="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
        <div className="min-w-0">
          <p className="text-sm font-medium uppercase tracking-[0.24em] text-slate-500">
            Results
          </p>
          <h2 className="mt-3 text-2xl font-semibold tracking-[-0.04em] text-slate-950">
            Read, select, and download your transcripts
          </h2>
          <p className="mt-3 max-w-2xl text-sm leading-6 text-slate-600">
            As soon as files are ready, you can preview them in the browser, download single
            transcripts, or export everything as a ZIP.
          </p>
        </div>

        <div
          className={`rounded-full border px-3 py-1 text-[11px] font-semibold uppercase tracking-[0.2em] ${getStatusTone(
            currentStatus,
          )}`}
        >
          {formatStatusLabel(currentStatus)}
        </div>
      </div>

      {!sessionId ? (
        <div className="mt-6 rounded-[1.75rem] border border-dashed border-slate-300 bg-slate-50 px-5 py-5 text-sm leading-6 text-slate-600">
          Start a session above and this workspace will unlock automatically when transcripts become
          available.
        </div>
      ) : null}

      {sessionId ? (
        <div className="mt-6 space-y-6">
          <dl className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
            <div className="rounded-3xl border border-slate-200 bg-slate-50/80 p-4">
              <dt className="text-xs font-semibold uppercase tracking-[0.22em] text-slate-500">
                Ready files
              </dt>
              <dd className="mt-3 text-2xl font-semibold text-slate-950">{outputCount}</dd>
            </div>
            <div className="rounded-3xl border border-slate-200 bg-slate-50/80 p-4">
              <dt className="text-xs font-semibold uppercase tracking-[0.22em] text-slate-500">
                Skipped videos
              </dt>
              <dd className="mt-3 text-2xl font-semibold text-slate-950">{videoErrorCount}</dd>
            </div>
            <div className="rounded-3xl border border-slate-200 bg-slate-50/80 p-4">
              <dt className="text-xs font-semibold uppercase tracking-[0.22em] text-slate-500">
                Last sync
              </dt>
              <dd className="mt-3 text-sm leading-6 text-slate-700">
                {formatUpdatedAt(snapshotForSession?.updated_at)}
              </dd>
            </div>
          </dl>

          <div className="flex flex-col gap-3 rounded-[1.75rem] border border-slate-200 bg-slate-50/80 p-5 lg:flex-row lg:items-center lg:justify-between">
            <div className="text-sm leading-6 text-slate-600">
              {isLoadingManifest
                ? 'Refreshing your transcript list...'
                : outputCount
                  ? 'Your transcript files are ready below. Preview them first or export everything in one go.'
                  : isTerminal
                    ? 'This run finished without ready transcript files. Check the skipped videos section below.'
                    : 'Waiting for the first transcript file to appear.'}
            </div>

            <div className="flex flex-wrap gap-3">
              <button
                type="button"
                onClick={() => setRefreshNonce((current) => current + 1)}
                disabled={!snapshotForSession || isLoadingManifest}
                className="w-full rounded-full border border-slate-300 px-4 py-2 text-sm font-semibold text-slate-700 transition hover:border-slate-400 hover:bg-white disabled:cursor-not-allowed disabled:opacity-50 sm:w-auto"
              >
                {isLoadingManifest ? 'Refreshing...' : 'Refresh files'}
              </button>
              <button
                type="button"
                onClick={selectAllOutputs}
                disabled={!manifest?.outputs.length}
                className="w-full rounded-full border border-slate-300 px-4 py-2 text-sm font-semibold text-slate-700 transition hover:border-slate-400 hover:bg-white disabled:cursor-not-allowed disabled:opacity-50 sm:w-auto"
              >
                Select all
              </button>
              <button
                type="button"
                onClick={clearSelection}
                disabled={!selectedFilenames.length}
                className="w-full rounded-full border border-slate-300 px-4 py-2 text-sm font-semibold text-slate-700 transition hover:border-slate-400 hover:bg-white disabled:cursor-not-allowed disabled:opacity-50 sm:w-auto"
              >
                Clear selection
              </button>
              <button
                type="button"
                onClick={() => void handleArchiveDownload('selected')}
                disabled={!selectedFilenames.length || isDownloadingArchive}
                className="w-full rounded-full border border-amber-300 bg-amber-100 px-4 py-2 text-sm font-semibold text-amber-900 transition hover:bg-amber-200 disabled:cursor-not-allowed disabled:opacity-50 sm:w-auto"
              >
                {isDownloadingArchive ? 'Preparing ZIP...' : `Download selected (${selectedFilenames.length})`}
              </button>
              <button
                type="button"
                onClick={() => void handleArchiveDownload('all')}
                disabled={!manifest?.outputs.length || isDownloadingArchive}
                className="w-full rounded-full bg-slate-950 px-4 py-2 text-sm font-semibold text-white transition hover:bg-slate-800 disabled:cursor-not-allowed disabled:opacity-50 sm:w-auto"
              >
                Download everything
              </button>
            </div>
          </div>

          {hasAllFailedState ? (
            <div className="rounded-[1.75rem] border border-rose-300 bg-rose-50 p-5">
              <p className="text-xs font-semibold uppercase tracking-[0.22em] text-rose-800">
                No transcripts saved
              </p>
              <h3 className="mt-2 text-lg font-semibold text-rose-950">
                This run finished without any downloadable transcript files.
              </h3>
              <p className="mt-3 text-sm leading-6 text-rose-900">
                Review the skipped videos below and retry with a smaller range or a channel that has
                usable subtitles.
              </p>
            </div>
          ) : null}

          {hasPartialFailureState ? (
            <div className="rounded-[1.75rem] border border-amber-300 bg-amber-50 p-5">
              <p className="text-xs font-semibold uppercase tracking-[0.22em] text-amber-800">
                Partial results
              </p>
              <p className="mt-3 text-sm leading-6 text-amber-900">
                Some transcript files are ready, but at least one video was skipped. You can still
                preview and download the successful files.
              </p>
            </div>
          ) : null}

          {manifestError ? (
            <p className="rounded-[1.5rem] border border-rose-300 bg-rose-50 px-4 py-4 text-sm text-rose-800">
              {manifestError}
            </p>
          ) : null}

          {downloadError ? (
            <p className="rounded-[1.5rem] border border-rose-300 bg-rose-50 px-4 py-4 text-sm text-rose-800">
              {downloadError}
            </p>
          ) : null}

          <div className="grid gap-6 xl:grid-cols-[1.05fr_0.95fr]">
            <section className="rounded-[1.75rem] border border-slate-200 bg-white p-5">
              <div className="flex items-center justify-between gap-4">
                <div className="min-w-0">
                  <p className="text-xs font-semibold uppercase tracking-[0.22em] text-slate-500">
                    Files
                  </p>
                  <h3 className="mt-2 text-lg font-semibold text-slate-950">
                    Transcript files from this run
                  </h3>
                </div>
                <p className="text-xs uppercase tracking-[0.22em] text-slate-500">
                  {selectedFilenames.length} selected
                </p>
              </div>

              <div className="mt-5 space-y-3">
                {manifest?.outputs.length ? (
                  manifest.outputs.map((output) => {
                    const isSelected = selectedFilenames.includes(output.filename)
                    const isPreviewActive = preview?.filename === output.filename

                    return (
                      <article
                        key={output.filename}
                        className={`rounded-[1.5rem] border p-4 transition ${
                          isPreviewActive
                            ? 'border-sky-300 bg-sky-50'
                            : 'border-slate-200 bg-slate-50/80'
                        }`}
                      >
                        <div className="flex gap-3">
                          <input
                            type="checkbox"
                            checked={isSelected}
                            onChange={() => toggleSelection(output.filename)}
                            className="mt-1 h-4 w-4 rounded border-slate-300 text-slate-950 focus:ring-slate-950"
                          />
                          <div className="min-w-0 flex-1">
                            <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
                              <div className="min-w-0">
                                <p className="break-words text-sm font-semibold leading-6 text-slate-950">
                                  {output.title}
                                </p>
                                <p className="mt-2 break-all font-mono text-xs text-slate-500">
                                  {output.filename}
                                </p>
                              </div>
                              <div className="flex flex-wrap gap-2">
                                <span className="rounded-full border border-slate-300 bg-white px-3 py-1 text-[11px] font-semibold uppercase tracking-[0.2em] text-slate-600">
                                  {output.kind}
                                </span>
                                <span className="rounded-full border border-emerald-300 bg-emerald-100 px-3 py-1 text-[11px] font-semibold uppercase tracking-[0.2em] text-emerald-900">
                                  {output.status}
                                </span>
                              </div>
                            </div>

                            <div className="mt-4 flex flex-wrap gap-3">
                              <button
                                type="button"
                                onClick={() => void handlePreview(output.filename)}
                                className="w-full rounded-full border border-sky-300 bg-sky-100 px-4 py-2 text-sm font-semibold text-sky-900 transition hover:bg-sky-200 sm:w-auto"
                              >
                                {isPreviewActive ? 'Refresh preview' : 'Read preview'}
                              </button>
                              <a
                                href={buildDownloadUrl(sessionId, output.filename)}
                                className="w-full rounded-full border border-slate-300 px-4 py-2 text-center text-sm font-semibold text-slate-700 transition hover:border-slate-400 hover:bg-white sm:w-auto"
                              >
                                Download file
                              </a>
                            </div>
                          </div>
                        </div>
                      </article>
                    )
                  })
                ) : (
                  <div className="rounded-[1.5rem] border border-dashed border-slate-300 bg-slate-50 px-4 py-5 text-sm leading-6 text-slate-600">
                    {isTerminal
                      ? 'No transcript outputs were produced for this session.'
                      : 'Outputs will appear here as soon as the backend saves the first transcript.'}
                  </div>
                )}
              </div>
            </section>

            <section className="space-y-6">
              <div className="rounded-[1.75rem] border border-slate-200 bg-white p-5">
                <div className="flex items-center justify-between gap-4">
                  <div className="min-w-0">
                    <p className="text-xs font-semibold uppercase tracking-[0.22em] text-slate-500">
                      Preview
                    </p>
                    <h3 className="mt-2 text-lg font-semibold text-slate-950">
                      Read before downloading
                    </h3>
                  </div>
                  {preview ? (
                    <span className="rounded-full border border-slate-300 bg-slate-100 px-3 py-1 text-[11px] font-semibold uppercase tracking-[0.2em] text-slate-700">
                      {preview.kind}
                    </span>
                  ) : null}
                </div>

                {previewError ? (
                  <p className="mt-5 rounded-[1.5rem] border border-rose-300 bg-rose-50 px-4 py-4 text-sm text-rose-800">
                    {previewError}
                  </p>
                ) : null}

                {isLoadingPreview ? (
                  <p className="mt-5 rounded-[1.5rem] border border-slate-200 bg-slate-50 px-4 py-4 text-sm text-slate-600">
                    Loading preview...
                  </p>
                ) : null}

                {preview ? (
                  <div className="mt-5 space-y-4">
                    <div className="rounded-[1.5rem] border border-slate-200 bg-slate-50/80 p-4">
                      <p className="break-words text-sm font-semibold leading-6 text-slate-950">
                        {preview.title}
                      </p>
                      <p className="mt-2 break-all font-mono text-xs text-slate-500">
                        {preview.filename}
                      </p>
                    </div>
                    <pre className="max-h-[30rem] overflow-auto rounded-[1.5rem] border border-slate-200 bg-slate-950 p-4 font-mono text-xs leading-6 text-slate-200 whitespace-pre-wrap">
                      {preview.content}
                    </pre>
                  </div>
                ) : !isLoadingPreview ? (
                  <div className="mt-5 rounded-[1.5rem] border border-dashed border-slate-300 bg-slate-50 px-4 py-5 text-sm leading-6 text-slate-600">
                    {hasAllFailedState
                      ? 'No preview is available because this run ended without any saved transcript files.'
                      : 'Choose any file on the left and open a preview before downloading it.'}
                  </div>
                ) : null}
              </div>

              <div className="rounded-[1.75rem] border border-slate-200 bg-white p-5">
                <p className="text-xs font-semibold uppercase tracking-[0.22em] text-slate-500">
                  Skipped videos
                </p>
                <h3 className="mt-2 text-lg font-semibold text-slate-950">
                  Videos that could not be turned into transcripts
                </h3>

                {manifest?.error ? (
                  <article className="mt-5 rounded-[1.5rem] border border-rose-300 bg-rose-50 p-4">
                    <p className="text-sm font-semibold text-rose-900">{manifest.error.code}</p>
                    <p className="mt-2 text-sm leading-6 text-rose-800">{manifest.error.message}</p>
                  </article>
                ) : null}

                <div className="mt-5 space-y-3">
                  {manifest?.videoErrors.length ? (
                    manifest.videoErrors.map((error, index) => (
                      <article
                        key={`${error.code}-${error.title}-${index.toString()}`}
                        className="rounded-[1.5rem] border border-amber-300 bg-amber-50 p-4"
                      >
                        <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
                          <div>
                            <p className="text-sm font-semibold text-amber-950">{error.title}</p>
                            <p className="mt-2 text-xs font-semibold uppercase tracking-[0.2em] text-amber-800">
                              {error.code}
                            </p>
                            <p className="mt-3 text-sm leading-6 text-amber-900">{error.message}</p>
                            {error.url ? (
                              <a
                                href={error.url}
                                target="_blank"
                                rel="noreferrer"
                                className="mt-3 inline-flex text-sm font-semibold text-amber-900 underline decoration-amber-400 underline-offset-4"
                              >
                                Open source video
                              </a>
                            ) : null}
                          </div>
                          <span className="rounded-full border border-amber-300 bg-white px-3 py-1 text-[11px] font-semibold uppercase tracking-[0.2em] text-amber-900">
                            {error.retriable ? 'Retriable' : 'Not retriable'}
                          </span>
                        </div>
                      </article>
                    ))
                  ) : (
                    <div className="rounded-[1.5rem] border border-dashed border-slate-300 bg-slate-50 px-4 py-5 text-sm leading-6 text-slate-600">
                      No skipped videos were reported for this run.
                    </div>
                  )}
                </div>
              </div>
            </section>
          </div>
        </div>
      ) : null}
    </section>
  )
}
