import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import ProviderSettings from './ProviderSettings'
import type { AIStatusResponse } from '../lib/api'

afterEach(() => {
  cleanup()
})

const baseStatus: AIStatusResponse = {
  provider: 'groq',
  model: 'llama-3.3-70b-versatile',
  status: 'disconnected',
  details: 'Check the provider before starting a summary run.',
  providers: {
    ollama: {
      available: true,
      requiresApiKey: false,
      defaultModel: 'qwen2.5:14b',
    },
    groq: {
      available: true,
      requiresApiKey: true,
      defaultModel: 'llama-3.3-70b-versatile',
    },
  },
}

function renderProviderSettings(provider: 'ollama' | 'groq') {
  return render(
    <ProviderSettings
      provider={provider}
      model={provider === 'groq' ? 'llama-3.3-70b-versatile' : 'qwen2.5:14b'}
      baseUrl=""
      apiKey=""
      chunkSizeTokens=""
      aiStatus={{ ...baseStatus, provider }}
      statusError={null}
      isChecking={false}
      onProviderChange={vi.fn()}
      onModelChange={vi.fn()}
      onBaseUrlChange={vi.fn()}
      onApiKeyChange={vi.fn()}
      onChunkSizeTokensChange={vi.fn()}
      onCheckStatus={vi.fn()}
    />,
  )
}

describe('ProviderSettings', () => {
  it('labels Ollama as local and Groq as cloud API', () => {
    renderProviderSettings('groq')

    expect(screen.getByRole('button', { name: /Ollama \(local\)/i })).toBeTruthy()
    expect(screen.getByRole('button', { name: /Groq \(cloud API\)/i })).toBeTruthy()
    expect(screen.getByText('Runs on this computer or another self-hosted OpenAI-compatible endpoint.')).toBeTruthy()
    expect(screen.getByText('Hosted Groq API. Sends transcript text to Groq and requires an API key.')).toBeTruthy()
  })

  it('makes the provider base URL field read as advanced and cloud-aware for Groq', () => {
    renderProviderSettings('groq')

    expect(screen.getByText('Provider base URL')).toBeTruthy()
    expect(screen.getByText('Advanced: leave blank to use Groq cloud API.')).toBeTruthy()
  })
})
