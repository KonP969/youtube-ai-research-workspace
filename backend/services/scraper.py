from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from youtube_transcript_api import YouTubeTranscriptApi

from backend.services.consolidator import consolidate_txt_files
from backend.utils.errors import classify_exception
from backend.utils.file_manager import cleanup_directories
from backend.utils.validators import (
    extract_channel_name,
    extract_video_id,
    normalize_channel_videos_url,
    sanitize_filename,
    select_video_filters,
)

DEFAULT_MONTHS_PLAYLIST_SCAN_LIMIT = 60
DEFAULT_YT_DLP_SLEEP_REQUESTS_SECONDS = 0.75
DEFAULT_INTER_VIDEO_DELAY_SECONDS = 1.25
DEFAULT_REQUEST_BLOCKED_COOLDOWN_SECONDS = 1800
TRANSCRIPTIONS_ROOT_DIR = "transcriptions"
REQUEST_BLOCKED_COOLDOWN_SCHEDULE_SECONDS = (1800, 7200, 28800, 86400)


class ProcessingCancelled(Exception):
    pass


@dataclass
class ProcessingResult:
    output_dir: str
    saved_transcripts: int
    total_videos: int
    outputs: list[dict] = field(default_factory=list)
    video_errors: list[dict] = field(default_factory=list)
    message: str | None = None
    resume_checkpoint: dict | None = None


def _read_float_env(name, default):
    try:
        return max(0.0, float(os.getenv(name, str(default))))
    except (TypeError, ValueError):
        return float(default)


def _read_int_env(name, default):
    try:
        return max(1, int(os.getenv(name, str(default))))
    except (TypeError, ValueError):
        return int(default)


def _read_non_negative_int_env(name, default):
    try:
        return max(0, int(os.getenv(name, str(default))))
    except (TypeError, ValueError):
        return int(default)


def _format_duration_label(total_seconds):
    if total_seconds < 60:
        return f"{total_seconds} second(s)"

    minutes, seconds = divmod(total_seconds, 60)
    if seconds == 0:
        return f"{minutes} minute(s)"

    return f"{minutes} minute(s) {seconds} second(s)"


def _estimate_resume_cooldown(
    *,
    prior_block_history,
    completed_videos,
    total_videos,
    remaining_videos,
    preserve_existing_outputs,
    configured_cooldown_seconds,
):
    block_count = len(prior_block_history) + 1
    cooldown_seconds = REQUEST_BLOCKED_COOLDOWN_SCHEDULE_SECONDS[
        min(block_count - 1, len(REQUEST_BLOCKED_COOLDOWN_SCHEDULE_SECONDS) - 1)
    ]
    cooldown_seconds = max(cooldown_seconds, configured_cooldown_seconds)

    if completed_videos <= 1:
        cooldown_seconds = max(cooldown_seconds, 7200)
    elif completed_videos <= 3:
        cooldown_seconds = max(cooldown_seconds, 3600)

    if total_videos >= 20 or remaining_videos >= 12:
        cooldown_seconds = max(cooldown_seconds, 7200)

    if preserve_existing_outputs:
        cooldown_seconds = max(cooldown_seconds, 7200)
        if prior_block_history:
            previous_completed = prior_block_history[-1].get("completed_videos", 0)
            if completed_videos <= previous_completed + 1:
                cooldown_seconds = max(cooldown_seconds, 28800)

    return cooldown_seconds, block_count


def _estimate_request_block_risk(*, completed_videos, total_videos, block_count):
    if block_count >= 3 or completed_videos <= 1:
        return "critical"
    if block_count >= 2 or completed_videos <= 3 or total_videos >= 20:
        return "high"
    if completed_videos <= 8 or total_videos >= 10:
        return "medium"
    return "low"


def _estimate_suggested_max_videos(*, completed_videos, total_videos, risk_level):
    if risk_level == "critical":
        return 3
    if risk_level == "high":
        return 5 if completed_videos <= 3 else min(8, max(4, completed_videos))
    if risk_level == "medium":
        return min(12, max(6, completed_videos))
    return min(15, max(8, min(total_videos, completed_videos + 3)))


def _build_request_block_checkpoint(
    *,
    blocked_at,
    completed_videos,
    total_videos,
    remaining_videos,
    prior_block_history,
    preserve_existing_outputs,
    configured_cooldown_seconds,
    current_video_title,
    original_error_message,
):
    cooldown_seconds, block_count = _estimate_resume_cooldown(
        prior_block_history=prior_block_history,
        completed_videos=completed_videos,
        total_videos=total_videos,
        remaining_videos=len(remaining_videos),
        preserve_existing_outputs=preserve_existing_outputs,
        configured_cooldown_seconds=configured_cooldown_seconds,
    )
    risk_level = _estimate_request_block_risk(
        completed_videos=completed_videos,
        total_videos=total_videos,
        block_count=block_count,
    )
    suggested_max_videos = _estimate_suggested_max_videos(
        completed_videos=completed_videos,
        total_videos=total_videos,
        risk_level=risk_level,
    )
    resume_after = blocked_at + timedelta(seconds=cooldown_seconds)
    warning_message = (
        "This cooldown is a heuristic estimate. YouTube does not expose the actual unblock time."
    )

    if risk_level == "critical":
        warning_message = (
            f"{warning_message} The IP looks heavily throttled. "
            f"Keep the next retry to about {suggested_max_videos} video(s) or switch network/proxy."
        )
    elif risk_level == "high":
        warning_message = (
            f"{warning_message} Reduce the next retry to roughly {suggested_max_videos} video(s) "
            "or a narrower date range."
        )
    else:
        warning_message = (
            f"{warning_message} To lower the risk, keep the next retry near {suggested_max_videos} video(s)."
        )

    if preserve_existing_outputs:
        message = (
            f"YouTube blocked transcript requests again after {completed_videos}/{total_videos} video(s). "
            f"Wait about {_format_duration_label(cooldown_seconds)} before retrying. "
            f"Resume will keep the {completed_videos} transcript(s) already saved and probe the next pending video first."
        )
    else:
        message = (
            f"YouTube blocked transcript requests after {completed_videos}/{total_videos} video(s). "
            f"Wait about {_format_duration_label(cooldown_seconds)} and then resume from {current_video_title}. "
            f"The next retry should target about {suggested_max_videos} video(s)."
        )

    return {
        "reason_code": "REQUEST_BLOCKED",
        "message": message,
        "warning_message": warning_message,
        "cooldown_seconds": cooldown_seconds,
        "resume_after": resume_after.isoformat(),
        "blocked_at": blocked_at.isoformat(),
        "total_videos": total_videos,
        "completed_videos": completed_videos,
        "remaining_videos": remaining_videos,
        "block_count": block_count,
        "risk_level": risk_level,
        "suggested_max_videos": suggested_max_videos,
        "resume_strategy": "probe_then_continue",
        "original_error_message": original_error_message,
    }


def _parse_upload_date(raw_value):
    cleaned = (raw_value or "").strip()
    if not cleaned or cleaned.upper() == "NA":
        return None

    try:
        return datetime.strptime(cleaned, "%Y%m%d").date()
    except ValueError:
        return None


def _resolve_local_yt_dlp_executable(python_executable):
    if not python_executable:
        return None

    scripts_dir = os.path.dirname(os.path.abspath(python_executable))
    candidates = ("yt-dlp.exe", "yt-dlp")

    for candidate_name in candidates:
        candidate = os.path.join(scripts_dir, candidate_name)
        if os.path.isfile(candidate):
            return candidate

    return None


def build_transcriptions_output_dir(channel_name):
    return os.path.join(TRANSCRIPTIONS_ROOT_DIR, f"@{channel_name}_transcriptions_txt")


def _run_yt_dlp_command(
    command,
    *,
    run_fn,
    popen_factory=None,
    timeout=60,
    cancel_check_fn=None,
    sleep_fn=None,
):
    if cancel_check_fn is None or popen_factory is None:
        return run_fn(
            command,
            capture_output=True,
            text=True,
            timeout=timeout,
        )

    sleep_fn = sleep_fn or time.sleep
    process = popen_factory(
        command,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    start_time = time.monotonic()

    try:
        while process.poll() is None:
            if cancel_check_fn():
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                raise ProcessingCancelled("Processing was stopped by the user.")

            if time.monotonic() - start_time > timeout:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                raise subprocess.TimeoutExpired(command, timeout)

            sleep_fn(0.25)

        stdout, stderr = process.communicate()
        return subprocess.CompletedProcess(command, process.returncode, stdout, stderr)
    finally:
        if process.poll() is None:
            process.kill()


def _throttled_sleep(seconds, *, sleep_fn=None, cancel_check_fn=None):
    sleep_fn = sleep_fn or time.sleep
    remaining = max(0.0, seconds)

    while remaining > 0:
        if cancel_check_fn and cancel_check_fn():
            raise ProcessingCancelled("Processing was stopped by the user.")

        chunk = min(0.25, remaining)
        sleep_fn(chunk)
        remaining -= chunk


def yt_dlp_command(*args, executable=None, which_fn=None, python_executable=None):
    """Prefer the yt-dlp executable from PATH and fall back to the active interpreter."""
    which_fn = which_fn or shutil.which
    python_executable = python_executable or sys.executable
    resolved_executable = executable or os.getenv("YT_DLP_BIN") or _resolve_local_yt_dlp_executable(python_executable)
    if not resolved_executable:
        resolved_executable = which_fn("yt-dlp")
    if resolved_executable:
        return [resolved_executable, *args]
    return [python_executable, "-m", "yt_dlp", *args]


def get_channel_videos(
    channel_url,
    months=None,
    num_videos=None,
    run_fn=None,
    command_builder=None,
    now_fn=None,
    popen_factory=None,
    cancel_check_fn=None,
    sleep_fn=None,
    sleep_requests_seconds=None,
    max_months_playlist_scan=None,
):
    """Fetch channel video metadata needed for transcript downloads."""
    run_fn = run_fn or subprocess.run
    command_builder = command_builder or yt_dlp_command
    now_fn = now_fn or datetime.now
    sleep_requests_seconds = (
        _read_float_env("YT_DLP_SLEEP_REQUESTS_SECONDS", DEFAULT_YT_DLP_SLEEP_REQUESTS_SECONDS)
        if sleep_requests_seconds is None
        else max(0.0, sleep_requests_seconds)
    )
    max_months_playlist_scan = (
        _read_int_env("YT_MONTHS_MAX_VIDEOS", DEFAULT_MONTHS_PLAYLIST_SCAN_LIMIT)
        if max_months_playlist_scan is None
        else max(1, max_months_playlist_scan)
    )

    if months is not None and months <= 0:
        raise ValueError("Months filter must be greater than zero.")
    if num_videos is not None and num_videos <= 0:
        raise ValueError("Number of videos must be greater than zero.")

    try:
        list_url = normalize_channel_videos_url(channel_url)
        print(f"Starting yt-dlp with URL: {list_url}")
        months_cutoff = (now_fn() - timedelta(days=30 * months)).date() if months else None
        print_template = "%(upload_date)s\t%(id)s\t%(title)s" if months else "%(id)s\t%(title)s"

        command = [
            *command_builder(
                "--flat-playlist",
                "--extractor-args",
                "youtubetab:approximate_date",
                "--print",
                print_template,
                "--compat-options",
                "no-certifi",
                "--no-warnings",
            ),
        ]

        if sleep_requests_seconds > 0:
            command.extend(["--sleep-requests", str(sleep_requests_seconds)])

        if num_videos:
            command.extend(["--playlist-end", str(num_videos)])

        if months:
            command.extend(["--playlist-end", str(max_months_playlist_scan)])

        command.append(list_url)
        print(f"Executing command: {' '.join(command)}")

        result = _run_yt_dlp_command(
            command,
            run_fn=run_fn,
            popen_factory=popen_factory,
            timeout=60,
            cancel_check_fn=cancel_check_fn,
            sleep_fn=sleep_fn,
        )

        if result.returncode != 0:
            print("Error output:", result.stderr)
            raise Exception(f"yt-dlp failed with return code {result.returncode}")

        videos = []
        for line in result.stdout.splitlines():
            if not line.strip():
                continue

            if months:
                parts = line.split("\t", 2)
                if len(parts) < 2:
                    continue

                upload_date = _parse_upload_date(parts[0])
                if upload_date is None or upload_date < months_cutoff:
                    continue

                video_id = parts[1].strip()
                title = parts[2].strip() if len(parts) > 2 else video_id
            else:
                parts = line.split("\t", 1)
                video_id = parts[0].strip()
                title = parts[1].strip() if len(parts) > 1 else video_id

            if not video_id:
                continue

            videos.append(
                {
                    "id": video_id,
                    "title": title or video_id,
                    "url": f"https://www.youtube.com/watch?v={video_id}",
                }
            )

        if num_videos:
            videos = videos[:num_videos]

        if not videos:
            if months:
                raise Exception("No videos found for the selected time range.")
            raise Exception("No videos found")

        print(f"Retrieved {len(videos)} videos")
        print("First few URLs:", [video["url"] for video in videos[:2]])
        return videos

    except ProcessingCancelled:
        raise
    except subprocess.TimeoutExpired:
        print("Command timed out after 60 seconds")
        print("Try reducing the number of requested videos or using a different channel")
        raise Exception("Timeout while fetching video URLs")
    except Exception as error:
        print(f"Error in get_channel_videos: {str(error)}")
        raise


def get_video_urls(channel_url, months=None, num_videos=None, **kwargs):
    """Backward-compatible helper returning only video URLs."""
    videos = get_channel_videos(channel_url, months=months, num_videos=num_videos, **kwargs)
    return [video["url"] for video in videos]


def download_transcript_txt(video, output_dir, language="en", transcript_api=None, transcript_api_factory=None):
    """Download a transcript directly to a cleaned TXT file."""
    if not os.path.exists(output_dir):
        os.makedirs(output_dir)

    transcript_api_factory = transcript_api_factory or YouTubeTranscriptApi
    transcript_api = transcript_api or transcript_api_factory()
    language_preferences = [language]
    if language != "en":
        language_preferences.append("en")

    video_id = video.get("id") or extract_video_id(video.get("url", ""))
    if not video_id:
        raise ValueError("Missing video ID")

    transcript = transcript_api.fetch(video_id, languages=language_preferences)
    filename = f"{sanitize_filename(video['title'])}.{transcript.language_code}.txt"
    output_path = os.path.join(output_dir, filename)

    text_lines = [f"Title: {video['title']}\n"]
    previous_line = None

    for snippet in transcript:
        cleaned_line = " ".join(snippet.text.split())
        if cleaned_line and cleaned_line != previous_line:
            text_lines.append(cleaned_line)
        previous_line = cleaned_line

    text_lines.append("\n----------------------------------------------------------\n")

    with open(output_path, "w", encoding="utf-8") as txt_file:
        txt_file.write("\n".join(text_lines))

    return output_path


def download_vtt_files(video_urls, output_dir, language="en", run_fn=None, command_builder=None):
    """Legacy VTT download helper kept for standalone scripts."""
    run_fn = run_fn or subprocess.run
    command_builder = command_builder or yt_dlp_command

    if not os.path.exists(output_dir):
        os.makedirs(output_dir)

    supported_languages = {
        "en": "English",
        "es": "Spanish",
        "fr": "French",
        "de": "German",
        "pl": "Polish",
        "it": "Italian",
    }

    if language not in supported_languages:
        raise ValueError(
            f"Unsupported language code. Supported languages: {', '.join(supported_languages.keys())}"
        )

    for url in video_urls:
        try:
            command = command_builder(
                "--write-auto-sub",
                "--skip-download",
                f"--sub-lang={language}",
                "--convert-subs=vtt",
                f"--output={output_dir}/%(title)s.%(ext)s",
                url,
            )
            result = run_fn(command, capture_output=True, text=True)

            if result.returncode != 0:
                print(f"Error downloading subtitles for {url}: {result.stderr}")

        except Exception as error:
            print(f"Failed to process {url}: {str(error)}")
            continue


def process_channel_transcripts(
    channel_url,
    option,
    value,
    language="en",
    consolidate=False,
    get_channel_videos_fn=None,
    download_transcript_txt_fn=None,
    consolidate_txt_files_fn=None,
    cleanup_directories_fn=None,
    transcript_api_factory=None,
):
    result = process_channel_transcripts_detailed(
        channel_url=channel_url,
        option=option,
        value=value,
        language=language,
        consolidate=consolidate,
        get_channel_videos_fn=get_channel_videos_fn,
        download_transcript_txt_fn=download_transcript_txt_fn,
        consolidate_txt_files_fn=consolidate_txt_files_fn,
        cleanup_directories_fn=cleanup_directories_fn,
        transcript_api_factory=transcript_api_factory,
    )
    return result.output_dir, result.saved_transcripts, result.total_videos


def process_channel_transcripts_detailed(
    channel_url,
    option,
    value,
    language="en",
    consolidate=False,
    get_channel_videos_fn=None,
    download_transcript_txt_fn=None,
    consolidate_txt_files_fn=None,
    cleanup_directories_fn=None,
    transcript_api_factory=None,
    progress_callback=None,
    output_callback=None,
    video_error_callback=None,
    cancel_check_fn=None,
    sleep_fn=None,
    inter_video_delay_seconds=None,
    seed_videos=None,
    preserve_existing_outputs=False,
    progress_offset=0,
    progress_total=None,
    request_blocked_cooldown_seconds=None,
    prior_block_history=None,
    now_fn=None,
):
    get_channel_videos_fn = get_channel_videos_fn or get_channel_videos
    download_transcript_txt_fn = download_transcript_txt_fn or download_transcript_txt
    consolidate_txt_files_fn = consolidate_txt_files_fn or consolidate_txt_files
    cleanup_directories_fn = cleanup_directories_fn or cleanup_directories
    transcript_api_factory = transcript_api_factory or YouTubeTranscriptApi
    prior_block_history = list(prior_block_history or [])
    sleep_fn = sleep_fn or time.sleep
    now_fn = now_fn or (lambda: datetime.now(timezone.utc))
    inter_video_delay_seconds = (
        _read_float_env("YT_TRANSCRIPT_FETCH_DELAY_SECONDS", DEFAULT_INTER_VIDEO_DELAY_SECONDS)
        if inter_video_delay_seconds is None
        else max(0.0, inter_video_delay_seconds)
    )
    request_blocked_cooldown_seconds = (
        _read_non_negative_int_env(
            "YT_REQUEST_BLOCKED_COOLDOWN_SECONDS",
            DEFAULT_REQUEST_BLOCKED_COOLDOWN_SECONDS,
        )
        if request_blocked_cooldown_seconds is None
        else max(0, int(request_blocked_cooldown_seconds))
    )

    channel_name = extract_channel_name(channel_url)
    if not channel_name:
        raise Exception("Invalid channel URL format. Use https://www.youtube.com/@ChannelName")

    output_dir = build_transcriptions_output_dir(channel_name)
    vtt_dir = TRANSCRIPTIONS_ROOT_DIR
    txt_dir = output_dir

    print("Created directories:")
    print(f"- Output dir: {output_dir}")
    print(f"- VTT dir: {vtt_dir}")

    os.makedirs(vtt_dir, exist_ok=True)
    if preserve_existing_outputs:
        os.makedirs(txt_dir, exist_ok=True)
    else:
        cleanup_directories_fn(txt_dir)

    filters = select_video_filters(option, value)

    if seed_videos is None:
        print("Fetching channel videos...")
        if cancel_check_fn and cancel_check_fn():
            raise ProcessingCancelled("Processing was stopped by the user.")

        videos = get_channel_videos_fn(
            channel_url,
            cancel_check_fn=cancel_check_fn,
            sleep_fn=sleep_fn,
            **filters,
        )
    else:
        videos = list(seed_videos)
        print(f"Resuming with {len(videos)} remaining video(s)")

    print("Downloading transcripts...")
    transcript_api = transcript_api_factory()
    saved_transcripts = 0
    batch_total = len(videos)
    total_videos = progress_total if progress_total is not None else batch_total
    outputs = []
    video_errors = []
    completion_message = None
    resume_checkpoint = None

    if progress_callback:
        progress_callback(
            status="downloading",
            current=progress_offset,
            total=total_videos,
            message=(
                f"Resuming with {batch_total} remaining video(s). "
                "Previously saved transcripts stay on disk and the next pending video is tested first."
                if preserve_existing_outputs
                else f"Queued {total_videos} video(s) for processing."
            ),
        )

    for idx, video in enumerate(videos, 1):
        absolute_index = progress_offset + idx
        if cancel_check_fn and cancel_check_fn():
            raise ProcessingCancelled("Processing was stopped by the user.")

        if idx > 1 and inter_video_delay_seconds > 0:
            _throttled_sleep(
                inter_video_delay_seconds,
                sleep_fn=sleep_fn,
                cancel_check_fn=cancel_check_fn,
            )

        print(f"Downloading transcript {idx} of {total_videos}")
        try:
            output_path = download_transcript_txt_fn(video, txt_dir, language=language, transcript_api=transcript_api)
            saved_transcripts += 1
            output = {
                "filename": os.path.basename(output_path),
                "path": output_path,
                "title": video["title"],
                "kind": "transcript",
                "status": "ready",
                "source_id": video.get("id") or extract_video_id(video.get("url", "")),
            }
            outputs.append(output)

            if output_callback:
                output_callback(output)

            if progress_callback:
                progress_callback(
                    status="processing",
                    current=absolute_index,
                    total=total_videos,
                    video_title=video["title"],
                    message=f"Processed {absolute_index}/{total_videos} transcript(s).",
                )
                if preserve_existing_outputs and idx == 1 and batch_total > 1:
                    progress_callback(
                        status="running",
                        current=absolute_index,
                        total=total_videos,
                        video_title=video["title"],
                        message=(
                            f"Resume probe succeeded on {video['title']}. "
                            "Continuing with the remaining pending videos without re-scraping the saved ones."
                        ),
                    )
        except Exception as error:
            print(f"Error processing {video['url']}: {str(error)}")
            video_error = classify_exception(
                error,
                scope="video",
                title=video["title"],
                url=video.get("url"),
            )

            if video_error["code"] == "REQUEST_BLOCKED":
                blocked_at = now_fn()
                if blocked_at.tzinfo is None:
                    blocked_at = blocked_at.replace(tzinfo=timezone.utc)
                resume_checkpoint = _build_request_block_checkpoint(
                    blocked_at=blocked_at,
                    completed_videos=absolute_index - 1,
                    total_videos=total_videos,
                    remaining_videos=videos[idx - 1 :],
                    prior_block_history=prior_block_history,
                    preserve_existing_outputs=preserve_existing_outputs,
                    configured_cooldown_seconds=request_blocked_cooldown_seconds,
                    current_video_title=video["title"],
                    original_error_message=video_error.get("details", {}).get("originalMessage")
                    or str(error),
                )
                completion_message = resume_checkpoint["message"]
                if progress_callback:
                    progress_callback(
                        status="error",
                        current=absolute_index - 1,
                        total=total_videos,
                        video_title=video["title"],
                        message=completion_message,
                    )
                break

            video_errors.append(video_error)

            if video_error_callback:
                video_error_callback(video_error)

            if progress_callback:
                progress_callback(
                    status="error",
                    current=absolute_index,
                    total=total_videos,
                    video_title=video["title"],
                    message=video_error["message"],
                )

    if saved_transcripts == 0 and resume_checkpoint is None:
        raise Exception("No transcripts were downloaded for the selected videos.")

    if cancel_check_fn and cancel_check_fn():
        raise ProcessingCancelled("Processing was stopped by the user.")

    if consolidate and resume_checkpoint is None:
        print("Consolidating files...")
        consolidated_file = "__CONSOLIDATED_TRANSCRIPTIONS.txt"
        consolidated_file_path = os.path.join(txt_dir, consolidated_file)
        consolidate_txt_files_fn(txt_dir, consolidated_file_path)
        output = {
            "filename": consolidated_file,
            "path": consolidated_file_path,
            "title": "Consolidated transcript",
            "kind": "consolidated",
            "status": "ready",
        }
        outputs.append(output)
        if output_callback:
            output_callback(output)

    return ProcessingResult(
        output_dir=output_dir,
        saved_transcripts=saved_transcripts,
        total_videos=total_videos,
        outputs=outputs,
        video_errors=video_errors,
        message=completion_message,
        resume_checkpoint=resume_checkpoint,
    )
