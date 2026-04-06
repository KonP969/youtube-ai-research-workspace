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
  ollama: 'Ollama',
  groq: 'Groq',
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
  const requiresApiKey = providerEntry?.requiresApiKey ?? provider === 'groq'
  const statusTone = getStatusTone(aiStatus?.status)
  const details = statusError ?? aiStatus?.details ?? 'Check the provider before starting a summary run.'

  return (
    <section className="rounded-[1.75rem] border border-slate-200 bg-white p-5">
      <div className="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
        <div className="min-w-0">
          <p className="text-xs font-semibold uppercase tracking-[0.22em] text-slate-500">
            AI provider
          </p>
          <h3 className="mt-2 text-lg font-semibold text-slate-950">
            Configure the model before summarizing
          </h3>
          <p className="mt-3 text-sm leading-6 text-slate-600">
            Settings stay only in this browser session. API keys are never persisted in the app.
          </p>
        </div>

        <div className={`rounded-full border px-3 py-1 text-[11px] font-semibold uppercase tracking-[0.2em] ${statusTone}`}>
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
              className={`rounded-[1.35rem] border px-4 py-4 text-left transition ${
                isActive
                  ? 'border-slate-950 bg-slate-950 text-white'
                  : 'border-slate-200 bg-slate-50 text-slate-800 hover:border-slate-300 hover:bg-white'
              } disabled:cursor-not-allowed disabled:opacity-60`}
            >
              <p className="text-sm font-semibold">{providerLabels[option]}</p>
              <p className={`mt-2 text-xs leading-5 ${isActive ? 'text-slate-300' : 'text-slate-500'}`}>
                {getProviderEntry(providers, option)?.requiresApiKey
                  ? 'Requires an API key.'
                  : 'Local or self-hosted compatible endpoint.'}
              </p>
            </button>
          )
        })}
      </div>

      <div className="mt-5 grid gap-4 lg:grid-cols-2">
        <label className="block">
          <span className="text-xs font-semibold uppercase tracking-[0.22em] text-slate-500">
            Model
          </span>
          <input
            value={model}
            list="summary-model-options"
            onChange={(event) => onModelChange(event.target.value)}
            disabled={disabled}
            className="mt-2 w-full rounded-[1.1rem] border border-slate-300 bg-white px-4 py-3 text-sm text-slate-900 outline-none transition focus:border-slate-950 disabled:cursor-not-allowed disabled:opacity-60"
            placeholder={providerEntry?.defaultModel ?? 'Use provider default model'}
          />
          <datalist id="summary-model-options">
            {availableModels.map((option) => (
              <option key={option} value={option} />
            ))}
          </datalist>
        </label>

        <label className="block">
          <span className="text-xs font-semibold uppercase tracking-[0.22em] text-slate-500">
            Chunk size
          </span>
          <input
            value={chunkSizeTokens}
            onChange={(event) => onChunkSizeTokensChange(event.target.value)}
            disabled={disabled}
            inputMode="numeric"
            className="mt-2 w-full rounded-[1.1rem] border border-slate-300 bg-white px-4 py-3 text-sm text-slate-900 outline-none transition focus:border-slate-950 disabled:cursor-not-allowed disabled:opacity-60"
            placeholder="Auto"
          />
          <p className="mt-2 text-xs leading-5 text-slate-500">
            Leave blank to let the backend choose the chunk size automatically.
          </p>
        </label>

        <label className="block lg:col-span-2">
          <span className="text-xs font-semibold uppercase tracking-[0.22em] text-slate-500">
            Base URL
          </span>
          <input
            value={baseUrl}
            onChange={(event) => onBaseUrlChange(event.target.value)}
            disabled={disabled}
            className="mt-2 w-full rounded-[1.1rem] border border-slate-300 bg-white px-4 py-3 text-sm text-slate-900 outline-none transition focus:border-slate-950 disabled:cursor-not-allowed disabled:opacity-60"
            placeholder="Leave blank to use the provider default"
          />
        </label>

        {requiresApiKey ? (
          <label className="block lg:col-span-2">
            <span className="text-xs font-semibold uppercase tracking-[0.22em] text-slate-500">
              API key
            </span>
            <input
              value={apiKey}
              type="password"
              onChange={(event) => onApiKeyChange(event.target.value)}
              disabled={disabled}
              className="mt-2 w-full rounded-[1.1rem] border border-slate-300 bg-white px-4 py-3 text-sm text-slate-900 outline-none transition focus:border-slate-950 disabled:cursor-not-allowed disabled:opacity-60"
              placeholder="Paste a Groq API key for this session"
            />
          </label>
        ) : null}
      </div>

      <div className="mt-5 flex flex-col gap-3 rounded-[1.35rem] border border-slate-200 bg-slate-50/80 p-4 sm:flex-row sm:items-center sm:justify-between">
        <p className="text-sm leading-6 text-slate-600">{details}</p>
        <button
          type="button"
          onClick={onCheckStatus}
          disabled={disabled || isChecking}
          className="rounded-full border border-slate-300 px-4 py-2 text-sm font-semibold text-slate-700 transition hover:border-slate-400 hover:bg-white disabled:cursor-not-allowed disabled:opacity-60"
        >
          {isChecking ? 'Checking...' : 'Check connection'}
        </button>
      </div>
    </section>
  )
}
