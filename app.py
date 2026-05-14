import os
import shutil
import subprocess
import sys
import json
import time
from datetime import datetime, timezone
from uuid import uuid4

from flask import Flask, Response, jsonify, request, send_file, stream_with_context
from flask_cors import CORS
from youtube_transcript_api import YouTubeTranscriptApi

from backend.services.ai_provider import (
    AIProviderConfigurationError,
    get_ai_status as get_ai_provider_status,
    resolve_ai_provider_config,
)
from backend.services.background_jobs import start_session_processing, start_session_summarization
from backend.services.consolidator import consolidate_txt_files as service_consolidate_txt_files
from backend.services.incident_log import append_incident, build_block_id, seconds_between
from backend.services.processor import clean_vtt_file, process_vtt_to_txt
from backend.services.results import (
    build_results_manifest,
    build_zip_buffer,
    get_output_entry,
    read_output_preview,
    resolve_summarization_inputs,
    resolve_output_path,
    resolve_requested_outputs,
)
from backend.services.scraper import (
    download_transcript_txt as service_download_transcript_txt,
    download_vtt_files as service_download_vtt_files,
    get_channel_videos as service_get_channel_videos,
    get_video_urls as service_get_video_urls,
    process_channel_transcripts as service_process_channel_transcripts,
    yt_dlp_command as service_yt_dlp_command,
)
from backend.state.session_store import session_store
from backend.utils.errors import error_payload
from backend.utils.file_manager import cleanup_directories
from backend.utils.runtime import env_flag
from backend.utils.validators import (
    extract_channel_name,
    extract_video_id,
    sanitize_filename,
    select_video_filters,
)

app = Flask(__name__)
CORS(app)
TERMINAL_SESSION_STATUSES = {"done", "partial_failure", "failed", "cancelled"}
TERMINAL_SUMMARIZATION_STATUSES = {"done", "partial_failure", "failed", "cancelled"}
MAX_RECOMMENDED_VIDEOS_PER_RUN = 20


def yt_dlp_command(*args):
    return service_yt_dlp_command(
        *args,
        executable=os.getenv("YT_DLP_BIN"),
        which_fn=shutil.which,
        python_executable=sys.executable,
    )


def get_channel_videos(channel_url, months=None, num_videos=None, cancel_check_fn=None, sleep_fn=None):
    return service_get_channel_videos(
        channel_url,
        months=months,
        num_videos=num_videos,
        run_fn=subprocess.run,
        popen_factory=subprocess.Popen,
        command_builder=yt_dlp_command,
        now_fn=datetime.now,
        cancel_check_fn=cancel_check_fn,
        sleep_fn=sleep_fn,
    )


def get_video_urls(channel_url, months=None, num_videos=None):
    return service_get_video_urls(channel_url, months=months, num_videos=num_videos)


def download_transcript_txt(video, output_dir, language="en", transcript_api=None):
    return service_download_transcript_txt(
        video,
        output_dir,
        language=language,
        transcript_api=transcript_api,
        transcript_api_factory=YouTubeTranscriptApi,
    )


def download_vtt_files(video_urls, output_dir, language="en"):
    return service_download_vtt_files(
        video_urls,
        output_dir,
        language=language,
        run_fn=subprocess.run,
        command_builder=yt_dlp_command,
    )


def process_channel_transcripts(channel_url, option, value, language="en", consolidate=False):
    # Keep these module-level wrappers to preserve a stable public API for tests.
    return service_process_channel_transcripts(
        channel_url=channel_url,
        option=option,
        value=value,
        language=language,
        consolidate=consolidate,
        get_channel_videos_fn=get_channel_videos,
        download_transcript_txt_fn=download_transcript_txt,
        consolidate_txt_files_fn=service_consolidate_txt_files,
        cleanup_directories_fn=cleanup_directories,
        transcript_api_factory=YouTubeTranscriptApi,
    )


def format_sse_event(payload, event=None):
    lines = []
    if event:
        lines.append(f"event: {event}")
    lines.append(f"data: {json.dumps(payload)}")
    return "\n".join(lines) + "\n\n"


def json_error_response(code, message, status_code, *, retriable=False, details=None):
    return jsonify(error_payload(code, message, retriable=retriable, details=details)), status_code


def validate_month_scope(channel_url, months):
    videos = get_channel_videos(channel_url, months=months)
    detected_videos = len(videos)
    suggested_months = max(1, min(months - 1, int((months * MAX_RECOMMENDED_VIDEOS_PER_RUN) / detected_videos)))

    if detected_videos <= MAX_RECOMMENDED_VIDEOS_PER_RUN:
        return None

    return json_error_response(
        "MONTH_SCOPE_EXCEEDS_SAFE_LIMIT",
        (
            f"The last {months} month(s) contain {detected_videos} videos for this channel. "
            f"Keep a single scrape at {MAX_RECOMMENDED_VIDEOS_PER_RUN} videos max. "
            "Reduce the month range or switch to the recent videos option."
        ),
        409,
        retriable=True,
        details={
            "requestedMonths": months,
            "detectedVideos": detected_videos,
            "recommendedMaxVideos": MAX_RECOMMENDED_VIDEOS_PER_RUN,
            "suggestedMonths": suggested_months if months > 1 else None,
        },
    )


def parse_iso_datetime(value):
    if not value:
        return None

    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


def stream_session_events(session_id, poll_interval=0.2):
    last_event_index = 0

    while True:
        snapshot = session_store.get_snapshot(session_id)
        if snapshot is None:
            yield format_sse_event({"status": "error", "message": "Session not found."}, event="error")
            break

        events = snapshot["events"]
        while last_event_index < len(events):
            event_payload = {
                "sessionId": session_id,
                "status": snapshot["status"],
                "cancel_requested": snapshot.get("cancel_requested", False),
                "error_info": snapshot.get("error_info"),
                "outputs": snapshot.get("outputs", []),
                "video_errors": snapshot.get("video_errors", []),
                "resume": snapshot.get("resume"),
                "run_context": snapshot.get("run_context"),
                **events[last_event_index],
            }
            yield format_sse_event(event_payload, event=events[last_event_index]["status"])
            last_event_index += 1

        if snapshot["status"] in TERMINAL_SESSION_STATUSES and last_event_index >= len(events):
            break

        time.sleep(poll_interval)


def stream_summarization_events(session_id, poll_interval=0.2):
    last_event_index = 0

    while True:
        snapshot = session_store.get_snapshot(session_id)
        if snapshot is None:
            yield format_sse_event({"status": "error", "message": "Session not found."}, event="error")
            break

        summarization = snapshot.get("summarization") or {}
        events = summarization.get("events", [])
        while last_event_index < len(events):
            event_payload = {
                "sessionId": session_id,
                **events[last_event_index],
            }
            yield format_sse_event(event_payload, event=events[last_event_index]["event"])
            last_event_index += 1

        if summarization.get("status") in TERMINAL_SUMMARIZATION_STATUSES and last_event_index >= len(events):
            break

        time.sleep(poll_interval)


def _parse_chunk_size(value):
    if value in (None, ""):
        return None

    parsed_value = int(value)
    if parsed_value <= 0:
        raise ValueError("chunkSizeTokens must be greater than zero.")

    return parsed_value


@app.route("/", methods=["GET", "POST"])
def index():
    if request.method == "GET":
        return jsonify(
            {
                "name": "YouTube Channel AI Summarizer API",
                "status": "ok",
                "frontendDevUrl": "http://127.0.0.1:5173",
                "docs": {
                    "readme": "See README.md for setup and API usage.",
                },
            }
        )

    if request.method == "POST":
        try:
            print("=== POST request received ===")
            channel_url = request.form["channel_url"]
            option = request.form["option"]
            value = int(request.form["value"])
            consolidate = request.form.get("consolidate") == "yes"

            output_dir, saved_transcripts, total_videos = process_channel_transcripts(
                channel_url=channel_url,
                option=option,
                value=value,
                language="en",
                consolidate=consolidate,
            )

            return jsonify(
                {
                    "status": "success",
                    "message": (
                        f"Process completed successfully! "
                        f"Saved {saved_transcripts} transcript(s) from {total_videos} video(s)."
                    ),
                    "outputDir": output_dir,
                }
            )

        except Exception as e:
            return jsonify({"status": "error", "message": str(e)}), 500


@app.route("/api/process", methods=["POST"])
def process_channel():
    try:
        print("=== API request received ===")
        data = request.get_json(silent=True) or {}
        channel_url = data["channelUrl"]
        option = data.get("option", "videos")
        value = int(data.get("value", 5))
        language = data.get("language", "en")
        consolidate = data.get("consolidate", False)

        if option == "months":
            validation_error = validate_month_scope(channel_url, value)
            if validation_error is not None:
                return validation_error

        session = session_store.create(
            channel_url=channel_url,
            option=option,
            value=value,
            consolidate=consolidate,
            language=language,
        )
        start_session_processing(session.session_id)

        return jsonify(
            {
                "status": "accepted",
                "message": "Processing started.",
                "sessionId": session.session_id,
                "session_id": session.session_id,
            }
        ), 202

    except (KeyError, ValueError, TypeError) as error:
        print(f"Invalid request in process_channel: {str(error)}")
        return json_error_response("INVALID_REQUEST", "Invalid request payload.", 400)
    except Exception as e:
        print(f"Error in process_channel: {str(e)}")
        return json_error_response("PROCESS_START_FAILED", str(e), 500)


@app.route("/api/ai/status", methods=["GET"])
def get_ai_status_route():
    try:
        payload = get_ai_provider_status(
            provider=request.args.get("provider"),
            model=request.args.get("model"),
            base_url=request.args.get("baseUrl") or request.args.get("base_url"),
            api_key=request.headers.get("X-AI-API-Key"),
        )
        return jsonify(payload)
    except AIProviderConfigurationError as error:
        return json_error_response("INVALID_AI_PROVIDER_CONFIG", str(error), 400)
    except Exception as error:
        return json_error_response("AI_STATUS_FAILED", str(error), 500)


@app.route("/api/summarize/<session_id>", methods=["POST"])
def start_summarization(session_id):
    snapshot = session_store.get_snapshot(session_id)
    if snapshot is None:
        return json_error_response("SESSION_NOT_FOUND", "Session not found.", 404)

    if snapshot["status"] not in TERMINAL_SESSION_STATUSES:
        return json_error_response("SESSION_NOT_READY", "Transcript processing must finish before summarization starts.", 409)

    if (snapshot.get("summarization") or {}).get("status") in {"queued", "running"}:
        return json_error_response("SUMMARIZATION_ALREADY_RUNNING", "Summarization is already running for this session.", 409)

    try:
        payload = request.get_json(silent=True) or {}
        mode = str(payload.get("mode") or "").strip().lower()
        filenames = payload.get("filenames") or []
        settings = payload.get("settings") or {}
        provider = settings.get("provider")
        model = settings.get("model")
        base_url = settings.get("baseUrl") or settings.get("base_url")
        chunk_size_tokens = _parse_chunk_size(settings.get("chunkSizeTokens") or settings.get("chunk_size_tokens"))
        api_key = request.headers.get("X-AI-API-Key")

        config = resolve_ai_provider_config(
            provider=provider,
            model=model,
            base_url=base_url,
            api_key=api_key,
        )
        selected_outputs = resolve_summarization_inputs(snapshot, mode=mode, filenames=filenames)

        if mode == "single" and len(selected_outputs) != 1:
            return json_error_response("INVALID_SUMMARIZATION_SELECTION", "Single summary mode requires exactly one transcript file.", 400)
        if mode == "selection" and len(selected_outputs) < 2:
            return json_error_response("INVALID_SUMMARIZATION_SELECTION", "Selection summary mode requires at least two transcript files.", 400)
        if mode == "channel" and not selected_outputs:
            return json_error_response("NO_TRANSCRIPTS_SELECTED", "No transcript files are available for channel summarization.", 400)
        if mode not in {"single", "selection", "channel"}:
            return json_error_response("INVALID_SUMMARIZATION_MODE", "Invalid summarization mode.", 400)

        request_id = f"sum-{uuid4()}"
        session_store.queue_summarization(
            session_id,
            mode=mode,
            provider=config.provider,
            model=config.model,
            base_url=config.base_url,
            chunk_size_tokens=chunk_size_tokens,
            request_id=request_id,
            target_filenames=[output["filename"] for output in selected_outputs],
            total_videos=len(selected_outputs),
        )
        start_session_summarization(session_id, api_key=api_key)

        return jsonify(
            {
                "status": "accepted",
                "message": "Summarization started.",
                "sessionId": session_id,
                "session_id": session_id,
                "requestId": request_id,
                "summarization": {
                    "status": "queued",
                    "mode": mode,
                },
            }
        ), 202
    except AIProviderConfigurationError as error:
        return json_error_response("INVALID_AI_PROVIDER_CONFIG", str(error), 400)
    except (TypeError, ValueError) as error:
        return json_error_response("INVALID_REQUEST", str(error), 400)


@app.route("/api/cancel/<session_id>", methods=["POST"])
def cancel_session(session_id):
    snapshot = session_store.get_snapshot(session_id)
    if snapshot is None:
        return json_error_response("SESSION_NOT_FOUND", "Session not found.", 404)

    if snapshot["status"] in TERMINAL_SESSION_STATUSES:
        return json_error_response("SESSION_ALREADY_FINISHED", "This session is already finished.", 409)

    session_store.request_cancel(session_id)
    return jsonify(
        {
            "status": "accepted",
            "message": "Stop requested. The run will stop after the current step.",
            "sessionId": session_id,
            "session_id": session_id,
        }
    ), 202


@app.route("/api/resume/<session_id>", methods=["POST"])
def resume_session(session_id):
    snapshot = session_store.get_snapshot(session_id)
    if snapshot is None:
        return json_error_response("SESSION_NOT_FOUND", "Session not found.", 404)

    if snapshot["status"] not in TERMINAL_SESSION_STATUSES:
        return json_error_response("SESSION_NOT_READY", "This session is still active.", 409)

    resume_state = snapshot.get("resume") or {}
    remaining_videos = resume_state.get("remaining_videos") or []
    if not resume_state.get("can_resume") or not remaining_videos:
        return json_error_response("SESSION_NOT_RESUMABLE", "This session does not have a resumable checkpoint.", 409)

    resume_after = parse_iso_datetime(resume_state.get("resume_after"))
    now = datetime.now(timezone.utc)
    block_id = build_block_id(session_id, resume_state.get("blocked_at"))
    base_incident_payload = {
        "session_id": session_id,
        "channel_url": snapshot.get("channel_url"),
        "option": snapshot.get("option"),
        "value": snapshot.get("value"),
        "language": snapshot.get("language"),
        "block_id": block_id,
        "blocked_at": resume_state.get("blocked_at"),
        "resume_after": resume_state.get("resume_after"),
        "cooldown_seconds": resume_state.get("cooldown_seconds"),
        "completed_videos": resume_state.get("completed_videos"),
        "total_videos": resume_state.get("total_videos"),
        "remaining_videos": len(remaining_videos),
        "block_count": resume_state.get("block_count"),
        "risk_level": resume_state.get("risk_level"),
        "suggested_max_videos": resume_state.get("suggested_max_videos"),
        "seconds_since_block": seconds_between(now, resume_state.get("blocked_at")),
    }
    append_incident(
        "resume_requested",
        {
            **base_incident_payload,
            "resume_request_at": now.isoformat(),
        },
    )
    if resume_after is not None:
        if resume_after.tzinfo is None:
            resume_after = resume_after.replace(tzinfo=timezone.utc)

        if resume_after > now:
            append_incident(
                "resume_rejected_cooldown",
                {
                    **base_incident_payload,
                    "resume_request_at": now.isoformat(),
                    "remaining_cooldown_seconds": int((resume_after - now).total_seconds()),
                },
            )
            return json_error_response(
                "COOLDOWN_ACTIVE",
                "Recommended cooldown is still active for this session.",
                409,
                retriable=True,
                details={
                    "resumeAfter": resume_after.isoformat(),
                    "cooldownSeconds": resume_state.get("cooldown_seconds"),
                    "remainingVideos": len(remaining_videos),
                    "blockCount": resume_state.get("block_count"),
                    "riskLevel": resume_state.get("risk_level"),
                    "suggestedMaxVideos": resume_state.get("suggested_max_videos"),
                },
            )

    append_incident(
        "resume_started",
        {
            **base_incident_payload,
            "resume_started_at": now.isoformat(),
        },
    )
    start_session_processing(session_id)
    return jsonify(
        {
            "status": "accepted",
            "message": "Resume started.",
            "sessionId": session_id,
            "session_id": session_id,
        }
    ), 202


@app.route("/api/status/<task_id>", methods=["GET"])
def get_status(task_id):
    snapshot = session_store.get_snapshot(task_id)
    if snapshot is None:
        return json_error_response("SESSION_NOT_FOUND", "Session not found.", 404)
    return jsonify(snapshot)


@app.route("/api/progress/<session_id>", methods=["GET"])
def get_progress(session_id):
    snapshot = session_store.get_snapshot(session_id)
    if snapshot is None:
        return json_error_response("SESSION_NOT_FOUND", "Session not found.", 404)

    return Response(
        stream_with_context(stream_session_events(session_id)),
        mimetype="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


@app.route("/api/summarize/progress/<session_id>", methods=["GET"])
def get_summarization_progress(session_id):
    snapshot = session_store.get_snapshot(session_id)
    if snapshot is None:
        return json_error_response("SESSION_NOT_FOUND", "Session not found.", 404)

    return Response(
        stream_with_context(stream_summarization_events(session_id)),
        mimetype="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


@app.route("/api/results/<session_id>", methods=["GET"])
def get_results(session_id):
    snapshot = session_store.get_snapshot(session_id)
    if snapshot is None:
        return json_error_response("SESSION_NOT_FOUND", "Session not found.", 404)
    return jsonify(build_results_manifest(snapshot))


@app.route("/api/preview/<session_id>/<path:filename>", methods=["GET"])
def get_preview(session_id, filename):
    snapshot = session_store.get_snapshot(session_id)
    if snapshot is None:
        return json_error_response("SESSION_NOT_FOUND", "Session not found.", 404)

    output_entry = get_output_entry(snapshot, filename)
    if output_entry is None:
        return json_error_response("OUTPUT_NOT_FOUND", "Requested output was not found for this session.", 404)

    try:
        return jsonify(read_output_preview(output_entry))
    except FileNotFoundError:
        return json_error_response("FILE_NOT_FOUND", "Output file is missing on disk.", 404)


@app.route("/api/download/<session_id>/<path:filename>", methods=["GET"])
def download_output(session_id, filename):
    snapshot = session_store.get_snapshot(session_id)
    if snapshot is None:
        return json_error_response("SESSION_NOT_FOUND", "Session not found.", 404)

    output_entry = get_output_entry(snapshot, filename)
    if output_entry is None:
        return json_error_response("OUTPUT_NOT_FOUND", "Requested output was not found for this session.", 404)

    try:
        return send_file(
            resolve_output_path(output_entry),
            as_attachment=True,
            download_name=output_entry["filename"],
            mimetype="text/plain; charset=utf-8",
        )
    except FileNotFoundError:
        return json_error_response("FILE_NOT_FOUND", "Output file is missing on disk.", 404)


@app.route("/api/download-zip/<session_id>", methods=["POST"])
def download_zip(session_id):
    snapshot = session_store.get_snapshot(session_id)
    if snapshot is None:
        return json_error_response("SESSION_NOT_FOUND", "Session not found.", 404)

    payload = request.get_json(silent=True) or {}
    filenames = payload.get("filenames")
    selected_outputs = resolve_requested_outputs(snapshot, filenames)

    if not selected_outputs:
        return json_error_response("NO_OUTPUTS_SELECTED", "No outputs were selected for ZIP download.", 400)

    try:
        zip_buffer = build_zip_buffer(selected_outputs)
    except FileNotFoundError:
        return json_error_response("FILE_NOT_FOUND", "One or more output files are missing on disk.", 404)

    return send_file(
        zip_buffer,
        as_attachment=True,
        download_name=f"{session_id}-outputs.zip",
        mimetype="application/zip",
    )


if __name__ == "__main__":
    debug = env_flag("FLASK_DEBUG", default=False)
    port = int(os.getenv("PORT", "5000"))
    app.run(debug=debug, use_reloader=False, host="0.0.0.0", port=port)
