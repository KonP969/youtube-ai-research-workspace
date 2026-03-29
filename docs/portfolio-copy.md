# Portfolio Copy

## One-Liner

Full-stack YouTube transcript workspace built with Flask, React, Vite, and SSE live progress updates.

## Short Description

Built a full-stack app that accepts a YouTube channel handle, processes transcripts asynchronously, streams live progress updates to the frontend, and provides inline preview plus single and batch download workflows for generated outputs.

## Medium Description

Designed and implemented a portfolio-ready transcript processing app with a Flask backend and React frontend. The backend exposes async session-based processing, structured error handling, results manifests, preview routes, and ZIP downloads. The frontend submits new jobs, tracks live progress via Server-Sent Events, handles partial failures gracefully, and gives users a clean results workspace for previewing and downloading transcript files.

## Resume Bullet Variants

- Built a Flask + React app that converts YouTube channels into downloadable transcript workspaces with async job execution and SSE-based live progress tracking.
- Refactored a monolithic scraper into modular backend services and delivered a frontend that supports validation, status tracking, inline preview, and batch download workflows.
- Implemented resilient session-based processing with partial-failure handling, manifest-driven results, and a mobile-friendly SPA for transcript review and export.

## Suggested Screenshot Set

1. Channel form with validation and range controls
2. Live tracker showing progress bar and event timeline
3. Results workspace with preview pane
4. Error state showing failed videos next to successful outputs
