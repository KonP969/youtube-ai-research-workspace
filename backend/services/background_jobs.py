from __future__ import annotations

import os
from dataclasses import dataclass
from threading import Thread

from backend.services.ai_provider import AIProviderConfigurationError, resolve_ai_provider_config
from backend.services.chunker import chunk_text
from backend.services.incident_log import append_incident, build_block_id, seconds_between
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
    AggregateSummary,
    SummarizationError,
    VideoIndexEntry,
    load_transcript_document,
    merge_chunk_summaries,
    summarize_transcript_batch,
    summarize_transcript_chunk,
)
from backend.state.session_store import session_store
from backend.utils.errors import classify_exception
from backend.utils.validators import extract_channel_name, extract_video_id


ACTIVE_SUMMARIZATION_STATUSES = {"queued", "running"}
TERMINAL_SUMMARIZATION_STATUSES = {"done", "partial_failure", "failed", "cancelled"}


@dataclass(frozen=True)
class SummarizationProcessingResult:
    output_dir: str
    outputs: list[dict]
    message: str


def _build_processing_incident_context(session, *, is_resume_run):
    return {
        "session_id": session.session_id,
        "channel_url": session.channel_url,
        "option": session.option,
        "value": session.value,
        "language": session.language,
        "is_resume_run": is_resume_run,
    }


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
    elif "timeout" in lower_message or "timed out" in lower_message:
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


def _build_fallback_aggregate_summary(video_summaries, *, mode, title):
    topic_counts = {}
    recurring_insights = []
    for summary in video_summaries:
        for topic in summary.key_topics:
            topic_counts[topic] = topic_counts.get(topic, 0) + 1
        recurring_insights.extend(summary.main_insights[:2])

    top_topics = sorted(topic_counts.items(), key=lambda item: (-item[1], item[0]))
    strongest_overviews = [summary.overview for summary in video_summaries if summary.overview][:3]

    return AggregateSummary(
        mode=mode,
        title=title,
        executive_summary=[
            f"This report summarizes {len(video_summaries)} video(s) and highlights the strongest themes found in the generated video summaries.",
            *strongest_overviews,
        ],
        topic_frequency=[
            f"{topic} - appeared in {count} video(s) and should be reviewed as a recurring content theme."
            for topic, count in top_topics[:10]
        ],
        content_evolution=[
            "No clear evolution across this small sample; treat the report as a snapshot of recurring themes."
        ],
        key_recurring_insights=recurring_insights[:6] or strongest_overviews,
        video_index=[
            VideoIndexEntry(title=summary.title, date=summary.publish_date, one_liner=summary.overview)
            for summary in video_summaries
        ],
        source_titles=[summary.title for summary in video_summaries],
    )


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
                progress_callback(
                    event="chunk_started",
                    status="running",
                    stage="summarizing",
                    provider=config.provider,
                    model=config.model,
                    current_video=index,
                    total_videos=total_videos,
                    current_chunk=chunk_index,
                    total_chunks=len(chunks),
                    video_title=transcript.title,
                    message=f"Generating chunk {chunk_index}/{len(chunks)} for {transcript.title}.",
                )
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

            progress_callback(
                event="video_merging",
                status="running",
                stage="merging",
                provider=config.provider,
                model=config.model,
                current_video=index,
                total_videos=total_videos,
                current_chunk=len(chunks),
                total_chunks=len(chunks),
                video_title=transcript.title,
                message=f"Merging chunk summaries for {transcript.title}.",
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
        aggregate_mode = "selection" if mode == "selection" else "channel"
        try:
            aggregate_summary = summarize_transcript_batch(
                video_summaries,
                mode=aggregate_mode,
                provider=config.provider,
                model=config.model,
                base_url=config.base_url,
                api_key=api_key,
            )
        except SummarizationError as error:
            error_callback(_classify_summarization_error(error, title="Aggregate report"))
            aggregate_summary = _build_fallback_aggregate_summary(
                video_summaries,
                mode=aggregate_mode,
                title="Selection summary report" if mode == "selection" else "Channel summary report",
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

    resume_state = session.resume
    is_resume_run = bool(resume_state.can_resume and resume_state.remaining_videos)
    incident_context = _build_processing_incident_context(session, is_resume_run=is_resume_run)
    progress_total = resume_state.total_videos if is_resume_run else None
    progress_offset = resume_state.completed_videos if is_resume_run else 0
    resume_blocked_at = resume_state.blocked_at
    resume_after = resume_state.resume_after
    resume_cooldown_seconds = resume_state.cooldown_seconds
    resume_strategy = resume_state.resume_strategy
    resume_risk_level = resume_state.risk_level
    resume_suggested_max_videos = resume_state.suggested_max_videos
    completed_source_ids = {
        output.source_id
        for output in session.outputs
        if output.kind == "transcript" and output.source_id
    }
    seed_videos = None
    if is_resume_run:
        seed_videos = []
        for video in resume_state.remaining_videos:
            source_id = video.get("id") or extract_video_id(video.get("url", ""))
            if source_id and source_id in completed_source_ids:
                continue
            seed_videos.append(video)

    if session_store.is_cancel_requested(session_id):
        session_store.mark_cancelled(
            session_id,
            message="Processing was stopped before the run began.",
        )
        return None

    if is_resume_run:
        if not seed_videos:
            session_store.clear_resume(session_id)
            session_store.mark_done(
                session_id,
                output_dir=session.output_dir,
                message="Resume checkpoint contained only videos that were already saved. No re-scrape was needed.",
            )
            return None

        resume_message = (
            f"Resuming transcript collection from video {progress_offset + 1} of {progress_total}. "
            f"Keeping {progress_offset} transcript(s) already saved and testing {seed_videos[0]['title']} first."
        )
        session_store.clear_resume(session_id)
        session_store.mark_running(
            session_id,
            total=progress_total,
            message=resume_message,
        )
        session_store.set_resume_run_context(
            session_id,
            resumed_from_video=progress_offset + 1,
            completed_videos_before_resume=progress_offset,
            total_videos=progress_total,
            pending_videos=len(seed_videos),
            next_video_title=seed_videos[0]["title"],
            resume_strategy=resume_strategy,
            message=resume_message,
            last_blocked_at=resume_blocked_at,
            risk_level=resume_risk_level,
            suggested_max_videos=resume_suggested_max_videos,
        )
    else:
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
            source_id=output.get("source_id"),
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
            seed_videos=seed_videos,
            preserve_existing_outputs=is_resume_run,
            progress_offset=progress_offset,
            progress_total=progress_total,
            prior_block_history=session.to_dict().get("block_history", []),
        )
        if result.resume_checkpoint:
            block_id = build_block_id(session_id, result.resume_checkpoint["blocked_at"])
            session_store.add_block_record(
                session_id,
                reason_code=result.resume_checkpoint["reason_code"],
                blocked_at=result.resume_checkpoint["blocked_at"],
                cooldown_seconds=result.resume_checkpoint["cooldown_seconds"],
                completed_videos=result.resume_checkpoint["completed_videos"],
                total_videos=result.resume_checkpoint["total_videos"],
                remaining_videos=len(result.resume_checkpoint["remaining_videos"]),
                risk_level=result.resume_checkpoint.get("risk_level"),
                suggested_max_videos=result.resume_checkpoint.get("suggested_max_videos"),
                resume_strategy=result.resume_checkpoint.get("resume_strategy"),
                message=result.resume_checkpoint["message"],
                warning_message=result.resume_checkpoint.get("warning_message"),
                original_error_message=result.resume_checkpoint.get("original_error_message"),
            )
            append_incident(
                "request_blocked",
                {
                    **incident_context,
                    "block_id": block_id,
                    "blocked_at": result.resume_checkpoint["blocked_at"],
                    "resume_after": result.resume_checkpoint["resume_after"],
                    "cooldown_seconds": result.resume_checkpoint["cooldown_seconds"],
                    "completed_videos": result.resume_checkpoint["completed_videos"],
                    "total_videos": result.resume_checkpoint["total_videos"],
                    "remaining_videos": len(result.resume_checkpoint["remaining_videos"]),
                    "block_count": result.resume_checkpoint.get("block_count", 0),
                    "risk_level": result.resume_checkpoint.get("risk_level"),
                    "suggested_max_videos": result.resume_checkpoint.get("suggested_max_videos"),
                    "resume_strategy": result.resume_checkpoint.get("resume_strategy"),
                    "original_error_message": result.resume_checkpoint.get("original_error_message"),
                    "seconds_since_resume_start": (
                        seconds_between(
                            result.resume_checkpoint["blocked_at"],
                            session.run_context.started_at,
                        )
                        if is_resume_run
                        else None
                    ),
                    "newly_completed_videos_before_block": (
                        result.resume_checkpoint["completed_videos"] - progress_offset
                        if is_resume_run
                        else result.resume_checkpoint["completed_videos"]
                    ),
                },
            )
            if is_resume_run:
                append_incident(
                    "resume_blocked_again",
                    {
                        **incident_context,
                        "block_id": build_block_id(session_id, resume_blocked_at),
                        "prior_blocked_at": resume_blocked_at,
                        "prior_resume_after": resume_after,
                        "prior_cooldown_seconds": resume_cooldown_seconds,
                        "seconds_since_prior_block": seconds_between(
                            result.resume_checkpoint["blocked_at"],
                            resume_blocked_at,
                        ),
                        "seconds_since_resume_start": seconds_between(
                            result.resume_checkpoint["blocked_at"],
                            session.run_context.started_at,
                        ),
                        "new_block_id": block_id,
                        "new_blocked_at": result.resume_checkpoint["blocked_at"],
                        "new_resume_after": result.resume_checkpoint["resume_after"],
                        "new_cooldown_seconds": result.resume_checkpoint["cooldown_seconds"],
                        "completed_videos_before_resume": progress_offset,
                        "newly_completed_videos_before_reblock": (
                            result.resume_checkpoint["completed_videos"] - progress_offset
                        ),
                        "total_videos": result.resume_checkpoint["total_videos"],
                        "new_block_count": result.resume_checkpoint.get("block_count", 0),
                        "new_risk_level": result.resume_checkpoint.get("risk_level"),
                        "new_suggested_max_videos": result.resume_checkpoint.get("suggested_max_videos"),
                    },
                )
            session_store.set_resume_checkpoint(
                session_id,
                reason_code=result.resume_checkpoint["reason_code"],
                message=result.resume_checkpoint["message"],
                cooldown_seconds=result.resume_checkpoint["cooldown_seconds"],
                resume_after=result.resume_checkpoint["resume_after"],
                blocked_at=result.resume_checkpoint["blocked_at"],
                total_videos=result.resume_checkpoint["total_videos"],
                completed_videos=result.resume_checkpoint["completed_videos"],
                remaining_videos=result.resume_checkpoint["remaining_videos"],
                block_count=result.resume_checkpoint.get("block_count", 0),
                risk_level=result.resume_checkpoint.get("risk_level"),
                suggested_max_videos=result.resume_checkpoint.get("suggested_max_videos"),
                warning_message=result.resume_checkpoint.get("warning_message"),
                resume_strategy=result.resume_checkpoint.get("resume_strategy"),
                original_error_message=result.resume_checkpoint.get("original_error_message"),
            )

        has_any_transcripts = any(output.kind == "transcript" for output in session.outputs)
        if result.resume_checkpoint and not has_any_transcripts:
            session_store.mark_failed(
                session_id,
                message=result.message or "YouTube temporarily blocked transcript requests.",
                code=result.resume_checkpoint["reason_code"],
                retriable=True,
                details={
                    "resumeAfter": result.resume_checkpoint["resume_after"],
                    "cooldownSeconds": result.resume_checkpoint["cooldown_seconds"],
                    "remainingVideos": len(result.resume_checkpoint["remaining_videos"]),
                },
            )
            return result

        session_store.mark_done(
            session_id,
            output_dir=result.output_dir,
            message=(
                result.message
                or f"Saved {result.saved_transcripts} transcript(s) from {result.total_videos} video(s)."
            ),
        )
        if is_resume_run and not result.resume_checkpoint:
            append_incident(
                "resume_succeeded",
                {
                    **incident_context,
                    "block_id": build_block_id(session_id, resume_blocked_at),
                    "blocked_at": resume_blocked_at,
                    "resume_after": resume_after,
                    "cooldown_seconds": resume_cooldown_seconds,
                    "resume_started_at": session.run_context.started_at,
                    "resume_finished_at": session.updated_at,
                    "seconds_since_block": seconds_between(session.updated_at, resume_blocked_at),
                    "seconds_since_resume_start": seconds_between(session.updated_at, session.run_context.started_at),
                    "completed_videos_before_resume": progress_offset,
                    "newly_completed_videos": result.saved_transcripts,
                    "total_videos": result.total_videos,
                },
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
