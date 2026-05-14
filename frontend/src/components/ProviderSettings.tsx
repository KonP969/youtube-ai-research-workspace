import type { AIProviderCatalogEntry, AIProviderName, AIStatusResponse } from '../lib/api'

type ProviderSettingsProps = {
  provider: AIProviderName
  model: string
  baseUrl: string
  apiKey: string
  chunkSizeTokens: string
  aiStatus: AIStatusResponse | null
  statusError: string | null
  isChecking: boolean
  disabled?: boolean
  onProviderChange: (provider: AIProviderName) => void
  onModelChange: (value: string) => void
  onBaseUrlChange: (value: string) => void
  onApiKeyChange: (value: string) => void
  onChunkSizeTokensChange: (value: string) => void
  onCheckStatus: () => void
}

const providerLabels: Record<AIProviderName, string> = {
  ollama: 'Ollama (local)',
  groq: 'Groq (cloud API)',
}

const providerDescriptions: Record<AIProviderName, string> = {
  ollama: 'Runs on this computer or another self-hosted OpenAI-compatible endpoint.',
  groq: 'Hosted Groq API. Sends transcript text to Groq and requires an API key.',
}

const baseUrlHelp: Record<AIProviderName, string> = {
  ollama: 'Advanced: leave blank to use local Ollama at http://localhost:11434/v1.',
  groq: 'Advanced: leave blank to use Groq cloud API.',
}

function getStatusTone(status: string | null | undefined) {
  if (status === 'connected') {
    return 'border-emerald-300 bg-emerald-100 text-emerald-900'
  }

  if (status === 'degraded') {
    return 'border-amber-300 bg-amber-100 text-amber-900'
  }

  if (status === 'disconnected') {
    return 'border-rose-300 bg-rose-100 text-rose-900'
  }

  return 'border-slate-300 bg-slate-100 text-slate-700'
}

function getProviderEntry(
  providers: Record<string, AIProviderCatalogEntry> | undefined,
  provider: AIProviderName,
) {
  return providers?.[provider]
}

export default function ProviderSettings({
  provider,
  model,
  baseUrl,
  apiKey,
  chunkSizeTokens,
  aiStatus,
  statusError,
  isChecking,
  disabled = false,
  onProviderChange,
  onModelChange,
  onBaseUrlChange,
  onApiKeyChange,
  onChunkSizeTokensChange,
  onCheckStatus,
}: ProviderSettingsProps) {
  const providers = aiStatus?.providers
  const providerEntry = getProviderEntry(providers, provider)
  const providerOptions = (Object.keys(providers ?? providerLabels) as AIProviderName[]).filter(
    (name): name is AIProviderName => name === 'ollama' || name === 'groq',
  )
  const availableModels = aiStatus?.availableModels ?? []
  const hasAvailableModels = availableModels.length > 0
  const selectedModelIsAvailable = availableModels.includes(model)
  const requiresApiKey = providerEntry?.requiresApiKey ?? provider === 'groq'
  const statusTone = getStatusTone(aiStatus?.status)
  const details = statusError ?? aiStatus?.details ?? 'Check the provider before starting a summary run.'

  return (
    <section className="paper-panel paper-panel--strong p-4">
      <div className="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
        <div className="min-w-0">
          <p className="editorial-label">AI provider</p>
          <h3 className="mt-2 text-[15px] font-semibold text-slate-950">Configure the model</h3>
          <p className="mt-3 text-sm leading-6 text-slate-600">
            Settings stay only in this browser session. API keys are never persisted in the app.
          </p>
        </div>

        <div
          className={`rounded-full border px-3 py-1 text-[11px] font-semibold uppercase tracking-[0.2em] ${statusTone}`}
        >
          {isChecking ? 'Checking' : aiStatus?.status ?? 'Not checked'}
        </div>
      </div>

      <div className="mt-5 grid gap-3 sm:grid-cols-2">
        {providerOptions.map((option) => {
          const isActive = option === provider
          return (
            <button
              key={option}
              type="button"
              disabled={disabled}
              onClick={() => onProviderChange(option)}
              className="option-card disabled:cursor-not-allowed disabled:opacity-60"
              data-active={isActive}
            >
              <p className="text-sm font-semibold">{providerLabels[option]}</p>
              <p className={`mt-2 text-xs leading-5 ${isActive ? 'text-slate-300' : 'text-slate-500'}`}>
                {providerDescriptions[option]}
              </p>
            </button>
          )
        })}
      </div>

      <div className="mt-4 grid gap-4 lg:grid-cols-2">
        <label className="block">
          <span className="editorial-label">Model</span>
          {hasAvailableModels ? (
            <select
              value={selectedModelIsAvailable ? model : ''}
              onChange={(event) => onModelChange(event.target.value)}
              disabled={disabled}
              className="form-input mt-2 disabled:cursor-not-allowed disabled:opacity-60"
            >
              {!selectedModelIsAvailable ? (
                <option value="" disabled>
                  Select an installed model
                </option>
              ) : null}
              {availableModels.map((option) => (
                <option key={option} value={option}>
                  {option}
                </option>
              ))}
            </select>
          ) : (
            <input
              value={model}
              onChange={(event) => onModelChange(event.target.value)}
              disabled={disabled}
              className="form-input mt-2 disabled:cursor-not-allowed disabled:opacity-60"
              placeholder={providerEntry?.defaultModel ?? 'Use provider default model'}
            />
          )}
          <p className="mt-2 text-xs leading-5 text-slate-500">
            {hasAvailableModels
              ? 'Choose from models reported by the current provider.'
              : 'Check the provider connection to load installed models.'}
          </p>
        </label>

        <label className="block">
          <span className="editorial-label">Chunk size</span>
          <input
            value={chunkSizeTokens}
            onChange={(event) => onChunkSizeTokensChange(event.target.value)}
            disabled={disabled}
            inputMode="numeric"
            className="form-input mt-2 disabled:cursor-not-allowed disabled:opacity-60"
            placeholder="Auto"
          />
          <p className="mt-2 text-xs leading-5 text-slate-500">
            Leave blank to let the backend choose the chunk size automatically.
          </p>
        </label>

        <label className="block lg:col-span-2">
          <span className="editorial-label">Provider base URL</span>
          <input
            value={baseUrl}
            onChange={(event) => onBaseUrlChange(event.target.value)}
            disabled={disabled}
            className="form-input mt-2 disabled:cursor-not-allowed disabled:opacity-60"
            placeholder="Leave blank to use the provider default"
          />
          <p className="mt-2 text-xs leading-5 text-slate-500">{baseUrlHelp[provider]}</p>
        </label>

        {requiresApiKey ? (
          <label className="block lg:col-span-2">
            <span className="editorial-label">API key</span>
            <input
              value={apiKey}
              type="password"
              onChange={(event) => onApiKeyChange(event.target.value)}
              disabled={disabled}
              className="form-input mt-2 disabled:cursor-not-allowed disabled:opacity-60"
              placeholder="Paste a Groq API key for this session"
            />
          </label>
        ) : null}
      </div>

      <div className="mt-4 flex flex-col gap-3 rounded-[8px] border border-[color:var(--border)] bg-slate-50/80 p-4 sm:flex-row sm:items-center sm:justify-between">
        <p className="text-sm leading-6 text-slate-600">{details}</p>
        <button
          type="button"
          onClick={onCheckStatus}
          disabled={disabled || isChecking}
          className="action-button action-button--secondary"
        >
          {isChecking ? 'Checking...' : 'Check connection'}
        </button>
      </div>
    </section>
  )
}
