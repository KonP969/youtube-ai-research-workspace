from __future__ import annotations

import os
from dataclasses import dataclass
from threading import Thread

from backend.services.ai_provider import AIProviderConfigurationError, resolve_ai_provider_config
from backend.services.chunker import chunk_text
from backend.services.report_builder import (
    build_aggregate_summary_markdown,
    build_summary_filename,
    build_video_summary_markdown,
    markdown_to_plain_text,
)
from backend.services.results import resolve_summarization_inputs
from backend.services.scraper import (
    ProcessingCancelled,
    build_transcriptions_output_dir,
    process_channel_transcripts_detailed,
)
from backend.services.summarizer import (
    SummarizationError,
    load_transcript_document,
    merge_chunk_summaries,
    summarize_transcript_batch,
    summarize_transcript_chunk,
)
from backend.state.session_store import session_store
from backend.utils.errors import classify_exception
from backend.utils.validators import extract_channel_name


ACTIVE_SUMMARIZATION_STATUSES = {"queued", "running"}
TERMINAL_SUMMARIZATION_STATUSES = {"done", "partial_failure", "failed", "cancelled"}


@dataclass(frozen=True)
class SummarizationProcessingResult:
    output_dir: str
    outputs: list[dict]
    message: str


def _classify_summarization_error(error, *, title):
    original_message = str(error)
    lower_message = original_message.lower()
    code = "SUMMARIZATION_ERROR"
    retriable = False
    message = original_message or "Summarization failed for this transcript."
    details = None

    if isinstance(error, AIProviderConfigurationError):
        code = "AI_PROVIDER_CONFIG"
        retriable = False
    elif isinstance(error, SummarizationError):
        code = "INVALID_MODEL_RESPONSE"
        retriable = True
        message = "The AI provider returned a response that could not be parsed into the expected summary format."
    elif "rate limit" in lower_message:
        code = "RATE_LIMIT"
        retriable = True
        message = "Rate limit reached. Try again in a moment or switch AI provider."
    elif "timeout" in lower_message:
        code = "TIMEOUT"
        retriable = True
        message = "The AI provider timed out while generating the summary."
    elif "empty" in lower_message:
        code = "EMPTY_TRANSCRIPT"
        retriable = False
        message = "This transcript is empty, so no summary could be generated."

    if message != original_message and original_message:
        details = {"originalMessage": original_message}

    return {
        "code": code,
        "title": title,
        "message": message,
        "retriable": retriable,
        "scope": "summarization",
        "details": details,
    }


def _write_summary_outputs(output_dir, *, mode, title, markdown_content):
    os.makedirs(output_dir, exist_ok=True)

    markdown_filename = build_summary_filename(mode=mode, extension="md")
    text_filename = build_summary_filename(mode=mode, extension="txt")
    markdown_path = os.path.join(output_dir, markdown_filename)
    text_path = os.path.join(output_dir, text_filename)
    plain_text_content = markdown_to_plain_text(markdown_content)

    with open(markdown_path, "w", encoding="utf-8") as handle:
        handle.write(markdown_content)

    with open(text_path, "w", encoding="utf-8") as handle:
        handle.write(plain_text_content)

    return [
        {
            "filename": markdown_filename,
            "path": markdown_path,
            "title": title,
            "kind": "summary_md",
            "status": "ready",
        },
        {
            "filename": text_filename,
            "path": text_path,
            "title": title,
            "kind": "summary_txt",
            "status": "ready",
        },
    ]


def _process_session_summarization(
    *,
    session,
    transcript_outputs,
    mode,
    settings,
    api_key,
    progress_callback,
    output_callback,
    error_callback,
):
    config = resolve_ai_provider_config(
        provider=settings.get("provider"),
        model=settings.get("model"),
        base_url=settings.get("base_url"),
        api_key=api_key,
    )
    chunk_size_tokens = settings.get("chunk_size_tokens")
    total_videos = len(transcript_outputs)
    video_summaries = []

    progress_callback(
        event="summarization_started",
        status="running",
        stage="preparing",
        provider=config.provider,
        model=config.model,
        total_videos=total_videos,
        message=f"Summarization started for {total_videos} transcript(s).",
    )

    for index, output in enumerate(transcript_outputs, start=1):
        transcript = load_transcript_document(output["path"], title=output["title"])

        try:
            chunks = chunk_text(
                transcript.content,
                chunk_size_tokens=chunk_size_tokens,
                provider=config.provider,
                model=config.model,
            )
            if not chunks:
                raise ValueError("Transcript content is empty.")

            progress_callback(
                event="video_summarizing",
                status="running",
                stage="chunking",
                provider=config.provider,
                model=config.model,
                current_video=index,
                total_videos=total_videos,
                current_chunk=0,
                total_chunks=len(chunks),
                video_title=transcript.title,
                message=f"Summarizing {transcript.title}.",
            )

            chunk_summaries = []
            for chunk_index, chunk in enumerate(chunks, start=1):
                chunk_summaries.append(
                    summarize_transcript_chunk(
                        transcript,
                        chunk,
                        config=config,
                        total_chunks=len(chunks),
                    )
                )
                progress_callback(
                    event="chunk_processed",
                    status="running",
                    stage="summarizing",
                    provider=config.provider,
                    model=config.model,
                    current_video=index,
                    total_videos=total_videos,
                    current_chunk=chunk_index,
                    total_chunks=len(chunks),
                    video_title=transcript.title,
                    message=f"Processed chunk {chunk_index}/{len(chunks)} for {transcript.title}.",
                )

            video_summary = merge_chunk_summaries(
                transcript,
                chunk_summaries,
                config=config,
            )
            video_summaries.append(video_summary)

            progress_callback(
                event="video_summarized",
                status="running",
                stage="summarizing",
                provider=config.provider,
                model=config.model,
                current_video=index,
                total_videos=total_videos,
                current_chunk=len(chunks),
                total_chunks=len(chunks),
                video_title=transcript.title,
                message=f"Finished summarizing {transcript.title}.",
            )
        except Exception as error:
            error_info = _classify_summarization_error(error, title=transcript.title)
            error_callback(error_info)
            progress_callback(
                event="summarization_error",
                status="running",
                stage="summarizing",
                provider=config.provider,
                model=config.model,
                current_video=index,
                total_videos=total_videos,
                video_title=transcript.title,
                message=error_info["message"],
            )

    if not video_summaries:
        raise RuntimeError("No summaries could be generated from the selected transcripts.")

    if mode == "single":
        markdown_content = build_video_summary_markdown(video_summaries[0])
        output_title = f"Summary report - {video_summaries[0].title}"
    else:
        progress_callback(
            event="aggregation_started",
            status="running",
            stage="aggregating",
            provider=config.provider,
            model=config.model,
            current_video=len(video_summaries),
            total_videos=total_videos,
            message="Aggregating the final report.",
        )
        aggregate_summary = summarize_transcript_batch(
            video_summaries,
            mode="selection" if mode == "selection" else "channel",
            provider=config.provider,
            model=config.model,
            base_url=config.base_url,
            api_key=api_key,
        )
        markdown_content = build_aggregate_summary_markdown(aggregate_summary)
        output_title = "Selection summary report" if mode == "selection" else "Channel summary report"

    output_dir = session.output_dir or os.path.dirname(transcript_outputs[0]["path"])
    created_outputs = _write_summary_outputs(output_dir, mode=mode, title=output_title, markdown_content=markdown_content)
    for output in created_outputs:
        output_callback(output)

    successful_count = len(video_summaries)
    message = f"Generated {len(created_outputs)} summary file(s) from {successful_count}/{total_videos} transcript(s)."
    return SummarizationProcessingResult(output_dir=output_dir, outputs=created_outputs, message=message)


def run_session_processing(session_id, process_fn=None):
    process_fn = process_fn or process_channel_transcripts_detailed
    session = session_store.get(session_id)
    if session is None:
        return None

    if session_store.is_cancel_requested(session_id):
        session_store.mark_cancelled(
            session_id,
            message="Processing was stopped before the run began.",
        )
        return None

    session_store.mark_running(session_id, message="Processing started")

    def progress_callback(*, status, current, total, video_title=None, message=None):
        session_store.record_progress(
            session_id,
            status=status,
            current=current,
            total=total,
            video_title=video_title,
            message=message,
        )

    def output_callback(output):
        session_store.add_output(
            session_id,
            filename=output["filename"],
            path=output["path"],
            title=output["title"],
            kind=output.get("kind", "transcript"),
            status=output.get("status", "ready"),
        )

    def video_error_callback(video_error):
        session_store.add_video_error(
            session_id,
            code=video_error["code"],
            title=video_error["title"],
            message=video_error["message"],
            retriable=video_error.get("retriable", False),
            scope=video_error.get("scope", "video"),
            url=video_error.get("url"),
            details=video_error.get("details"),
        )

    def cancel_check_fn():
        return session_store.is_cancel_requested(session_id)

    try:
        result = process_fn(
            channel_url=session.channel_url,
            option=session.option,
            value=session.value,
            language=session.language,
            consolidate=session.consolidate,
            progress_callback=progress_callback,
            output_callback=output_callback,
            video_error_callback=video_error_callback,
            cancel_check_fn=cancel_check_fn,
        )
        session_store.mark_done(
            session_id,
            output_dir=result.output_dir,
            message=(
                result.message
                or f"Saved {result.saved_transcripts} transcript(s) from {result.total_videos} video(s)."
            ),
        )
        return result
    except ProcessingCancelled as error:
        session_store.mark_cancelled(
            session_id,
            message=str(error),
            output_dir=build_transcriptions_output_dir(extract_channel_name(session.channel_url)),
        )
        return None
    except Exception as error:
        error_info = classify_exception(error)
        session_store.mark_failed(
            session_id,
            message=error_info["message"],
            code=error_info["code"],
            retriable=error_info["retriable"],
            scope=error_info["scope"],
            details=error_info.get("details"),
        )
        return None


def run_session_summarization(session_id, *, api_key=None, process_fn=None):
    process_fn = process_fn or _process_session_summarization
    session = session_store.get(session_id)
    if session is None:
        return None

    summarization = session.summarization
    if summarization.status not in ACTIVE_SUMMARIZATION_STATUSES:
        return None

    transcript_outputs = resolve_summarization_inputs(
        session.to_dict(),
        mode=summarization.mode,
        filenames=summarization.target_filenames,
    )
    if not transcript_outputs:
        session_store.mark_summarization_failed(
            session_id,
            message="No transcript files are available for summarization.",
            code="NO_TRANSCRIPTS_SELECTED",
            retriable=False,
        )
        return None

    session_store.mark_summarization_running(session_id, message="Summarization started.")

    def progress_callback(
        *,
        event,
        status=None,
        stage=None,
        provider=None,
        model=None,
        current_video=None,
        total_videos=None,
        current_chunk=None,
        total_chunks=None,
        video_title=None,
        message=None,
    ):
        session_store.record_summarization_progress(
            session_id,
            event=event,
            status=status,
            stage=stage,
            provider=provider,
            model=model,
            request_id=summarization.request_id,
            current_video=current_video,
            total_videos=total_videos,
            current_chunk=current_chunk,
            total_chunks=total_chunks,
            video_title=video_title,
            message=message,
        )

    def output_callback(output):
        session_store.add_summarization_output(
            session_id,
            filename=output["filename"],
            path=output["path"],
            title=output["title"],
            kind=output["kind"],
            status=output.get("status", "ready"),
        )

    def error_callback(error_info):
        session_store.add_summarization_error(
            session_id,
            code=error_info["code"],
            title=error_info["title"],
            message=error_info["message"],
            retriable=error_info.get("retriable", False),
            scope=error_info.get("scope", "summarization"),
            url=error_info.get("url"),
            details=error_info.get("details"),
        )

    try:
        result = process_fn(
            session=session,
            transcript_outputs=transcript_outputs,
            mode=summarization.mode,
            settings={
                "provider": summarization.provider,
                "model": summarization.model,
                "base_url": summarization.base_url,
                "chunk_size_tokens": summarization.chunk_size_tokens,
            },
            api_key=api_key,
            progress_callback=progress_callback,
            output_callback=output_callback,
            error_callback=error_callback,
        )
        session_store.mark_summarization_done(session_id, message=result.message)
        return result
    except Exception as error:
        error_info = _classify_summarization_error(error, title="Summarization")
        session_store.mark_summarization_failed(
            session_id,
            message=error_info["message"],
            code=error_info["code"],
            retriable=error_info["retriable"],
            details=error_info.get("details"),
        )
        return None


def start_session_processing(session_id, process_fn=None, thread_factory=None):
    thread_factory = thread_factory or Thread
    worker = thread_factory(
        target=run_session_processing,
        args=(session_id, process_fn),
        daemon=True,
    )
    worker.start()
    return worker


def start_session_summarization(session_id, *, api_key=None, process_fn=None, thread_factory=None):
    thread_factory = thread_factory or Thread
    worker = thread_factory(
        target=run_session_summarization,
        kwargs={
            "session_id": session_id,
            "api_key": api_key,
            "process_fn": process_fn,
        },
        daemon=True,
    )
    worker.start()
    return worker
