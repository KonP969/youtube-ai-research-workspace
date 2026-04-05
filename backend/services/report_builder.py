from __future__ import annotations

import re
from datetime import datetime, timezone

from backend.services.summarizer import AggregateSummary, VideoSummary
from backend.utils.validators import sanitize_filename


def _utc_timestamp(now_fn=None) -> str:
    now_fn = now_fn or (lambda: datetime.now(timezone.utc))
    return now_fn().strftime("%Y%m%d_%H%M%S")


def build_summary_filename(*, mode: str, extension: str, now_fn=None) -> str:
    normalized_extension = extension.lstrip(".").lower()
    if normalized_extension not in {"md", "txt"}:
        raise ValueError("Summary extension must be `md` or `txt`.")

    return f"summary_{sanitize_filename(mode)}_{_utc_timestamp(now_fn=now_fn)}.{normalized_extension}"


def build_video_summary_markdown(summary: VideoSummary) -> str:
    lines = [
        f"# {summary.title}",
        "",
        "## Metadata",
    ]

    if summary.publish_date:
        lines.append(f"- Publish date: {summary.publish_date}")
    if summary.duration_text:
        lines.append(f"- Duration: {summary.duration_text}")
    lines.append(f"- Source file: {summary.filename}")
    lines.extend(
        [
            "",
            "## Key Topics",
            *(f"- {item}" for item in (summary.key_topics or ["No key topics extracted."])),
            "",
            "## Main Insights",
            *(f"- {item}" for item in (summary.main_insights or ["No main insights extracted."])),
            "",
            "## Notable Quotes",
            *(f"- {item}" for item in (summary.notable_quotes or ["No notable quotes extracted."])),
            "",
            "## Summary",
            summary.overview,
            "",
            "## Tags",
            ", ".join(summary.tags) if summary.tags else "No tags extracted.",
        ]
    )
    return "\n".join(lines).strip() + "\n"


def build_aggregate_summary_markdown(summary: AggregateSummary) -> str:
    lines = [
        f"# {summary.title}",
        "",
        "## Executive Summary",
    ]

    for paragraph in summary.executive_summary or ["No executive summary generated."]:
        lines.extend([paragraph, ""])

    lines.extend(
        [
            "## Topic Frequency",
            *(f"- {item}" for item in (summary.topic_frequency or ["No topic frequency analysis generated."])),
            "",
            "## Content Evolution",
            *(f"- {item}" for item in (summary.content_evolution or ["No content evolution notes generated."])),
            "",
            "## Key Recurring Insights",
            *(f"- {item}" for item in (summary.key_recurring_insights or ["No recurring insights generated."])),
            "",
            "## Video Index",
        ]
    )

    if summary.video_index:
        for entry in summary.video_index:
            if entry.date:
                lines.append(f"- {entry.title} ({entry.date}): {entry.one_liner}")
            else:
                lines.append(f"- {entry.title}: {entry.one_liner}")
    else:
        lines.append("- No video index generated.")

    return "\n".join(lines).strip() + "\n"


def markdown_to_plain_text(markdown: str) -> str:
    text = markdown.replace("\r\n", "\n")
    text = re.sub(r"^[ \t]*#{1,6}[ \t]*", "", text, flags=re.MULTILINE)
    text = text.replace("**", "")
    text = text.replace("__", "")
    text = re.sub(r"^[ \t]*[-*][ \t]+", "", text, flags=re.MULTILINE)
    text = re.sub(r"`([^`]*)`", r"\1", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip() + "\n"
