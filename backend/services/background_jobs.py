from threading import Thread

from backend.services.scraper import (
    ProcessingCancelled,
    build_transcriptions_output_dir,
    process_channel_transcripts_detailed,
)
from backend.state.session_store import session_store
from backend.utils.errors import classify_exception
from backend.utils.validators import extract_channel_name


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


def start_session_processing(session_id, process_fn=None, thread_factory=None):
    thread_factory = thread_factory or Thread
    worker = thread_factory(
        target=run_session_processing,
        args=(session_id, process_fn),
        daemon=True,
    )
    worker.start()
    return worker
