import { useEffect, useEffectEvent, useRef, useState } from 'react'
import ProviderSettings from './ProviderSettings'
import SummarizationProgress from './SummarizationProgress'
import SummarizeControls from './SummarizeControls'
import SummaryViewer from './SummaryViewer'
import {
  ApiError,
  buildDownloadUrl,
  createSummarizationProgressStream,
  downloadZip,
  getAIStatus,
  getPreview,
  getResults,
  startSummarization,
} from '../lib/api'
import type {
  AIProviderName,
  AIStatusResponse,
  PreviewResponse,
  ResultsManifest,
  SessionError,
  SessionOutput,
  SessionSnapshot,
  SessionStatus,
  SummarizationMode,
  SummarizationProgressEventPayload,
  SummarizationStatus,
} from '../lib/api'

type ResultsPanelProps = {
  sessionId?: string
  snapshot: SessionSnapshot | null
}

type StreamState = 'idle' | 'connecting' | 'live' | 'closed' | 'error'

type SummarizationViewState = {
  status: SummarizationStatus
  mode: SummarizationMode | null
  stage: string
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

const terminalStatuses = new Set<SessionStatus>(['done', 'partial_failure', 'failed', 'cancelled'])
const activeSummarizationStatuses = new Set<SummarizationStatus>(['queued', 'running'])
const terminalSummarizationStatuses = new Set<SummarizationStatus>([
  'done',
  'partial_failure',
  'failed',
  'cancelled',
])
const transcriptKinds = new Set(['transcript'])
const summaryKinds = new Set(['summary_md', 'summary_txt'])
const requestedPreviewFilename = new URLSearchParams(window.location.search).get('preview') ?? ''
const summarizationEventNames = [
  'summarization_started',
  'video_summarizing',
  'chunk_processed',
  'video_summarized',
  'aggregation_started',
  'summarization_done',
  'summarization_error',
] as const
const providerDefaultModels: Record<AIProviderName, string> = {
  ollama: 'qwen2.5:14b',
  groq: 'llama-3.3-70b-versatile',
}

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

function normalizeProviderName(provider: string | null | undefined): AIProviderName | null {
  if (provider === 'ollama' || provider === 'groq') {
    return provider
  }
  return null
}

function buildSummarizationViewFromSnapshot(snapshot: SessionSnapshot | null): SummarizationViewState | null {
  const summarization = snapshot?.summarization
  if (!summarization) {
    return null
  }
  return {
    status: summarization.status,
    mode: summarization.mode,
    stage: summarization.stage,
    provider: summarization.provider,
    model: summarization.model,
    currentVideo: summarization.current_video,
    totalVideos: summarization.total_videos,
    currentChunk: summarization.current_chunk,
    totalChunks: summarization.total_chunks,
    completedOutputs: summarization.completed_outputs,
    message: summarization.events.at(-1)?.message ?? null,
    error: summarization.error_info,
    updatedAt: summarization.updated_at,
  }
}

function buildSummarizationViewFromManifest(manifest: ResultsManifest | null): SummarizationViewState | null {
  if (!manifest) {
    return null
  }
  return {
    status: manifest.summarization.status,
    mode: manifest.summarization.mode,
    stage: manifest.summarization.status === 'idle' ? 'idle' : 'done',
    provider: null,
    model: null,
    currentVideo: manifest.summarization.current_video,
    totalVideos: manifest.summarization.total_videos,
    currentChunk: manifest.summarization.current_chunk,
    totalChunks: manifest.summarization.total_chunks,
    completedOutputs: manifest.summarization.completed_outputs,
    message: manifest.summarization.error?.message ?? null,
    error: manifest.summarization.error,
    updatedAt: null,
  }
}

function buildSummarizationViewFromEvent(
  payload: SummarizationProgressEventPayload,
  currentSummaryCount: number,
): SummarizationViewState {
  const completedOutputs =
    payload.status === 'done' || payload.status === 'partial_failure'
      ? Math.max(2, currentSummaryCount)
      : 0

  return {
    status: payload.status,
    mode: payload.mode,
    stage: payload.stage,
    provider: payload.provider,
    model: payload.model,
    currentVideo: payload.current_video,
    totalVideos: payload.total_videos,
    currentChunk: payload.current_chunk,
    totalChunks: payload.total_chunks,
    completedOutputs: terminalSummarizationStatuses.has(payload.status)
      ? completedOutputs
      : currentSummaryCount,
    message: payload.message,
    error:
      payload.status === 'failed'
        ? {
            code: 'SUMMARIZATION_ERROR',
            message: payload.message ?? 'Summarization failed.',
            retriable: false,
            scope: 'summarization',
          }
        : null,
    updatedAt: payload.created_at,
  }
}

function getSummarizationDisabledReason(
  sessionStatus: SessionStatus,
  summarizationStatus: SummarizationStatus,
  transcriptCount: number,
  selectedTranscriptCount: number,
  mode: SummarizationMode,
) {
  if (!terminalStatuses.has(sessionStatus)) {
    return 'Summaries unlock after transcript processing finishes.'
  }
  if (activeSummarizationStatuses.has(summarizationStatus)) {
    return 'A summary run is already in progress for this session.'
  }
  if (transcriptCount === 0) {
    return 'No transcript files are available for summarization.'
  }
  if (mode === 'single' && selectedTranscriptCount !== 1) {
    return 'Select exactly one transcript file to use single mode.'
  }
  if (mode === 'selection' && selectedTranscriptCount < 2) {
    return 'Select at least two transcript files to build a selection summary.'
  }
  return null
}

function getOutputSectionLabel(kind: string) {
  if (kind === 'summary_md') {
    return 'Markdown summary'
  }
  if (kind === 'summary_txt') {
    return 'Plain-text summary'
  }
  return 'Transcript'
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
  const [provider, setProvider] = useState<AIProviderName>('ollama')
  const [model, setModel] = useState(providerDefaultModels.ollama)
  const [baseUrl, setBaseUrl] = useState('')
  const [apiKey, setApiKey] = useState('')
  const [chunkSizeTokens, setChunkSizeTokens] = useState('')
  const [summaryMode, setSummaryMode] = useState<SummarizationMode>('selection')
  const [aiStatus, setAiStatus] = useState<AIStatusResponse | null>(null)
  const [aiStatusError, setAiStatusError] = useState<string | null>(null)
  const [isCheckingAiStatus, setIsCheckingAiStatus] = useState(false)
  const [isStartingSummary, setIsStartingSummary] = useState(false)
  const [startSummaryError, setStartSummaryError] = useState<string | null>(null)
  const [summaryStreamState, setSummaryStreamState] = useState<StreamState>('idle')
  const [summaryStreamError, setSummaryStreamError] = useState<string | null>(null)
  const [liveSummarization, setLiveSummarization] = useState<SummarizationViewState | null>(null)
  const summarySourceRef = useRef<EventSource | null>(null)
  const isSummaryManualCloseRef = useRef(false)
  const hydratedSettingsRef = useRef(false)

  const snapshotForSession = snapshot?.session_id === sessionId ? snapshot : null
  const refreshKey = snapshotForSession
    ? `${snapshotForSession.updated_at}-${snapshotForSession.outputs.length}-${snapshotForSession.video_errors.length}-${snapshotForSession.status}-${snapshotForSession.summarization.updated_at}-${snapshotForSession.summarization.status}`
    : sessionId

  const transcriptOutputs = manifest?.outputs.filter((output) => transcriptKinds.has(output.kind)) ?? []
  const summaryOutputs = manifest?.outputs.filter((output) => summaryKinds.has(output.kind)) ?? []
  const transcriptOutputNames = new Set(transcriptOutputs.map((output) => output.filename))
  const transcriptSelectedFilenames = selectedFilenames.filter((filename) =>
    transcriptOutputNames.has(filename),
  )

  const snapshotSummarization = buildSummarizationViewFromSnapshot(snapshotForSession)
  const manifestSummarization = buildSummarizationViewFromManifest(manifest)
  const effectiveSummarization =
    liveSummarization ?? snapshotSummarization ?? manifestSummarization ?? {
      status: 'idle' as SummarizationStatus,
      mode: null,
      stage: 'idle',
      provider: null,
      model: null,
      currentVideo: 0,
      totalVideos: 0,
      currentChunk: 0,
      totalChunks: 0,
      completedOutputs: 0,
      message: null,
      error: null,
      updatedAt: null,
    }

  const currentStatus = manifest?.status ?? snapshotForSession?.status ?? 'queued'
  const outputCount = manifest?.summary.outputCount ?? snapshotForSession?.outputs.length ?? 0
  const transcriptCount =
    manifest?.summary.transcriptCount ??
    snapshotForSession?.outputs.filter((output) => output.kind === 'transcript').length ??
    0
  const summaryCount =
    manifest?.summary.summaryCount ??
    snapshotForSession?.outputs.filter((output) => summaryKinds.has(output.kind)).length ??
    0
  const videoErrorCount =
    manifest?.summary.videoErrorCount ?? snapshotForSession?.video_errors.length ?? 0
  const isTerminal = terminalStatuses.has(currentStatus as SessionStatus)
  const hasAllFailedState =
    isTerminal && transcriptCount === 0 && (videoErrorCount > 0 || Boolean(manifest?.error))
  const hasPartialFailureState = currentStatus === 'partial_failure'
  const summarizationDisabledReason = getSummarizationDisabledReason(
    currentStatus as SessionStatus,
    effectiveSummarization.status,
    transcriptCount,
    transcriptSelectedFilenames.length,
    summaryMode,
  )
  const settingsLocked =
    isStartingSummary || activeSummarizationStatuses.has(effectiveSummarization.status)

  function closeSummarizationStream() {
    isSummaryManualCloseRef.current = true
    summarySourceRef.current?.close()
    summarySourceRef.current = null
  }

  const loadResults = useEffectEvent(async (targetSessionId: string) => {
    if (!targetSessionId) {
      return
    }

    setIsLoadingManifest(true)
    setManifestError(null)

    try {
      const nextManifest = await getResults(targetSessionId)
      setManifest(nextManifest)
    } catch (error) {
      if (error instanceof ApiError) {
        setManifestError(`${error.payload?.code ?? 'API_ERROR'}: ${error.message}`)
      } else if (error instanceof Error) {
        setManifestError(error.message)
      } else {
        setManifestError('Unknown error while loading the results manifest.')
      }
    } finally {
      setIsLoadingManifest(false)
    }
  })

  const checkAiStatus = useEffectEvent(async () => {
    setIsCheckingAiStatus(true)
    setAiStatusError(null)

    try {
      const statusPayload = await getAIStatus(
        {
          provider,
          model: model.trim() || undefined,
          baseUrl: baseUrl.trim() || undefined,
        },
        apiKey.trim() || undefined,
      )
      setAiStatus(statusPayload)
    } catch (error) {
      setAiStatus(null)

      if (error instanceof ApiError) {
        setAiStatusError(`${error.payload?.code ?? 'API_ERROR'}: ${error.message}`)
      } else if (error instanceof Error) {
        setAiStatusError(error.message)
      } else {
        setAiStatusError('Unknown error while checking the AI provider.')
      }
    } finally {
      setIsCheckingAiStatus(false)
    }
  })

  const handleSummarizationEvent = useEffectEvent(
    (payload: SummarizationProgressEventPayload, currentSummaryCount: number) => {
      setSummaryStreamState('live')
      setSummaryStreamError(null)
      setStartSummaryError(null)
      setLiveSummarization(buildSummarizationViewFromEvent(payload, currentSummaryCount))

      if (terminalSummarizationStatuses.has(payload.status)) {
        closeSummarizationStream()
        setSummaryStreamState('closed')
        void loadResults(payload.sessionId)
      }
    },
  )

  const connectSummarizationStream = useEffectEvent((targetSessionId: string) => {
    if (!targetSessionId || summarySourceRef.current) {
      return
    }

    closeSummarizationStream()
    isSummaryManualCloseRef.current = false

    const source = createSummarizationProgressStream(targetSessionId)
    summarySourceRef.current = source
    setSummaryStreamState('connecting')

    source.onopen = () => {
      setSummaryStreamState('live')
      setSummaryStreamError(null)
    }

    for (const eventName of summarizationEventNames) {
      source.addEventListener(eventName, (event) => {
        if (!(event instanceof MessageEvent) || typeof event.data !== 'string') {
          return
        }

        try {
          const payload = JSON.parse(event.data) as SummarizationProgressEventPayload
          handleSummarizationEvent(payload, manifest?.summary.summaryCount ?? summaryCount)
        } catch {
          // Ignore malformed events and keep the stream open.
        }
      })
    }

    source.onerror = () => {
      if (isSummaryManualCloseRef.current) {
        return
      }

      setSummaryStreamState('error')
      setSummaryStreamError(
        (current) =>
          current ??
          'Summary live updates were interrupted. The backend may still be working, so refresh the files if needed.',
      )
    }
  })

  useEffect(() => {
    hydratedSettingsRef.current = false
    setManifest(null)
    setManifestError(null)
    setSelectedFilenames([])
    setPreview(null)
    setPreviewError(null)
    setDownloadError(null)
    setRefreshNonce(0)
    setProvider('ollama')
    setModel(providerDefaultModels.ollama)
    setBaseUrl('')
    setApiKey('')
    setChunkSizeTokens('')
    setSummaryMode('selection')
    setAiStatus(null)
    setAiStatusError(null)
    setIsStartingSummary(false)
    setStartSummaryError(null)
    setSummaryStreamState('idle')
    setSummaryStreamError(null)
    setLiveSummarization(null)
    closeSummarizationStream()
  }, [sessionId])

  useEffect(() => {
    if (!sessionId) {
      return
    }

    void loadResults(sessionId)
  }, [sessionId, refreshKey, refreshNonce])

  useEffect(() => {
    if (!sessionId) {
      return
    }

    void checkAiStatus()
  }, [sessionId])

  useEffect(() => {
    if (!sessionId || hydratedSettingsRef.current || !snapshotForSession) {
      return
    }

    const summarySnapshot = snapshotForSession.summarization
    const nextProvider = normalizeProviderName(summarySnapshot.provider) ?? 'ollama'

    if (
      summarySnapshot.provider ||
      summarySnapshot.model ||
      summarySnapshot.base_url ||
      summarySnapshot.chunk_size_tokens ||
      summarySnapshot.mode
    ) {
      setProvider(nextProvider)
      setModel(summarySnapshot.model ?? providerDefaultModels[nextProvider])
      setBaseUrl(summarySnapshot.base_url ?? '')
      setChunkSizeTokens(
        summarySnapshot.chunk_size_tokens ? summarySnapshot.chunk_size_tokens.toString() : '',
      )
      if (summarySnapshot.mode) {
        setSummaryMode(summarySnapshot.mode)
      }
      hydratedSettingsRef.current = true
    }
  }, [sessionId, snapshotForSession])

  useEffect(() => {
    if (!manifest) {
      return
    }

    const availableFilenames = new Set(manifest.outputs.map((output) => output.filename))
    setSelectedFilenames((current) => current.filter((filename) => availableFilenames.has(filename)))

    if (preview && !availableFilenames.has(preview.filename)) {
      setPreview(null)
    }
  }, [manifest, preview])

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

  useEffect(() => {
    if (!sessionId) {
      setSummaryStreamState('idle')
      setSummaryStreamError(null)
      closeSummarizationStream()
      return
    }

    if (activeSummarizationStatuses.has(effectiveSummarization.status)) {
      connectSummarizationStream(sessionId)
      return
    }

    closeSummarizationStream()

    if (terminalSummarizationStatuses.has(effectiveSummarization.status)) {
      setSummaryStreamState('closed')
    } else {
      setSummaryStreamState('idle')
    }
  }, [sessionId, effectiveSummarization.status])

  useEffect(() => {
    return () => {
      closeSummarizationStream()
    }
  }, [])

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

  async function handleStartSummarization() {
    if (!sessionId || summarizationDisabledReason) {
      return
    }

    const normalizedChunkSize = chunkSizeTokens.trim()
    if (normalizedChunkSize && (!Number.isFinite(Number(normalizedChunkSize)) || Number(normalizedChunkSize) <= 0)) {
      setStartSummaryError('Chunk size must be a positive number.')
      return
    }

    setIsStartingSummary(true)
    setStartSummaryError(null)
    setSummaryStreamError(null)

    try {
      const response = await startSummarization(
        sessionId,
        {
          mode: summaryMode,
          filenames: summaryMode === 'channel' ? undefined : transcriptSelectedFilenames,
          settings: {
            provider,
            model: model.trim() || undefined,
            baseUrl: baseUrl.trim() || undefined,
            chunkSizeTokens: normalizedChunkSize ? Number(normalizedChunkSize) : undefined,
          },
        },
        apiKey.trim() || undefined,
      )

      setLiveSummarization({
        status: response.summarization.status,
        mode: response.summarization.mode,
        stage: 'preparing',
        provider,
        model: model.trim() || null,
        currentVideo: 0,
        totalVideos:
          summaryMode === 'channel' ? transcriptCount : transcriptSelectedFilenames.length,
        currentChunk: 0,
        totalChunks: 0,
        completedOutputs: 0,
        message: response.message,
        error: null,
        updatedAt: new Date().toISOString(),
      })
      void loadResults(sessionId)
      connectSummarizationStream(sessionId)
    } catch (error) {
      if (error instanceof ApiError) {
        setStartSummaryError(`${error.payload?.code ?? 'API_ERROR'}: ${error.message}`)
      } else if (error instanceof Error) {
        setStartSummaryError(error.message)
      } else {
        setStartSummaryError('Unknown error while starting summarization.')
      }
    } finally {
      setIsStartingSummary(false)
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

  function handleProviderChange(nextProvider: AIProviderName) {
    setProvider(nextProvider)
    setModel(providerDefaultModels[nextProvider])
    setAiStatus(null)
    setAiStatusError(null)
  }

  function renderOutputCard(output: SessionOutput) {
    const isSelected = selectedFilenames.includes(output.filename)
    const isPreviewActive = preview?.filename === output.filename

    return (
      <article
        key={output.filename}
        className={`rounded-[1.5rem] border p-4 transition ${
          isPreviewActive ? 'border-sky-300 bg-sky-50' : 'border-slate-200 bg-slate-50/80'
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
                <p className="mt-2 break-all font-mono text-xs text-slate-500">{output.filename}</p>
              </div>
              <div className="flex flex-wrap gap-2">
                <span className="rounded-full border border-slate-300 bg-white px-3 py-1 text-[11px] font-semibold uppercase tracking-[0.2em] text-slate-600">
                  {getOutputSectionLabel(output.kind)}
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
  }

  function renderOutputGroup(
    title: string,
    description: string,
    outputs: SessionOutput[],
    emptyMessage: string,
  ) {
    return (
      <div>
        <div className="flex items-center justify-between gap-4">
          <div className="min-w-0">
            <p className="text-xs font-semibold uppercase tracking-[0.22em] text-slate-500">
              {title}
            </p>
            <p className="mt-2 text-sm leading-6 text-slate-600">{description}</p>
          </div>
          <p className="text-xs uppercase tracking-[0.22em] text-slate-500">{outputs.length} files</p>
        </div>

        <div className="mt-4 space-y-3">
          {outputs.length ? (
            outputs.map((output) => renderOutputCard(output))
          ) : (
            <div className="rounded-[1.5rem] border border-dashed border-slate-300 bg-slate-50 px-4 py-5 text-sm leading-6 text-slate-600">
              {emptyMessage}
            </div>
          )}
        </div>
      </div>
    )
  }

  return (
    <section className="rounded-[2rem] border border-slate-200 bg-white/90 p-5 shadow-[0_20px_70px_rgba(15,23,42,0.06)] sm:p-8">
      <div className="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
        <div className="min-w-0">
          <p className="text-sm font-medium uppercase tracking-[0.24em] text-slate-500">
            Results
          </p>
          <h2 className="mt-3 text-2xl font-semibold tracking-[-0.04em] text-slate-950">
            Read, summarize, and download your outputs
          </h2>
          <p className="mt-3 max-w-2xl text-sm leading-6 text-slate-600">
            Transcript files appear first. Once they are ready, you can generate AI summaries,
            preview everything in the browser, and export the exact files you want.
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
          <dl className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
            <div className="rounded-3xl border border-slate-200 bg-slate-50/80 p-4">
              <dt className="text-xs font-semibold uppercase tracking-[0.22em] text-slate-500">
                Transcript files
              </dt>
              <dd className="mt-3 text-2xl font-semibold text-slate-950">{transcriptCount}</dd>
            </div>
            <div className="rounded-3xl border border-slate-200 bg-slate-50/80 p-4">
              <dt className="text-xs font-semibold uppercase tracking-[0.22em] text-slate-500">
                Summary files
              </dt>
              <dd className="mt-3 text-2xl font-semibold text-slate-950">{summaryCount}</dd>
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
                ? 'Refreshing your files...'
                : outputCount
                  ? 'Your output files are ready below. Preview them first or export everything in one go.'
                  : isTerminal
                    ? 'This run finished without ready transcript files. Check the skipped videos section below.'
                    : 'Waiting for the first transcript file to appear.'}
            </div>

            <div className="flex flex-wrap gap-3">
              <button
                type="button"
                onClick={() => setRefreshNonce((current) => current + 1)}
                disabled={isLoadingManifest}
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
                {isDownloadingArchive
                  ? 'Preparing ZIP...'
                  : `Download selected (${selectedFilenames.length})`}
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
                preview, summarize, and download the successful files.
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

          <div className="grid gap-6 xl:grid-cols-[1.02fr_0.98fr]">
            <ProviderSettings
              provider={provider}
              model={model}
              baseUrl={baseUrl}
              apiKey={apiKey}
              chunkSizeTokens={chunkSizeTokens}
              aiStatus={aiStatus}
              statusError={aiStatusError}
              isChecking={isCheckingAiStatus}
              disabled={settingsLocked}
              onProviderChange={handleProviderChange}
              onModelChange={setModel}
              onBaseUrlChange={setBaseUrl}
              onApiKeyChange={setApiKey}
              onChunkSizeTokensChange={setChunkSizeTokens}
              onCheckStatus={() => void checkAiStatus()}
            />

            <div className="space-y-6">
              <SummarizeControls
                mode={summaryMode}
                transcriptCount={transcriptCount}
                selectedTranscriptCount={transcriptSelectedFilenames.length}
                summaryCount={summaryCount}
                summarizationStatus={effectiveSummarization.status}
                isStarting={isStartingSummary}
                disabledReason={summarizationDisabledReason}
                onModeChange={setSummaryMode}
                onStart={() => void handleStartSummarization()}
              />

              <SummarizationProgress
                status={effectiveSummarization.status}
                stage={effectiveSummarization.stage}
                mode={effectiveSummarization.mode}
                provider={effectiveSummarization.provider}
                model={effectiveSummarization.model}
                currentVideo={effectiveSummarization.currentVideo}
                totalVideos={effectiveSummarization.totalVideos}
                currentChunk={effectiveSummarization.currentChunk}
                totalChunks={effectiveSummarization.totalChunks}
                completedOutputs={effectiveSummarization.completedOutputs}
                message={
                  summaryStreamState === 'error'
                    ? summaryStreamError
                    : effectiveSummarization.message
                }
                error={effectiveSummarization.error}
                updatedAt={effectiveSummarization.updatedAt}
              />
            </div>
          </div>

          {startSummaryError ? (
            <p className="rounded-[1.5rem] border border-rose-300 bg-rose-50 px-4 py-4 text-sm text-rose-800">
              {startSummaryError}
            </p>
          ) : null}

          {summaryStreamError ? (
            <p className="rounded-[1.5rem] border border-amber-300 bg-amber-50 px-4 py-4 text-sm text-amber-900">
              {summaryStreamError}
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
                    Outputs saved for this run
                  </h3>
                </div>
                <p className="text-xs uppercase tracking-[0.22em] text-slate-500">
                  {selectedFilenames.length} selected
                </p>
              </div>

              <div className="mt-5 space-y-6">
                {renderOutputGroup(
                  'Transcripts',
                  'Use these transcript files as the source material for AI summaries.',
                  transcriptOutputs,
                  isTerminal
                    ? 'No transcript outputs were produced for this session.'
                    : 'Transcript files will appear here as soon as the backend saves the first one.',
                )}

                {renderOutputGroup(
                  'Summary reports',
                  'Markdown and plain-text summary files appear here after each AI summary run.',
                  summaryOutputs,
                  'Summary files will appear here after you run the summarizer.',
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
                      {getOutputSectionLabel(preview.kind)}
                    </span>
                  ) : null}
                </div>

                <SummaryViewer
                  preview={preview}
                  isLoading={isLoadingPreview}
                  error={previewError}
                  emptyMessage={
                    hasAllFailedState
                      ? 'No preview is available because this run ended without any saved transcript files.'
                      : 'Choose any transcript or summary file on the left and open a preview before downloading it.'
                  }
                />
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
