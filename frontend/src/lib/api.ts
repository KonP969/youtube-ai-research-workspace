export type SessionStatus =
  | 'queued'
  | 'running'
  | 'done'
  | 'partial_failure'
  | 'failed'
  | 'cancelled'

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
}

export type SessionOutput = {
  filename: string
  path: string
  title: string
  kind: string
  status: string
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

export type ResultsManifest = {
  sessionId: string
  session_id: string
  status: SessionStatus
  outputDir: string | null
  outputs: SessionOutput[]
  videoErrors: SessionVideoError[]
  error: SessionError | null
  summary: {
    current: number
    total: number
    outputCount: number
    videoErrorCount: number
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

export function createProgressStream(sessionId: string) {
  return new EventSource(buildApiUrl(`/progress/${encodeURIComponent(sessionId)}`))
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

export async function getSessionStatus(sessionId: string) {
  return jsonRequest<SessionSnapshot>(`/status/${encodeURIComponent(sessionId)}`)
}

export async function getResults(sessionId: string) {
  return jsonRequest<ResultsManifest>(`/results/${encodeURIComponent(sessionId)}`)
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
