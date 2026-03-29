# Demo Script

Use this as a 60-90 second walkthrough script for Loom, LinkedIn, or a portfolio page.

## 1. Hook

`This project turns a YouTube channel into a transcript workspace. Instead of waiting on a blocking scraper, the user starts a session instantly, follows progress live, and downloads clean transcript outputs when the run finishes.`

## 2. Problem

`I wanted a workflow for content research and transcript archiving that was faster and easier to inspect than running one-off scripts manually.`

## 3. Demo Flow

1. Open the frontend and show the channel form.
2. Paste a channel URL in `@handle` format.
3. Choose either recent videos or months back.
4. Start processing and point out the returned `sessionId`.
5. Show the live status tracker and event timeline updating from SSE.
6. Open the results workspace.
7. Preview one transcript inline.
8. Download a single file.
9. Select multiple outputs and download a ZIP.
10. Show how video-level failures are listed without killing the entire session.

## 4. Technical Callouts

- `Flask` backend with async background session runner
- `React + Vite` SPA frontend
- `SSE` progress streaming
- structured session state and error handling
- manifest-driven preview and download endpoints

## 5. Close

`The final result is a portfolio-ready full-stack project with async processing, live updates, resilient error handling, and a polished frontend workflow on top of a real backend API.`
