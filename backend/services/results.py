import os
from io import BytesIO
from zipfile import ZIP_DEFLATED, ZipFile


def build_results_manifest(snapshot):
    return {
        "sessionId": snapshot["session_id"],
        "session_id": snapshot["session_id"],
        "status": snapshot["status"],
        "outputDir": snapshot["output_dir"],
        "outputs": snapshot["outputs"],
        "videoErrors": snapshot["video_errors"],
        "error": snapshot.get("error_info"),
        "summary": {
            "current": snapshot["current"],
            "total": snapshot["total"],
            "outputCount": len(snapshot["outputs"]),
            "videoErrorCount": len(snapshot["video_errors"]),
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
