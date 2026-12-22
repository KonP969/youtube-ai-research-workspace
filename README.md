# YouTube Channel AI Summarizer

A full-stack research tool that turns a YouTube channel into a transcript workspace and optional AI-generated summary reports.

The app is useful when you want to scan a new topic quickly, review how a channel covers a subject over time, or build a local archive of video transcripts for later analysis. It accepts a YouTube channel handle, downloads available transcripts, tracks progress in the browser, previews results, and can summarize one video, a selected group, or the whole collected channel set.

![YouTube AI Research Workspace showing three collected transcripts and an inline preview](docs/assets/screenshots/06-current-results-workspace.jpg)

See a sanitized [example research output](examples/youtube-ai-research-report.md) based on a live run against a public YouTube channel.

This project was inspired by ideas from Christopher S. Penn's YouTube channel, especially workflows that treat YouTube channels as a fast research database for getting insight into a new topic: https://www.youtube.com/@cspenn

## Proof of Value

This project demonstrates how public video content can be turned into a structured research workspace instead of being reviewed manually video by video.

A typical use case:

1. Choose a YouTube channel relevant to a topic, competitor, market or learning area.
2. Collect available transcripts for the most recent videos or a defined time window.
3. Browse and preview transcript outputs in the browser.
4. Generate AI-assisted summaries for one video, selected videos or the full collected channel set.
5. Export transcript files, generated reports or a ZIP bundle for later research and analysis.

The value is not only transcript extraction. The project combines content collection, background processing, live progress tracking, preview/download workflows and optional LLM summarization into one local research workflow.

**Portfolio angle:** this is an example of AI-assisted research automation, useful for market research, topic discovery, competitive monitoring and building a reusable knowledge base from public video content.

## My Role

I designed the research workflow, application structure, session lifecycle and user flow from channel input through transcript preview, export and optional AI summarization. I used Claude Code and Codex to support implementation, debugging, refactoring and testing, while retaining responsibility for product decisions, architecture, validation and the final user experience.

## What It Does

- Accepts YouTube channel URLs in `https://www.youtube.com/@handle` format.
- Processes either the most recent `N` videos or videos published in the last `N` months.
- Downloads available transcripts with `yt-dlp` and `youtube-transcript-api`.
- Runs processing in the background and streams live progress with Server-Sent Events.
- Shows partial failures without discarding successful transcript outputs.
- Lets users preview transcript and summary files in the browser.
- Downloads one output file, selected files, or a ZIP bundle.
- Generates AI summaries from saved transcripts with Ollama or Groq.

## When To Use It

Use this repo for content research, market research, topic discovery, competitive monitoring, and building a transcript corpus from public YouTube channels.

It is not a general-purpose YouTube downloader, a production SaaS backend, or a way to bypass YouTube limits. YouTube may rate-limit or block transcript requests. Keep runs small, respect the platform, and treat scraping results as best-effort.

## Tech Stack

- Backend: Python, Flask, Flask-Cors
- Transcript tooling: `yt-dlp`, `youtube-transcript-api`
- AI client: OpenAI Python SDK used against OpenAI-compatible chat completion APIs
- AI providers: Ollama local/self-hosted endpoint and Groq cloud API
- Frontend: React, Vite, TypeScript, Tailwind CSS
- Frontend tests: Vitest, Testing Library, jsdom
- Backend tests: Python `unittest`
- Realtime updates: Server-Sent Events
- Runtime state: local in-memory session store with optional local runtime persistence

This project does not use the OpenAI Agents SDK. The OpenAI SDK is used as a standard OpenAI-compatible HTTP client for chat completions.

## Architecture

```text
Browser UI
  |
  | React + Vite frontend
  v
Flask API
  |
  | background session runner
  v
Transcript services
  |
  | yt-dlp / youtube-transcript-api
  v
Local output directory
  |
  | optional summarization
  v
Ollama or Groq through OpenAI-compatible chat completions
```

Core backend modules:

- `app.py`: Flask routes and API wiring
- `backend/services/scraper.py`: channel video lookup and transcript retrieval
- `backend/services/background_jobs.py`: async processing and summarization runners
- `backend/services/summarizer.py`: chunking, map-reduce summarization, report building
- `backend/services/ai_provider.py`: provider resolution and OpenAI-compatible client setup
- `backend/state/session_store.py`: session lifecycle and progress state
- `backend/services/results.py`: manifest, preview, and ZIP helpers

Core frontend modules:

- `frontend/src/App.tsx`: app shell and session state
- `frontend/src/components/ChannelForm.tsx`: channel submission workflow
- `frontend/src/components/SessionProbe.tsx`: session status and SSE progress
- `frontend/src/components/ResultsPanel.tsx`: transcript and summary workspace
- `frontend/src/components/ProviderSettings.tsx`: Ollama/Groq settings
- `frontend/src/components/SummarizeControls.tsx`: summary mode controls
- `frontend/src/components/SummaryViewer.tsx`: rendered summary preview

## Requirements

- Python 3.9+
- Node.js 20+ and npm
- An internet connection for YouTube transcript lookup
- Optional: Ollama or a Groq API key for AI summaries

## Install And Run

Commands are shown for Windows PowerShell and for macOS/Linux (bash/zsh). On macOS/Linux use `python3` if `python` is not available.

Clone the repository:

```bash
git clone https://github.com/KonP969/youtube-ai-research-workspace.git
cd youtube-ai-research-workspace
```

Create a Python virtual environment and install backend dependencies:

Windows PowerShell:

```powershell
python -m venv venv
venv\Scripts\python.exe -m pip install --upgrade pip
venv\Scripts\python.exe -m pip install -r requirements.txt
```

macOS/Linux:

```bash
python3 -m venv venv
venv/bin/python -m pip install --upgrade pip
venv/bin/python -m pip install -r requirements.txt
```

Start the Flask API:

```powershell
venv\Scripts\python.exe app.py   # Windows PowerShell
```

```bash
venv/bin/python app.py            # macOS/Linux
```

The backend runs at:

```text
http://127.0.0.1:5000
```

In a second terminal, install and run the frontend (same commands on every OS):

```bash
cd frontend
npm install
npm run dev
```

The frontend runs at:

```text
http://127.0.0.1:5181
```

Open the frontend URL in your browser. Vite proxies `/api/*` requests to `http://127.0.0.1:5000` by default.

To use another backend port, start the API with `PORT=5001` (PowerShell: `$env:PORT='5001'`) and point the frontend at it:

```powershell
$env:VITE_BACKEND_PROXY_TARGET='http://127.0.0.1:5001'
npm run dev
```

```bash
VITE_BACKEND_PROXY_TARGET='http://127.0.0.1:5001' npm run dev
```

## AI Summary Setup

Summaries are optional. Transcript downloading and previewing work without an AI provider.

### Ollama

Ollama is the default provider. The app expects an OpenAI-compatible endpoint:

```text
http://localhost:11434/v1
```

Typical local setup:

```bash
ollama pull qwen2.5:14b
ollama serve
```

Then use the default settings in the UI or set:

```powershell
$env:AI_PROVIDER='ollama'
$env:AI_MODEL='qwen2.5:14b'
$env:AI_BASE_URL='http://localhost:11434/v1'
```

```bash
export AI_PROVIDER='ollama'
export AI_MODEL='qwen2.5:14b'
export AI_BASE_URL='http://localhost:11434/v1'
```

Docker is optional. If your Ollama instance runs in Docker or on another host, expose the OpenAI-compatible endpoint and put that URL in `AI_BASE_URL` or in the frontend provider settings.

### Groq

Groq is a cloud provider and requires an API key. Transcript text sent for summarization is sent to Groq, so use it only for content you are comfortable processing through a cloud API.

```powershell
$env:AI_PROVIDER='groq'
$env:AI_MODEL='llama-3.3-70b-versatile'
$env:GROQ_API_KEY='your-groq-api-key'
```

```bash
export AI_PROVIDER='groq'
export AI_MODEL='llama-3.3-70b-versatile'
export GROQ_API_KEY='your-groq-api-key'
```

You can also paste the Groq API key into the frontend provider settings. The frontend keeps the key in browser memory for the current session and sends it to the backend per request in the `X-AI-API-Key` header.

## Generating Summaries

1. Start the backend and frontend.
2. Submit a channel URL and wait for transcript processing to finish.
3. Open the results workspace.
4. Choose an AI provider in the provider settings.
5. Choose one summary mode:
   - Single transcript: summarize one output file.
   - Selected transcripts: summarize only checked files.
   - Full channel set: summarize all transcript outputs from the session.
6. Start summarization and watch progress in the UI.
7. Preview or download the generated Markdown and text reports.

Large channels can exceed a model's practical context window. The backend uses token-aware chunking and a map-reduce style summarization flow: summarize chunks, merge video summaries, then aggregate selected videos or full channel outputs.

## API Summary

| Method | Route | Purpose |
|---|---|---|
| `GET` | `/` | API status payload |
| `POST` | `/api/process` | Start async channel processing |
| `POST` | `/api/cancel/<session_id>` | Request cancellation |
| `POST` | `/api/resume/<session_id>` | Resume a blocked or interrupted run when allowed |
| `GET` | `/api/status/<session_id>` | Return the current session snapshot |
| `GET` | `/api/progress/<session_id>` | Stream processing progress events |
| `GET` | `/api/ai/status` | Check AI provider health |
| `POST` | `/api/summarize/<session_id>` | Start AI summarization |
| `GET` | `/api/summarize/progress/<session_id>` | Stream summarization progress events |
| `GET` | `/api/results/<session_id>` | Return outputs, summaries, and errors |
| `GET` | `/api/preview/<session_id>/<filename>` | Preview transcript or summary content |
| `GET` | `/api/download/<session_id>/<filename>` | Download one output file |
| `POST` | `/api/download-zip/<session_id>` | Download selected or all outputs as ZIP |

## Test

Run backend tests:

```powershell
venv\Scripts\python.exe -m unittest discover -s tests -v   # Windows PowerShell
```

```bash
venv/bin/python -m unittest discover -s tests -v            # macOS/Linux
```

Run frontend tests and build:

```bash
cd frontend
npm test
npm run build
```

For a clean install verification from a fresh clone, see [docs/public-release-test-plan.md](docs/public-release-test-plan.md).

## Project Structure

```text
youtube-ai-research-workspace/
|-- app.py
|-- backend/
|   |-- services/
|   |-- state/
|   `-- utils/
|-- frontend/
|   |-- src/
|   |   |-- components/
|   |   `-- lib/
|   `-- public/
|-- docs/
|-- tests/
|-- tools/
|-- requirements.txt
`-- README.md
```

## Limitations

- Only channel URLs in `@handle` format are currently supported.
- Transcript availability depends on YouTube and the channel's captions.
- YouTube may rate-limit or temporarily block transcript requests.
- The backend is designed for local/dev usage, not multi-user production hosting.
- Groq summaries send transcript text to an external cloud provider.

## Future Work

A strong next step would be a knowledge-management layer over the transcript corpus, for example a knowledge graph workflow. One practical direction is a "Karpathy method" style pipeline: collect source material, extract entities and relationships, build an explorable graph, and use that graph for faster retrieval, comparison, and synthesis across channels or topics.
