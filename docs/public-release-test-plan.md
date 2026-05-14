# Public Release Test Plan

Use this checklist to verify that a GitHub user can clone, install, run, and test the project without any AI tooling.

## Goal

Confirm that a fresh clone works with standard Python and Node.js commands.

## Environment

- Windows PowerShell
- Python 3.9+
- Node.js 20+
- Git
- Optional: Ollama running at `http://localhost:11434/v1`
- Optional: Groq API key

## Steps

1. Create a fresh parent directory outside the working repo.

```powershell
mkdir C:\temp\yt-summarizer-release-test
cd C:\temp\yt-summarizer-release-test
```

2. Clone the public repository.

```powershell
git clone https://github.com/KonP969/YT_scrapper.git
cd YT_scrapper
```

3. Confirm the clone does not include private local artifacts.

```powershell
Test-Path .runtime
Test-Path .specstory
Test-Path .taskmaster
Test-Path .planning
Test-Path transcriptions
```

Each command should return `False`.

4. Install backend dependencies.

```powershell
python -m venv venv
venv\Scripts\python.exe -m pip install --upgrade pip
venv\Scripts\python.exe -m pip install -r requirements.txt
```

5. Run backend tests.

```powershell
venv\Scripts\python.exe -m unittest discover -s tests -v
```

Expected result: the command exits with code `0`.

6. Install frontend dependencies.

```powershell
cd frontend
npm install
```

7. Run frontend tests and production build.

```powershell
npm test
npm run build
```

Expected result: both commands exit with code `0`.

8. Start the backend.

```powershell
cd ..
venv\Scripts\python.exe app.py
```

Expected result: Flask listens at `http://127.0.0.1:5000`.

9. In another terminal, start the frontend.

```powershell
cd C:\temp\yt-summarizer-release-test\YT_scrapper\frontend
npm run dev
```

Expected result: Vite listens at `http://127.0.0.1:5181`.

10. Open the app and verify basic UI flow.

```text
http://127.0.0.1:5181
```

Submit a small channel run, for example 1-2 recent videos from a public channel with available transcripts. Confirm that a session starts, progress appears, and outputs can be previewed or downloaded.

11. Optional Ollama summary smoke test.

```powershell
ollama pull qwen2.5:14b
ollama serve
```

Use the frontend provider settings with:

```text
Provider: Ollama
Base URL: http://localhost:11434/v1
Model: qwen2.5:14b
```

Generate a summary for one transcript and confirm Markdown/text outputs appear.

12. Optional Groq summary smoke test.

```powershell
$env:GROQ_API_KEY='your-groq-api-key'
```

Use the frontend provider settings with:

```text
Provider: Groq
Model: llama-3.3-70b-versatile
```

Generate a summary for one transcript and confirm Markdown/text outputs appear.

## Public Safety Checks

Run these before publishing:

```powershell
git status --short
git ls-files --others --exclude-standard
git grep -n -I -E "(sk-[A-Za-z0-9_-]{20,}|gsk_[A-Za-z0-9_-]{20,}|AIza[0-9A-Za-z_-]{20,}|GROQ_API_KEY=|OPENAI_API_KEY=|linkedin\.com/in/)"
```

Expected result:

- Only intentional source/documentation changes appear in `git status`.
- No private local artifacts appear in `git ls-files --others --exclude-standard`.
- `git grep` does not return secrets, personal paths, or private identity references in tracked files.
