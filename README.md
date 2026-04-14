# YouTube Channel AI Summarizer

Full-stack app for turning a YouTube channel into a transcript and AI summary workspace.

The project combines a Flask API with a React + Vite frontend. A user can submit a YouTube channel handle, start transcript processing asynchronously, follow live progress over SSE, preview generated transcript files in the browser, generate AI summaries from saved transcripts, and download one file, selected files, or a ZIP bundle.

## What It Does

- Accepts YouTube channel URLs in `https://www.youtube.com/@handle` format
- Processes either:
  - the most recent `N` videos
  - videos published in the last `N` months
- Starts background processing through `POST /api/process`
- Streams live session events from `GET /api/progress/<session_id>`
- Shows session status snapshots from `GET /api/status/<session_id>`
- Checks AI provider health through `GET /api/ai/status`
- Starts transcript summarization through `POST /api/summarize/<session_id>`
- Streams summarization progress from `GET /api/summarize/progress/<session_id>`
- Exposes a results workspace backed by:
  - `GET /api/results/<session_id>`
  - `GET /api/preview/<session_id>/<filename>`
  - `GET /api/download/<session_id>/<filename>`
  - `POST /api/download-zip/<session_id>`
- Supports 3 summary modes:
  - single transcript
  - selected transcript group
  - whole channel transcript set
- Handles partial failures and all-failed sessions without breaking the whole run

## Stack

- Backend: Python 3.9, Flask, Flask-Cors
- Transcript tooling: `yt-dlp`, `youtube-transcript-api`
- Frontend: React 19, Vite 6, Tailwind CSS 3, TypeScript
- State model: in-memory session store with queued, running, done, partial-failure, failed, and cancelled states
- Realtime updates: Server-Sent Events
- AI providers: Ollama and Groq through an OpenAI-compatible client

## Current Product Flow

1. Start the Flask backend
2. Start the React frontend
3. Submit a channel URL, range mode, and value
4. Receive a `sessionId` immediately
5. Watch live progress over SSE
6. Inspect outputs and any per-video errors
7. Preview transcript content inline
8. Configure the AI provider and choose a summary mode
9. Watch independent summarization progress
10. Preview transcript and summary outputs inline
11. Download a single file, selected files, or all outputs as ZIP

## Local Setup

### Prerequisites

- Python `3.9+`
- Node.js and npm
- `yt-dlp` is installed with backend dependencies from `requirements.txt`

### Backend

Create the repo virtual environment and install backend dependencies:

```powershell
python -m venv venv
venv\Scripts\python.exe -m pip install -r requirements.txt
```

Optional PowerShell activation for the current shell:

```powershell
.\venv\Scripts\Activate.ps1
```

Start the Flask API:

```powershell
venv\Scripts\python.exe app.py
```

The backend runs on:

```text
http://127.0.0.1:5000
```

### Frontend

Install frontend dependencies:

```powershell
cd frontend
npm install
```

Start the Vite dev server:

```powershell
npm run dev
```

The frontend runs on:

```text
http://127.0.0.1:5173
```

By default, Vite proxies `/api/*` to `http://127.0.0.1:5000`.

## AI Provider Setup

You can use either provider below:

- `Ollama`
  - default base URL: `http://localhost:11434/v1`
  - default model: `qwen2.5:14b`
  - no API key required
- `Groq`
  - default base URL: `https://api.groq.com/openai/v1`
  - default model: `llama-3.3-70b-versatile`
  - requires `GROQ_API_KEY` or the frontend session key field

Optional environment variables:

```powershell
$env:AI_PROVIDER='ollama'
$env:AI_MODEL='qwen2.5:14b'
$env:AI_BASE_URL='http://localhost:11434/v1'
$env:GROQ_API_KEY='your-key'
```

If you need a different backend target in development:

```powershell
$env:VITE_BACKEND_PROXY_TARGET='http://127.0.0.1:5001'
npm run dev
```

## Verification

Run backend tests:

```powershell
venv\Scripts\python.exe -m unittest discover -s tests -v
```

Latest verified result:

```text
54 tests, OK
```

Build the frontend:

```powershell
cd frontend
npm run build
```

Latest verified result:

```text
Production build passes
```

To verify summarization end-to-end, make sure one provider is available:

- run `Ollama` locally on `http://localhost:11434`
- or provide `GROQ_API_KEY`

## Project Structure

```text
YT_scrapping/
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
`-- README.md
```

## Key Files

- `app.py`: Flask routes and API wiring
- `backend/services/background_jobs.py`: async session runner
- `backend/services/results.py`: manifest, preview, and ZIP helpers
- `backend/state/session_store.py`: in-memory session lifecycle model
- `frontend/src/App.tsx`: SPA shell and cross-component session state
- `frontend/src/components/ChannelForm.tsx`: submit flow and inline validation
- `frontend/src/components/SessionProbe.tsx`: snapshot + SSE live tracker
- `frontend/src/components/ResultsPanel.tsx`: transcript + summary workspace
- `frontend/src/components/ProviderSettings.tsx`: provider health and model settings
- `frontend/src/components/SummarizationProgress.tsx`: summary progress UI
- `frontend/src/components/SummaryViewer.tsx`: markdown summary previews
- `frontend/src/lib/api.ts`: shared frontend API client

## API Summary

| Method | Route | Purpose |
|---|---|---|
| `GET` | `/` | lightweight API status payload |
| `POST` | `/api/process` | start async processing and return `sessionId` |
| `POST` | `/api/cancel/<session_id>` | request cancellation for a running session |
| `GET` | `/api/status/<session_id>` | return the current session snapshot |
| `GET` | `/api/progress/<session_id>` | stream live SSE progress events |
| `GET` | `/api/ai/status` | check provider health and available models |
| `POST` | `/api/summarize/<session_id>` | start AI summarization for saved transcripts |
| `GET` | `/api/summarize/progress/<session_id>` | stream live summarization events |
| `GET` | `/api/results/<session_id>` | return outputs, summary, and errors |
| `GET` | `/api/preview/<session_id>/<filename>` | return transcript or summary preview content |
| `GET` | `/api/download/<session_id>/<filename>` | download one output file |
| `POST` | `/api/download-zip/<session_id>` | build ZIP for all or selected outputs |

## Notes

- The backend currently expects YouTube channel URLs in `@handle` format
- Generated transcript outputs are saved under `transcriptions/@channel_name_transcriptions_txt`
- Summary outputs are saved in the same session output directory as `summary_md` and `summary_txt`
- The app throttles requests to reduce the risk of YouTube rate-limiting
- Tests in this repo prefer `app.test_request_context(...)` over Flask `test_client()`
- Session outputs are the whitelist for preview and download endpoints

## Demo Assets

- Walkthrough GIF: [docs/assets/demo-walkthrough.gif](docs/assets/demo-walkthrough.gif)
- Demo script: [docs/demo-script.md](docs/demo-script.md)
- Capture helper: [tools/generate_demo_assets.ps1](tools/generate_demo_assets.ps1)
- Screenshot set:
  - [docs/assets/screenshots/01-home.png](docs/assets/screenshots/01-home.png)
  - [docs/assets/screenshots/02-running-session.png](docs/assets/screenshots/02-running-session.png)
  - [docs/assets/screenshots/03-results-preview.png](docs/assets/screenshots/03-results-preview.png)
  - [docs/assets/screenshots/04-all-failed-session.png](docs/assets/screenshots/04-all-failed-session.png)
  - [docs/assets/screenshots/05-mobile-results.png](docs/assets/screenshots/05-mobile-results.png)

### Preview

![Home screen](docs/assets/screenshots/01-home.png)

![Live progress tracker](docs/assets/screenshots/02-running-session.png)

![Results preview and downloads](docs/assets/screenshots/03-results-preview.png)

![All-failed state](docs/assets/screenshots/04-all-failed-session.png)

![Mobile view](docs/assets/screenshots/05-mobile-results.png)
