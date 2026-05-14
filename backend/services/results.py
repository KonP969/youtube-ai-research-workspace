import os
from io import BytesIO
from zipfile import ZIP_DEFLATED, ZipFile


SUMMARY_OUTPUT_KINDS = {"summary_md", "summary_txt"}
CONSOLIDATED_TRANSCRIPT_FILENAME = "__CONSOLIDATED_TRANSCRIPTIONS.txt"


def get_outputs_by_kind(snapshot, *, kind):
    return [output for output in snapshot.get("outputs", []) if output.get("kind") == kind]


def get_transcript_outputs(snapshot, *, include_consolidated=True):
    outputs = get_outputs_by_kind(snapshot, kind="transcript")
    if include_consolidated:
        return outputs
    return [output for output in outputs if output.get("filename") != CONSOLIDATED_TRANSCRIPT_FILENAME]


def get_summary_outputs(snapshot):
    return [output for output in snapshot.get("outputs", []) if output.get("kind") in SUMMARY_OUTPUT_KINDS]


def resolve_summarization_inputs(snapshot, *, mode, filenames=None):
    if mode not in {"single", "selection", "channel"}:
        raise ValueError("Invalid summarization mode.")

    available_transcripts = get_transcript_outputs(
        snapshot,
        include_consolidated=(mode != "channel"),
    )

    if mode == "channel":
        return available_transcripts

    requested_filenames = list(filenames or [])
    selected = []
    available_by_name = {output["filename"]: output for output in available_transcripts}

    for filename in requested_filenames:
        output_entry = available_by_name.get(filename)
        if output_entry is not None:
            selected.append(output_entry)

    return selected


def build_results_manifest(snapshot):
    transcript_outputs = get_transcript_outputs(snapshot)
    summary_outputs = get_summary_outputs(snapshot)
    summarization = snapshot.get("summarization") or {}
    resume = snapshot.get("resume") or {}
    run_context = snapshot.get("run_context") or {}
    block_history = snapshot.get("block_history") or []
    remaining_videos = resume.get("remaining_videos") or []
    last_block = block_history[-1] if block_history else None

    return {
        "sessionId": snapshot["session_id"],
        "session_id": snapshot["session_id"],
        "status": snapshot["status"],
        "outputDir": snapshot["output_dir"],
        "outputs": snapshot["outputs"],
        "videoErrors": snapshot["video_errors"],
        "error": snapshot.get("error_info"),
        "resume": {
            "can_resume": resume.get("can_resume", False),
            "reason_code": resume.get("reason_code"),
            "message": resume.get("message"),
            "cooldown_seconds": resume.get("cooldown_seconds"),
            "resume_after": resume.get("resume_after"),
            "completed_videos": resume.get("completed_videos", 0),
            "total_videos": resume.get("total_videos", 0),
            "remaining_videos": len(remaining_videos),
            "next_video_title": remaining_videos[0].get("title") if remaining_videos else None,
            "block_count": resume.get("block_count", 0),
            "risk_level": resume.get("risk_level"),
            "suggested_max_videos": resume.get("suggested_max_videos"),
            "warning_message": resume.get("warning_message"),
            "resume_strategy": resume.get("resume_strategy"),
            "original_error_message": resume.get("original_error_message"),
        },
        "runContext": run_context,
        "blockHistoryCount": len(block_history),
        "lastBlock": last_block,
        "summary": {
            "current": snapshot["current"],
            "total": snapshot["total"],
            "outputCount": len(snapshot["outputs"]),
            "videoErrorCount": len(snapshot["video_errors"]),
            "transcriptCount": len(transcript_outputs),
            "summaryCount": len(summary_outputs),
        },
        "summarization": {
            "status": summarization.get("status", "idle"),
            "mode": summarization.get("mode"),
            "completed_outputs": summarization.get("completed_outputs", 0),
            "current_video": summarization.get("current_video", 0),
            "total_videos": summarization.get("total_videos", 0),
            "current_chunk": summarization.get("current_chunk", 0),
            "total_chunks": summarization.get("total_chunks", 0),
            "error": summarization.get("error_info"),
        },
    }


def get_output_entry(snapshot, filename):
    for output in snapshot.get("outputs", []):
        if output["filename"] == filename:
            return output
    return None


def resolve_output_path(output_entry):
    path = os.path.abspath(output_entry["path"])
    if not os.path.isfile(path):
        raise FileNotFoundError(output_entry["filename"])
    return path


def read_output_preview(output_entry):
    path = resolve_output_path(output_entry)
    with open(path, "r", encoding="utf-8") as handle:
        content = handle.read()
    return {
        "filename": output_entry["filename"],
        "title": output_entry["title"],
        "kind": output_entry["kind"],
        "content": content,
    }


def resolve_requested_outputs(snapshot, filenames=None):
    outputs = snapshot.get("outputs", [])
    if not filenames:
        return outputs

    selected = []
    for filename in filenames:
        output_entry = get_output_entry(snapshot, filename)
        if output_entry is not None:
            selected.append(output_entry)
    return selected


def build_zip_buffer(output_entries):
    buffer = BytesIO()
    with ZipFile(buffer, "w", ZIP_DEFLATED) as zip_file:
        for output_entry in output_entries:
            zip_file.write(resolve_output_path(output_entry), arcname=output_entry["filename"])
    buffer.seek(0)
    return buffer
