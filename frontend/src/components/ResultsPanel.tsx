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
  onNewRun?: () => void
}

type StreamState = 'idle' | 'connecting' | 'live' | 'closed' | 'error'
type WorkspaceTab = 'files' | 'ai'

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
  'chunk_started',
  'chunk_processed',
  'video_merging',
  'video_summarized',
  'aggregation_started',
  'summarization_done',
  'summarization_error',
] as const
const providerDefaultModels: Record<AIProviderName, string> = {
  ollama: 'qwen2.5:14b',
  groq: 'llama-3.3-70b-versatile',
}

function pickAvailableModel(
  providerName: AIProviderName,
  currentModel: string,
  availableModels: string[] | undefined,
) {
  if (!availableModels?.length) {
    return currentModel
  }

  const normalizedCurrentModel = currentModel.trim()
  if (normalizedCurrentModel && availableModels.includes(normalizedCurrentModel)) {
    return normalizedCurrentModel
  }

  const providerDefault = providerDefaultModels[providerName]
  if (availableModels.includes(providerDefault)) {
    return providerDefault
  }

  return availableModels[0]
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

function formatRemainingCooldownLong(value: string | null | undefined, nowMs: number) {
  if (!value) {
    return null
  }

  const targetMs = new Date(value).getTime()
  if (Number.isNaN(targetMs)) {
    return null
  }

  const remainingSeconds = Math.ceil((targetMs - nowMs) / 1000)
  if (remainingSeconds <= 0) {
    return null
  }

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
  resumeAvailable: boolean,
) {
  if (!terminalStatuses.has(sessionStatus)) {
    return 'Summaries unlock after transcript processing finishes.'
  }
  if (resumeAvailable) {
    return 'Resume transcript collection before starting AI summaries.'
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

export default function ResultsPanel({ sessionId = '', snapshot, onNewRun }: ResultsPanelProps) {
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
  const [activeTab, setActiveTab] = useState<WorkspaceTab>('files')
  const [cooldownNow, setCooldownNow] = useState(() => Date.now())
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
  const effectiveResume = snapshotForSession?.resume ?? null
  const effectiveRunContext = snapshotForSession?.run_context ?? manifest?.runContext ?? null
  const hasResumeCheckpoint = Boolean(effectiveResume?.can_resume ?? manifest?.resume.can_resume)
  const resumeReasonCode = effectiveResume?.reason_code ?? manifest?.resume.reason_code ?? null
  const hasResumableBlock = hasResumeCheckpoint && resumeReasonCode === 'REQUEST_BLOCKED'
  const videoErrorCount =
    manifest?.summary.videoErrorCount ?? snapshotForSession?.video_errors.length ?? 0
  const resumeAfter = effectiveResume?.resume_after ?? manifest?.resume.resume_after ?? null
  const remainingCooldown = formatRemainingCooldownLong(resumeAfter, cooldownNow)
  const resumeMessage = effectiveResume?.message ?? manifest?.resume.message ?? null
  const resumeWarningMessage =
    effectiveResume?.warning_message ?? manifest?.resume.warning_message ?? null
  const resumeOriginalError =
    effectiveResume?.original_error_message ?? manifest?.resume.original_error_message ?? null
  const resumeRiskLevel = effectiveResume?.risk_level ?? manifest?.resume.risk_level ?? null
  const resumeSuggestedMaxVideos =
    effectiveResume?.suggested_max_videos ?? manifest?.resume.suggested_max_videos ?? null
  const resumeBlockCount = effectiveResume?.block_count ?? manifest?.resume.block_count ?? 0
  const resumeRemainingVideos =
    effectiveResume?.remaining_videos.length ?? manifest?.resume.remaining_videos ?? 0
  const resumeNextVideoTitle =
    effectiveResume?.remaining_videos[0]?.title ?? manifest?.resume.next_video_title ?? null
  const isTerminal = terminalStatuses.has(currentStatus as SessionStatus)
  const hasAllFailedState =
    isTerminal &&
    !hasResumeCheckpoint &&
    transcriptCount === 0 &&
    (videoErrorCount > 0 || Boolean(manifest?.error))
  const hasPartialFailureState = currentStatus === 'partial_failure' && !hasResumeCheckpoint
  const summarizationDisabledReason = getSummarizationDisabledReason(
    currentStatus as SessionStatus,
    effectiveSummarization.status,
    transcriptCount,
    transcriptSelectedFilenames.length,
    summaryMode,
    hasResumeCheckpoint,
  )
  const settingsLocked =
    isStartingSummary || activeSummarizationStatuses.has(effectiveSummarization.status)
  const previewForActiveTab =
    activeTab === 'ai'
      ? preview && summaryKinds.has(preview.kind)
        ? preview
        : null
      : preview && !summaryKinds.has(preview.kind)
        ? preview
        : null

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
      const nextProvider = normalizeProviderName(statusPayload.provider) ?? provider
      const nextModel = pickAvailableModel(nextProvider, model, statusPayload.availableModels)
      if (nextModel !== model) {
        setModel(nextModel)
      }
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
    setActiveTab('files')
    closeSummarizationStream()
  }, [sessionId])

  useEffect(() => {
    if (!hasResumableBlock || !resumeAfter) {
      return
    }

    const intervalId = window.setInterval(() => {
      setCooldownNow(Date.now())
    }, 1000)

    return () => {
      window.clearInterval(intervalId)
    }
  }, [hasResumableBlock, resumeAfter])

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
    if (activeSummarizationStatuses.has(effectiveSummarization.status)) {
      setActiveTab('ai')
    }
  }, [effectiveSummarization.status])

  useEffect(() => {
    if (!preview) {
      return
    }

    setActiveTab(summaryKinds.has(preview.kind) ? 'ai' : 'files')
  }, [preview])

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
    const isTranscript = transcriptKinds.has(output.kind)

    return (
      <article
        key={output.filename}
        className={`rounded-[8px] border px-3 py-2 transition ${
          isPreviewActive
            ? 'border-sky-300 bg-sky-50'
            : isSelected
              ? 'border-slate-300 bg-slate-50'
              : 'border-[color:var(--border)] bg-white'
        }`}
      >
        <div className="flex items-center gap-2.5">
          {isTranscript ? (
            <input
              type="checkbox"
              checked={isSelected}
              onChange={() => toggleSelection(output.filename)}
              className="h-4 w-4 rounded border-slate-300 text-slate-950 focus:ring-slate-950"
            />
          ) : null}
          <div className="min-w-0 flex-1">
            <p className="truncate text-[13px] font-medium text-slate-950">{output.title}</p>
            <p className="truncate font-mono text-[11px] text-slate-500">{output.filename}</p>
          </div>
          <span className={`pill-badge ${output.kind === 'summary_md' ? 'pill-badge--accent' : ''}`}>
            {output.kind === 'summary_md' ? 'summary' : getOutputSectionLabel(output.kind)}
          </span>
          <div className="flex gap-1.5">
            <button
              type="button"
              onClick={() => void handlePreview(output.filename)}
              className="action-button border-transparent bg-transparent !px-0 text-slate-500 hover:!bg-transparent"
            >
              {isPreviewActive ? 'Close' : 'Preview'}
            </button>
            <a
              href={buildDownloadUrl(sessionId, output.filename)}
              className="action-button border-transparent bg-transparent !px-0 text-slate-500 hover:!bg-transparent"
            >
              Download
            </a>
          </div>
        </div>
      </article>
    )
  }

  function renderPreviewSection(emptyMessage: string) {
    return (
      <div className="mt-3">
        <div className="my-0 h-px bg-[color:var(--border)]" />
        <div className="mt-3">
          <div className="mb-2 flex items-center justify-between">
            <div className="text-[13px] font-semibold text-slate-950">
              {previewForActiveTab?.title ?? 'Preview'}
            </div>
            {previewForActiveTab ? (
              <button
                type="button"
                onClick={() => setPreview(null)}
                className="action-button border-transparent bg-transparent !px-0 text-slate-500 hover:!bg-transparent"
              >
                Close
              </button>
            ) : null}
          </div>
          <SummaryViewer
            preview={previewForActiveTab}
            isLoading={isLoadingPreview}
            error={previewError}
            emptyMessage={emptyMessage}
          />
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
          <span className="text-[13px] font-semibold text-slate-500">Workspace</span>
          <span className="pill-badge pill-badge--emerald">{formatStatusLabel(currentStatus)}</span>
        </div>
        <button
          type="button"
          onClick={onNewRun}
          className="action-button border-transparent bg-transparent !px-0 text-slate-500 hover:!bg-transparent"
        >
          ← New scrape
        </button>
      </div>

      {!sessionId ? (
        <div className="mt-6 rounded-[12px] border border-dashed border-slate-300 bg-slate-50 px-5 py-5 text-sm leading-6 text-slate-600">
          Start a session above and this workspace will unlock automatically when transcripts become
          available.
        </div>
      ) : null}

      {sessionId ? (
        <div className="space-y-3">
          <dl className="metric-grid grid-cols-2 sm:grid-cols-4">
            <div className="metric-card">
              <dt className="metric-card__label">Transcript files</dt>
              <dd className="metric-card__value">{transcriptCount}</dd>
            </div>
            <div className="metric-card">
              <dt className="metric-card__label">Summary files</dt>
              <dd className="metric-card__value">{summaryCount}</dd>
            </div>
            <div className="metric-card">
              <dt className="metric-card__label">Skipped videos</dt>
              <dd className="metric-card__value">{videoErrorCount}</dd>
            </div>
            <div className="metric-card">
              <dt className="metric-card__label">Last sync</dt>
              <dd className="metric-card__meta">{formatUpdatedAt(snapshotForSession?.updated_at)}</dd>
            </div>
          </dl>

          <div className="text-[13px] text-slate-500">
            {isLoadingManifest
              ? 'Refreshing your files...'
              : outputCount
                ? 'Your output files are ready below. Preview or export them from the workspace card.'
                : isTerminal
                  ? 'This run finished without ready transcript files. Check the notes below.'
                  : 'Waiting for the first transcript file to appear.'}
          </div>

          {hasAllFailedState ? (
            <div className="rounded-[12px] border border-rose-300 bg-rose-50 px-4 py-4">
              <p className="editorial-label text-rose-800">No transcripts saved</p>
              <p className="mt-3 text-sm leading-6 text-rose-900">
                Review the skipped videos below and retry with a smaller range or a channel that has
                usable subtitles.
              </p>
            </div>
          ) : null}

          {hasPartialFailureState ? (
            <div className="rounded-[12px] border border-amber-300 bg-amber-50 px-4 py-4">
              <p className="editorial-label text-amber-800">Partial results</p>
              <p className="mt-3 text-sm leading-6 text-amber-900">
                Some transcript files are ready, but at least one video was skipped. You can still
                preview, summarize, and download the successful files.
              </p>
            </div>
          ) : null}

          {hasResumableBlock ? (
            <div className="rounded-[12px] border border-amber-300 bg-amber-50 px-4 py-4">
              {effectiveRunContext?.is_resume_run ? (
                <div className="mb-4 rounded-[8px] border border-orange-400 bg-orange-100 px-4 py-4 text-orange-950">
                  <p className="editorial-label text-orange-800">Blocked again after resume</p>
                  <p className="mt-2 text-sm leading-6">
                    The resumed run hit another YouTube block. Existing transcript files were kept,
                    and a fresh checkpoint was saved for the remaining queue.
                  </p>
                </div>
              ) : null}

              <div className="flex flex-col gap-4 lg:flex-row lg:items-start lg:justify-between">
                <div className="min-w-0">
                  <p className="editorial-label text-amber-800">Cooldown recommended</p>
                  <p className="mt-3 text-sm leading-6 text-amber-900">
                    {resumeMessage ??
                      'YouTube temporarily blocked transcript requests for this session.'}
                  </p>
                  <p className="mt-2 text-sm leading-6 text-amber-900">
                    {resumeAfter
                      ? `Resume becomes available from ${formatUpdatedAt(resumeAfter)}.`
                      : 'Resume is available from the saved checkpoint.'}
                    {resumeNextVideoTitle ? ` Next video: ${resumeNextVideoTitle}.` : ''}
                    {resumeRemainingVideos
                      ? ` Remaining videos in queue: ${resumeRemainingVideos.toString()}.`
                      : ''}
                  </p>
                  {resumeWarningMessage ? (
                    <p className="mt-2 text-sm leading-6 text-amber-900">{resumeWarningMessage}</p>
                  ) : null}
                  {resumeOriginalError ? (
                    <p className="mt-2 text-xs leading-6 text-amber-800">
                      Backend signal: {resumeOriginalError}
                    </p>
                  ) : null}
                </div>
                <div className="flex flex-col gap-2 lg:min-w-[16rem]">
                  <div className="rounded-[8px] border border-amber-400 bg-white px-4 py-3 text-sm font-semibold text-amber-950">
                    Resume from the last video
                    {resumeNextVideoTitle ? `: ${resumeNextVideoTitle}` : ''}
                  </div>
                  <div className="rounded-[8px] border border-amber-300 bg-white px-4 py-3 text-sm text-amber-950">
                    Risk: {formatStatusLabel(resumeRiskLevel ?? 'unknown')}
                    {resumeSuggestedMaxVideos
                      ? ` • Retry with about ${resumeSuggestedMaxVideos.toString()} video(s)`
                      : ''}
                    {resumeBlockCount ? ` • Block #${resumeBlockCount.toString()}` : ''}
                  </div>
                  <div className="rounded-[8px] border border-amber-300 bg-amber-100 px-4 py-3 text-sm font-semibold text-amber-950">
                    {remainingCooldown
                      ? `Cooldown countdown: ${remainingCooldown}`
                      : 'Cooldown finished. Resume is available now.'}
                  </div>
                </div>
              </div>
            </div>
          ) : null}

          {effectiveRunContext?.is_resume_run &&
          !hasResumeCheckpoint &&
          !terminalStatuses.has(currentStatus as SessionStatus) ? (
            <div className="rounded-[12px] border border-sky-300 bg-sky-50 px-4 py-4">
              <div className="flex flex-col gap-4 lg:flex-row lg:items-start lg:justify-between">
                <div className="min-w-0">
                  <p className="editorial-label text-sky-800">Resume in progress</p>
                  <p className="mt-3 text-sm leading-6 text-sky-900">
                    {effectiveRunContext.message ??
                      'The session resumed from the saved checkpoint and is keeping the already saved transcripts.'}
                  </p>
                  <p className="mt-2 text-sm leading-6 text-sky-900">
                    {effectiveRunContext.resumed_from_video
                      ? `Restart point: video ${effectiveRunContext.resumed_from_video.toString()} of ${effectiveRunContext.total_videos.toString()}. `
                      : ''}
                    {effectiveRunContext.completed_videos_before_resume
                      ? `Already saved transcripts kept: ${effectiveRunContext.completed_videos_before_resume.toString()}. `
                      : ''}
                    {effectiveRunContext.next_video_title
                      ? `Probe video: ${effectiveRunContext.next_video_title}.`
                      : ''}
                  </p>
                </div>
                <div className="rounded-[8px] border border-sky-300 bg-white px-4 py-3 text-sm text-sky-950">
                  Risk: {formatStatusLabel(effectiveRunContext.risk_level ?? 'unknown')}
                  {effectiveRunContext.suggested_max_videos
                    ? ` • Safer future range: ${effectiveRunContext.suggested_max_videos.toString()} video(s)`
                    : ''}
                </div>
              </div>
            </div>
          ) : null}

          {manifestError ? (
            <p className="rounded-[10px] border border-rose-300 bg-rose-50 px-4 py-4 text-sm text-rose-800">
              {manifestError}
            </p>
          ) : null}

          {downloadError ? (
            <p className="rounded-[10px] border border-rose-300 bg-rose-50 px-4 py-4 text-sm text-rose-800">
              {downloadError}
            </p>
          ) : null}

          <div className="paper-panel p-4">
            <div className="mb-3 flex items-center justify-between gap-3">
              <div className="section-tabs">
                <button
                  type="button"
                  onClick={() => setActiveTab('files')}
                  className="section-tab"
                  data-active={activeTab === 'files'}
                >
                  Transcripts
                </button>
                <button
                  type="button"
                  onClick={() => setActiveTab('ai')}
                  className="section-tab"
                  data-active={activeTab === 'ai'}
                >
                  AI summaries
                </button>
              </div>

              <div className="flex gap-1.5">
                <button
                  type="button"
                  onClick={() => setRefreshNonce((current) => current + 1)}
                  disabled={isLoadingManifest}
                  className="action-button action-button--secondary"
                >
                  {isLoadingManifest ? 'Refreshing...' : 'Refresh'}
                </button>
                {selectedFilenames.length > 0 ? (
                  <button
                    type="button"
                    onClick={clearSelection}
                    className="action-button action-button--secondary"
                  >
                    Clear ({selectedFilenames.length})
                  </button>
                ) : null}
                <button
                  type="button"
                  onClick={() => void handleArchiveDownload(selectedFilenames.length > 0 ? 'selected' : 'all')}
                  disabled={(!selectedFilenames.length && !manifest?.outputs.length) || isDownloadingArchive}
                  className="action-button action-button--secondary"
                >
                  ↓ ZIP {selectedFilenames.length > 0 ? `(${selectedFilenames.length})` : 'all'}
                </button>
              </div>
            </div>

            <div className="my-0 h-px bg-[color:var(--border)]" />

            {activeTab === 'files' ? (
              <div className="mt-2">
                {transcriptOutputs.length ? (
                  <>
                    <div className="mb-2 flex items-center gap-1.5">
                      <input
                        type="checkbox"
                        checked={transcriptSelectedFilenames.length === transcriptOutputs.length}
                        onChange={() =>
                          setSelectedFilenames(
                            transcriptSelectedFilenames.length === transcriptOutputs.length
                              ? []
                              : transcriptOutputs.map((output) => output.filename),
                          )
                        }
                      />
                      <span className="text-[12px] text-slate-500">Select all</span>
                    </div>
                    <div className="space-y-1">{transcriptOutputs.map((output) => renderOutputCard(output))}</div>
                  </>
                ) : (
                  <div className="mt-3 rounded-[8px] border border-dashed border-slate-300 bg-slate-50 px-4 py-5 text-sm leading-6 text-slate-600">
                    {isTerminal
                      ? 'No transcript outputs were produced for this session.'
                      : 'Transcript files will appear here as soon as the backend saves the first one.'}
                  </div>
                )}

                {previewForActiveTab ? (
                  <div className="mt-3">
                    <div className="my-0 h-px bg-[color:var(--border)]" />
                    <div className="mt-3">
                      <div className="mb-2 flex items-center justify-between">
                        <div className="text-[13px] font-semibold text-slate-950">
                          {previewForActiveTab.title}
                        </div>
                        <button
                          type="button"
                          onClick={() => setPreview(null)}
                          className="action-button border-transparent bg-transparent !px-0 text-slate-500 hover:!bg-transparent"
                        >
                          ✕
                        </button>
                      </div>
                      <SummaryViewer
                        preview={previewForActiveTab}
                        isLoading={isLoadingPreview}
                        error={previewError}
                        emptyMessage="Choose a transcript file and open a preview."
                      />
                    </div>
                  </div>
                ) : null}
              </div>
            ) : (
              <div className="mt-3 space-y-6">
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

                {startSummaryError ? (
                  <p className="rounded-[10px] border border-rose-300 bg-rose-50 px-4 py-3 text-sm text-rose-800">
                    {startSummaryError}
                  </p>
                ) : null}

                {summaryStreamError ? (
                  <p className="rounded-[10px] border border-amber-300 bg-amber-50 px-4 py-3 text-sm text-amber-900">
                    {summaryStreamError}
                  </p>
                ) : null}

                {summaryOutputs.length ? (
                  <div className="space-y-1">{summaryOutputs.map((output) => renderOutputCard(output))}</div>
                ) : (
                  <div className="rounded-[8px] border border-dashed border-slate-300 bg-slate-50 px-4 py-5 text-sm leading-6 text-slate-600">
                    {hasResumeCheckpoint
                      ? 'Resume transcript collection first. Summary files will appear here after the AI run.'
                      : 'Summary files will appear here after you run the summarizer.'}
                  </div>
                )}

                {previewForActiveTab
                  ? renderPreviewSection('Choose a summary file and open a preview.')
                  : null}
              </div>
            )}
          </div>
        </div>
      ) : null}
    </div>
  )
}
