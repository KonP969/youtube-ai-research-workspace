from __future__ import annotations

import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import app as app_module
from backend.state.session_store import session_store


def write_text_file(path: Path, title: str, body_lines: list[str]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    content = "\n".join([f"Title: {title}", "", *body_lines, "", "----------------------------------------------------------"])
    path.write_text(content, encoding="utf-8")
    return path


def build_demo_sessions(repo_root: Path):
    demo_root = repo_root / ".demo-temp"
    output_root = demo_root / "outputs"
    output_root.mkdir(parents=True, exist_ok=True)
    session_store.clear()

    running_session = session_store.create(
        channel_url="https://www.youtube.com/@cspenn",
        option="videos",
        value=6,
        consolidate=False,
        language="en",
    )
    session_store.mark_running(running_session.session_id, total=6, message="Processing started")
    session_store.record_progress(
        running_session.session_id,
        status="downloading",
        current=1,
        total=6,
        video_title="AI Marketing Workflow Audit",
        message="Queued 6 video(s) for processing.",
    )
    session_store.record_progress(
        running_session.session_id,
        status="processing",
        current=2,
        total=6,
        video_title="Prompt Engineering for Marketers",
        message="Processed 2/6 transcript(s).",
    )

    results_dir = output_root / "results-session"
    first_output = write_text_file(
        results_dir / "AI-Content-Teardown.en.txt",
        "AI Content Teardown",
        [
            "This transcript walks through a practical content teardown workflow.",
            "Step one is collecting transcripts for repeatable topic extraction.",
            "Step two is clustering repeating hooks, CTAs, and content angles.",
        ],
    )
    second_output = write_text_file(
        results_dir / "Prompt-Engineering-for-Marketers.en.txt",
        "Prompt Engineering for Marketers",
        [
            "Use transcripts as structured raw material for hooks, outlines, and offer angles.",
            "A good prompt should preserve the original voice while compressing repetition.",
            "Marketers can use transcript fragments to build reusable content frameworks.",
        ],
    )
    consolidated_output = write_text_file(
        results_dir / "__CONSOLIDATED_TRANSCRIPTIONS.txt",
        "Consolidated transcript",
        [
            "Transcript A",
            "Transcript B",
            "Transcript C",
        ],
    )

    results_session = session_store.create(
        channel_url="https://www.youtube.com/@CoinBureau",
        option="months",
        value=3,
        consolidate=True,
        language="en",
    )
    session_store.mark_running(results_session.session_id, total=4, message="Processing started")
    session_store.record_progress(
        results_session.session_id,
        status="processing",
        current=2,
        total=4,
        video_title="Bitcoin Cycle Analysis",
        message="Processed 2/4 transcript(s).",
    )
    session_store.add_output(
        results_session.session_id,
        filename=first_output.name,
        path=str(first_output),
        title="AI Content Teardown",
        kind="transcript",
    )
    session_store.add_output(
        results_session.session_id,
        filename=second_output.name,
        path=str(second_output),
        title="Prompt Engineering for Marketers",
        kind="transcript",
    )
    session_store.add_output(
        results_session.session_id,
        filename=consolidated_output.name,
        path=str(consolidated_output),
        title="Consolidated transcript",
        kind="consolidated",
    )
    session_store.add_video_error(
        results_session.session_id,
        code="NO_SUBTITLES",
        title="Behind the Scenes Strategy Session",
        message="No subtitles were available for this video.",
        retriable=False,
        url="https://www.youtube.com/watch?v=demo-no-subs",
    )
    session_store.mark_done(
        results_session.session_id,
        output_dir=str(results_dir),
        message="Saved 3 transcript(s) from 4 video(s).",
    )

    failed_session = session_store.create(
        channel_url="https://www.youtube.com/@DemoFailureCase",
        option="videos",
        value=3,
        consolidate=False,
        language="en",
    )
    session_store.mark_running(failed_session.session_id, total=3, message="Processing started")
    session_store.add_video_error(
        failed_session.session_id,
        code="NO_SUBTITLES",
        title="Video Without Captions",
        message="The selected video does not expose subtitles.",
        retriable=False,
        url="https://www.youtube.com/watch?v=demo-failed-1",
    )
    session_store.add_video_error(
        failed_session.session_id,
        code="TIMEOUT",
        title="Large Channel Upload",
        message="Timeout while fetching video URLs.",
        retriable=True,
        url="https://www.youtube.com/watch?v=demo-failed-2",
    )
    session_store.mark_failed(
        failed_session.session_id,
        message="No transcripts were downloaded for the selected videos.",
        code="NO_TRANSCRIPTS",
        retriable=False,
    )

    session_map = {
        "running": running_session.session_id,
        "results": results_session.session_id,
        "failed": failed_session.session_id,
        "previewFilename": first_output.name,
    }
    (demo_root / "session-ids.json").write_text(json.dumps(session_map, indent=2), encoding="utf-8")
    return session_map


if __name__ == "__main__":
    build_demo_sessions(REPO_ROOT)
    app_module.app.run(debug=False, use_reloader=False, host="127.0.0.1", port=5000)
