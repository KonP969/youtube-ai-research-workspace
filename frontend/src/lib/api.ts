export type SessionStatus =
  | 'queued'
  | 'running'
  | 'done'
  | 'partial_failure'
  | 'failed'
  | 'cancelled'

export type SummarizationStatus =
  | 'idle'
  | 'queued'
  | 'running'
  | 'done'
  | 'partial_failure'
  | 'failed'
  | 'cancelled'

export type SummarizationMode = 'single' | 'selection' | 'channel'

export type AIProviderName = 'ollama' | 'groq'

export type SessionPendingVideo = {
  id: string
  title: string
  url: string
}

export type SessionEvent = {
  status: string
  current: number
  total: number
  video_title: string | null
  message: string | null
  created_at: string
}

export type ProgressEventPayload = SessionEvent & {
  sessionId: string
  cancel_requested?: boolean
  error_info?: SessionError | null
  outputs?: SessionOutput[]
  video_errors?: SessionVideoError[]
  resume?: SessionResumeSnapshot
  run_context?: SessionRunContext
}

export type SummarizationEvent = {
  event: string
  status: SummarizationStatus
  stage: string
  mode: SummarizationMode | null
  provider: string | null
  model: string | null
  request_id: string | null
  current_video: number
  total_videos: number
  current_chunk: number
  total_chunks: number
  video_title: string | null
  message: string | null
  created_at: string
}

export type SummarizationProgressEventPayload = SummarizationEvent & {
  sessionId: string
}

export type SessionOutput = {
  filename: string
  path: string
  title: string
  kind: string
  status: string
  source_id?: string | null
}

export type SessionVideoError = {
  code: string
  title: string
  message: string
  retriable: boolean
  scope: string
  url?: string | null
  details?: Record<string, unknown> | null
}

export type SessionError = {
  code: string
  message: string
  retriable: boolean
  scope: string
  details?: Record<string, unknown> | null
}

export type SessionResumeSnapshot = {
  can_resume: boolean
  reason_code: string | null
  message: string | null
  cooldown_seconds: number | null
  resume_after: string | null
  blocked_at: string | null
  total_videos: number
  completed_videos: number
  remaining_videos: SessionPendingVideo[]
  block_count: number
  risk_level: string | null
  suggested_max_videos: number | null
  warning_message: string | null
  resume_strategy: string | null
  original_error_message: string | null
  updated_at: string
}

export type SessionBlockRecord = {
  reason_code: string
  blocked_at: string
  cooldown_seconds: number
  completed_videos: number
  total_videos: number
  remaining_videos: number
  risk_level: string | null
  suggested_max_videos: number | null
  resume_strategy: string | null
  message: string | null
  warning_message: string | null
  original_error_message: string | null
}

export type SessionRunContext = {
  is_resume_run: boolean
  resumed_from_video: number | null
  completed_videos_before_resume: number
  total_videos: number
  pending_videos: number
  next_video_title: string | null
  resume_strategy: string | null
  message: string | null
  started_at: string | null
  last_blocked_at: string | null
  risk_level: string | null
  suggested_max_videos: number | null
  updated_at: string
}

export type SessionSummarizationSnapshot = {
  status: SummarizationStatus
  mode: SummarizationMode | null
  provider: string | null
  model: string | null
  base_url: string | null
  chunk_size_tokens: number | null
  request_id: string | null
  stage: string
  current_video: number
  total_videos: number
  current_chunk: number
  total_chunks: number
  completed_outputs: number
  target_filenames: string[]
  outputs: SessionOutput[]
  errors: SessionVideoError[]
  error_info: SessionError | null
  events: SummarizationEvent[]
  started_at: string | null
  finished_at: string | null
  updated_at: string
}

export type SessionSnapshot = {
  session_id: string
  channel_url: string
  option: string
  value: number
  language: string
  consolidate: boolean
  status: SessionStatus
  cancel_requested: boolean
  current: number
  total: number
  output_dir: string | null
  error: string | null
  error_info: SessionError | null
  outputs: SessionOutput[]
  video_errors: SessionVideoError[]
  events: SessionEvent[]
  resume: SessionResumeSnapshot
  block_history: SessionBlockRecord[]
  run_context: SessionRunContext
  summarization: SessionSummarizationSnapshot
  created_at: string
  updated_at: string
}

export type ProcessSessionRequest = {
  channelUrl: string
  option?: 'videos' | 'months'
  value?: number
  language?: string
  consolidate?: boolean
}

export type ProcessSessionResponse = {
  status: 'accepted'
  message: string
  sessionId: string
  session_id: string
}

export type ResumeSessionResponse = ProcessSessionResponse

export type ResultsManifest = {
  sessionId: string
  session_id: string
  status: SessionStatus
  outputDir: string | null
  outputs: SessionOutput[]
  videoErrors: SessionVideoError[]
  error: SessionError | null
  resume: {
    can_resume: boolean
    reason_code: string | null
    message: string | null
    cooldown_seconds: number | null
    resume_after: string | null
    completed_videos: number
    total_videos: number
    remaining_videos: number
    next_video_title: string | null
    block_count: number
    risk_level: string | null
    suggested_max_videos: number | null
    warning_message: string | null
    resume_strategy: string | null
    original_error_message: string | null
  }
  runContext: SessionRunContext
  blockHistoryCount: number
  lastBlock: SessionBlockRecord | null
  summary: {
    current: number
    total: number
    outputCount: number
    videoErrorCount: number
    transcriptCount: number
    summaryCount: number
  }
  summarization: {
    status: SummarizationStatus
    mode: SummarizationMode | null
    completed_outputs: number
    current_video: number
    total_videos: number
    current_chunk: number
    total_chunks: number
    error: SessionError | null
  }
}

export type AIProviderCatalogEntry = {
  available: boolean
  requiresApiKey: boolean
  defaultModel: string
}

export type AIStatusResponse = {
  provider: string
  model: string
  status: 'connected' | 'degraded' | 'disconnected'
  details: string
  providers: Record<string, AIProviderCatalogEntry>
  availableModels?: string[]
}

export type SummarizationSettings = {
  provider?: string
  model?: string
  baseUrl?: string
  chunkSizeTokens?: number
}

export type StartSummarizationRequest = {
  mode: SummarizationMode
  filenames?: string[]
  settings?: SummarizationSettings
}

export type StartSummarizationResponse = {
  status: 'accepted'
  message: string
  sessionId: string
  session_id: string
  requestId: string
  summarization: {
    status: 'queued'
    mode: SummarizationMode
  }
}

export type PreviewResponse = {
  filename: string
  title: string
  kind: string
  content: string
}

export type ApiErrorPayload = {
  code: string
  message: string
  retriable: boolean
  scope: string
  details?: Record<string, unknown> | null
  title?: string | null
  url?: string | null
}

export class ApiError extends Error {
  status: number
  payload: ApiErrorPayload | null

  constructor(message: string, status: number, payload: ApiErrorPayload | null) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.payload = payload
  }
}

const apiRoot = (import.meta.env.VITE_API_BASE_URL ?? '').replace(/\/$/, '')

export function getApiBasePath() {
  return `${apiRoot}/api` || '/api'
}

function buildApiUrl(path: string) {
  const normalizedPath = path.startsWith('/') ? path : `/${path}`
  return `${getApiBasePath()}${normalizedPath}`
}

async function parseResponse<T>(response: Response): Promise<T> {
  const contentType = response.headers.get('content-type') ?? ''
  const isJson = contentType.includes('application/json')
  const payload = isJson ? await response.json() : await response.text()

  if (!response.ok) {
    const errorPayload =
      payload && typeof payload === 'object' && 'message' in payload
        ? (payload as ApiErrorPayload)
        : null
    const message =
      errorPayload?.message ?? `Request failed with status ${response.status.toString()}.`
    throw new ApiError(message, response.status, errorPayload)
  }

  return payload as T
}

async function jsonRequest<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(buildApiUrl(path), {
    ...init,
    headers: {
      Accept: 'application/json',
      'Content-Type': 'application/json',
      ...init?.headers,
    },
  })
  return parseResponse<T>(response)
}

function buildAiHeaders(apiKey?: string) {
  if (!apiKey?.trim()) {
    return undefined
  }

  return {
    'X-AI-API-Key': apiKey.trim(),
  }
}

export function createProgressStream(sessionId: string) {
  return new EventSource(buildApiUrl(`/progress/${encodeURIComponent(sessionId)}`))
}

export function createSummarizationProgressStream(sessionId: string) {
  return new EventSource(buildApiUrl(`/summarize/progress/${encodeURIComponent(sessionId)}`))
}

export function buildDownloadUrl(sessionId: string, filename: string) {
  return buildApiUrl(
    `/download/${encodeURIComponent(sessionId)}/${encodeURIComponent(filename)}`,
  )
}

export async function startProcessing(payload: ProcessSessionRequest) {
  return jsonRequest<ProcessSessionResponse>('/process', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export async function cancelProcessing(sessionId: string) {
  return jsonRequest<ProcessSessionResponse>(`/cancel/${encodeURIComponent(sessionId)}`, {
    method: 'POST',
  })
}

export async function resumeProcessing(sessionId: string) {
  return jsonRequest<ResumeSessionResponse>(`/resume/${encodeURIComponent(sessionId)}`, {
    method: 'POST',
  })
}

export async function getSessionStatus(sessionId: string) {
  return jsonRequest<SessionSnapshot>(`/status/${encodeURIComponent(sessionId)}`)
}

export async function getResults(sessionId: string) {
  return jsonRequest<ResultsManifest>(`/results/${encodeURIComponent(sessionId)}`)
}

export async function getAIStatus(settings?: SummarizationSettings, apiKey?: string) {
  const params = new URLSearchParams()
  if (settings?.provider?.trim()) {
    params.set('provider', settings.provider.trim())
  }
  if (settings?.model?.trim()) {
    params.set('model', settings.model.trim())
  }
  if (settings?.baseUrl?.trim()) {
    params.set('baseUrl', settings.baseUrl.trim())
  }

  const suffix = params.toString()
  return jsonRequest<AIStatusResponse>(`/ai/status${suffix ? `?${suffix}` : ''}`, {
    headers: buildAiHeaders(apiKey),
  })
}

export async function startSummarization(
  sessionId: string,
  payload: StartSummarizationRequest,
  apiKey?: string,
) {
  return jsonRequest<StartSummarizationResponse>(`/summarize/${encodeURIComponent(sessionId)}`, {
    method: 'POST',
    body: JSON.stringify(payload),
    headers: buildAiHeaders(apiKey),
  })
}

export async function getPreview(sessionId: string, filename: string) {
  return jsonRequest<PreviewResponse>(
    `/preview/${encodeURIComponent(sessionId)}/${encodeURIComponent(filename)}`,
  )
}

export async function downloadZip(sessionId: string, filenames?: string[]) {
  const response = await fetch(buildApiUrl(`/download-zip/${encodeURIComponent(sessionId)}`), {
    method: 'POST',
    headers: {
      Accept: 'application/zip, application/json',
      'Content-Type': 'application/json',
    },
    body: JSON.stringify({ filenames }),
  })

  if (!response.ok) {
    await parseResponse(response)
  }

  return response.blob()
}
