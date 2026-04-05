# YouTube Channel AI Summarizer v3.0 Roadmap

Source PRD:

- `YouTube_Channel_AI_Summarizer_PRD_v3.md`

Current reality check:

- The app already has a stable session model, SSE progress stream, results manifest, preview endpoint, and download flow.
- The current top-level session lifecycle is download-oriented and should stay backward-compatible for v2 behavior.
- Transcript outputs are currently identified by `filename`, not by YouTube `videoId`, so multi-select summarization should bind to saved outputs first.
- The frontend already has a clear split between live processing state in `SessionProbe.tsx` and saved outputs in `ResultsPanel.tsx`.

## Delivery goal

Add an AI summarization layer without breaking the existing transcript workflow.

Done means:

- transcript downloading still works unchanged
- AI provider health can be checked before a run
- a finished transcript session can trigger summary generation in 3 modes
- summary progress is visible independently from download progress
- generated summaries are saved as outputs and previewable/downloadable in the existing workspace

## Contract freeze for v3

### 1. Session snapshot shape

Keep the existing top-level download fields intact and add a dedicated `summarization` object.

Reason:

- avoids breaking v2 consumers
- keeps transcript download state separate from summary state
- allows `session.status` to stay terminal while summarization is still running

Target shape:

```json
{
  "session_id": "uuid",
  "status": "done",
  "current": 8,
  "total": 8,
  "outputs": [],
  "video_errors": [],
  "summarization": {
    "status": "idle",
    "mode": null,
    "provider": null,
    "model": null,
    "request_id": null,
    "stage": "idle",
    "current_video": 0,
    "total_videos": 0,
    "current_chunk": 0,
    "total_chunks": 0,
    "completed_outputs": 0,
    "target_filenames": [],
    "outputs": [],
    "errors": [],
    "error_info": null,
    "events": [],
    "started_at": null,
    "finished_at": null,
    "updated_at": "2026-04-05T00:00:00+00:00"
  }
}
```

Proposed summarization statuses:

- `idle`
- `queued`
- `running`
- `done`
- `partial_failure`
- `failed`
- `cancelled`

Proposed summarization stages:

- `idle`
- `preparing`
- `chunking`
- `summarizing`
- `aggregating`
- `persisting`
- `done`

### 2. Summary output kinds

Do not create a parallel file registry. Reuse `outputs` and distinguish by `kind`.

Target `kind` values:

- `transcript`
- `summary_md`
- `summary_txt`

Result:

- existing preview/download endpoints can stay generic
- ZIP export works with no new storage abstraction
- frontend can filter or badge outputs by kind

### 3. Summarization request contract

Use saved output filenames instead of `videoIds`.

Reason:

- current UI selection is filename-based
- current manifest does not expose video ids
- this avoids a larger metadata refactor in phase 1

Endpoint:

- `POST /api/summarize/<session_id>`

Request body:

```json
{
  "mode": "single",
  "filenames": ["demo-video.en.txt"],
  "settings": {
    "provider": "ollama",
    "model": "qwen2.5:14b",
    "chunkSizeTokens": 6000
  }
}
```

Rules:

- `single` requires exactly 1 transcript filename
- `selection` requires 2+ transcript filenames
- `channel` ignores `filenames` and uses all transcript outputs in the session
- only `kind=transcript` files are valid inputs
- reject summarization if the session download is not in a terminal state

Headers:

- `X-AI-API-Key` only when provider is `groq`

Accepted response:

```json
{
  "status": "accepted",
  "message": "Summarization started.",
  "sessionId": "uuid",
  "session_id": "uuid",
  "requestId": "sum-uuid",
  "summarization": {
    "status": "queued",
    "mode": "single"
  }
}
```

### 4. AI status contract

Endpoint:

- `GET /api/ai/status`

Recommended response:

```json
{
  "provider": "ollama",
  "model": "qwen2.5:14b",
  "status": "connected",
  "details": "Ollama reachable at http://localhost:11434/v1",
  "providers": {
    "ollama": {
      "available": true,
      "requiresApiKey": false,
      "defaultModel": "qwen2.5:14b"
    },
    "groq": {
      "available": true,
      "requiresApiKey": true,
      "defaultModel": "llama-3.3-70b-versatile"
    }
  }
}
```

Notes:

- `status` should be one of `connected`, `disconnected`, or `degraded`
- no API key is returned
- the backend should not persist or log the provided key

### 5. Preview strategy

Canonical preview route should stay:

- `GET /api/preview/<session_id>/<filename>`

Decision:

- summary files should be previewed through the existing preview endpoint
- `GET /api/summary/<session_id>/<summary_filename>` is optional as a thin alias only if PRD parity is needed

Reason:

- fewer moving parts
- no duplicate output lookup logic
- current preview contract already returns `filename`, `title`, `kind`, and `content`

### 6. Summarization progress stream contract

Keep a dedicated summarization stream so the current transcript SSE consumer stays stable.

Endpoint:

- `GET /api/summarize/progress/<session_id>`

Payload shape:

```json
{
  "sessionId": "uuid",
  "requestId": "sum-uuid",
  "status": "running",
  "stage": "summarizing",
  "mode": "selection",
  "provider": "ollama",
  "model": "qwen2.5:14b",
  "current_video": 2,
  "total_videos": 5,
  "current_chunk": 3,
  "total_chunks": 7,
  "video_title": "Video 2",
  "message": "Processing chunk 3 of 7 for Video 2.",
  "created_at": "2026-04-05T00:00:00+00:00"
}
```

Supported SSE event names:

- `summarization_started`
- `video_summarizing`
- `chunk_processed`
- `video_summarized`
- `aggregation_started`
- `summarization_done`
- `summarization_error`

Implementation note:

- keep the event payload flat, similar to the existing progress stream
- store summarization events under `session.summarization.events`, not under top-level `events`

### 7. Results manifest extension

Current manifest should gain a dedicated summarization block.

Target shape:

```json
{
  "sessionId": "uuid",
  "status": "done",
  "outputs": [],
  "videoErrors": [],
  "summary": {
    "current": 8,
    "total": 8,
    "outputCount": 10,
    "videoErrorCount": 1,
    "transcriptCount": 8,
    "summaryCount": 2
  },
  "summarization": {
    "status": "done",
    "mode": "channel",
    "completed_outputs": 2
  }
}
```

## Component and file map

### Backend

- `backend/services/ai_provider.py`
  - provider abstraction
  - Ollama and Groq client factories
  - health checks
- `backend/services/chunker.py`
  - sentence-aware token chunking
- `backend/services/summarizer.py`
  - transcript -> chunks -> summaries -> aggregate orchestration
- `backend/services/report_builder.py`
  - markdown and plain text report output
- `backend/services/background_jobs.py`
  - new summarization runner
- `backend/state/session_store.py`
  - `summarization` sub-state and event helpers
- `backend/services/results.py`
  - output counting by kind
  - manifest extension for summary metadata
- `app.py`
  - AI status route
  - summarize start route
  - summarize progress SSE route

### Frontend

- `frontend/src/lib/api.ts`
  - AI status, summarize start, summarize progress, provider settings types
- `frontend/src/components/ProviderSettings.tsx`
  - provider toggle, key input, model selection, health status
- `frontend/src/components/SummarizeControls.tsx`
  - `single`, `selection`, `channel` actions
- `frontend/src/components/SummarizationProgress.tsx`
  - summarization SSE consumer and progress UI
- `frontend/src/components/SummaryViewer.tsx`
  - markdown rendering and exports
- `frontend/src/components/ResultsPanel.tsx`
  - output filtering and summary actions
- `frontend/src/App.tsx`
  - provider settings state and active summary view routing

## Recommended implementation order

### Phase 0 - contract freeze

Done when:

- the v3 contracts above are accepted as source of truth
- implementation uses filenames for summary selection
- preview strategy is fixed before code work begins

### Phase 1 - backend AI foundation

Tasks:

- `AI-01`
- `AI-02`
- `AI-03`
- `AI-04`
- `AI-05`

Commit point:

- after provider abstraction, chunker foundation, dependencies, and `GET /api/ai/status`

### Phase 2 - summarization core

Tasks:

- `AI-06`
- `AI-07`
- `AI-08`
- `AI-09`
- `AI-10`

Commit point:

- after chunk summarization, recursive reduction, and report builders are covered by tests

### Phase 3 - session and API integration

Tasks:

- `AI-11`
- `AI-12`
- `AI-13`
- `AI-14`

Commit point:

- after session sub-state, background runner, summarize endpoint, and summary outputs are wired end-to-end

### Phase 4 - frontend integration

Tasks:

- `AI-15`
- `AI-16`
- `AI-17`
- `AI-18`

Commit point:

- after provider settings, summarize actions, live progress, and summary viewer work together in the browser

### Phase 5 - polish and verification

Tasks:

- `AI-19`
- `AI-20`
- `AI-21`
- `AI-22`

Commit point:

- after retry messaging, edge cases, README updates, and manual end-to-end verification

## Critical path

`AI-01 -> AI-04 -> AI-06 -> AI-07 -> AI-09 -> AI-10 -> AI-11 -> AI-12 -> AI-13 -> AI-18 -> AI-22`

## Risk notes

- The main architectural risk is mixing download progress and summarization progress in the same state object.
- The main product risk is weak selection identity. Using filenames now is the pragmatic choice, but a future metadata refactor may add stable output ids.
- The main reliability risk is chunk merge recursion on very large transcript sets. This needs focused tests before frontend work starts.
- The main UX risk is treating summary outputs like transcripts without filtering; the results panel should visually separate them.

## Immediate next step

Start Phase 1 by implementing the backend AI foundation in this order:

1. add dependencies to `requirements.txt`
2. create `backend/services/ai_provider.py`
3. create `backend/services/chunker.py`
4. add `GET /api/ai/status`
5. add backend tests for provider status and chunking behavior
