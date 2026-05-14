from __future__ import annotations

import argparse
import os
import statistics
import sys
from collections import defaultdict

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from backend.services.incident_log import read_incidents, resolve_incident_log_path


def _format_seconds(total_seconds: int | None) -> str:
    if total_seconds is None:
        return "-"
    if total_seconds < 60:
        return f"{total_seconds}s"
    if total_seconds < 3600:
        return f"{total_seconds / 60:.1f}m"
    if total_seconds < 86400:
        return f"{total_seconds / 3600:.2f}h"
    return f"{total_seconds / 86400:.2f}d"


def _safe_median(values: list[float]) -> str:
    if not values:
        return "-"
    return f"{statistics.median(values):.2f}"


def _safe_mean(values: list[float]) -> str:
    if not values:
        return "-"
    return f"{statistics.mean(values):.2f}"


def _print_table(rows: list[dict[str, str]]) -> None:
    if not rows:
        print("No block cases found.")
        return

    columns = list(rows[0].keys())
    widths = {
        column: max(len(column), *(len(str(row[column])) for row in rows))
        for column in columns
    }
    header = " | ".join(column.ljust(widths[column]) for column in columns)
    divider = "-+-".join("-" * widths[column] for column in columns)
    print(header)
    print(divider)
    for row in rows:
        print(" | ".join(str(row[column]).ljust(widths[column]) for column in columns))


def build_case_rows(incidents: list[dict], *, channel_filter: str | None = None) -> list[dict[str, str]]:
    by_block_id: dict[str, list[dict]] = defaultdict(list)
    block_events: list[dict] = []

    for incident in incidents:
        channel_url = incident.get("channel_url") or ""
        if channel_filter and channel_filter.lower() not in channel_url.lower():
            continue

        block_id = incident.get("block_id")
        if block_id:
            by_block_id[block_id].append(incident)
        if incident.get("event_type") == "request_blocked":
            block_events.append(incident)

    rows: list[dict[str, str]] = []
    for block in sorted(block_events, key=lambda item: item.get("blocked_at") or item.get("recorded_at") or ""):
        related = sorted(
            by_block_id.get(block.get("block_id"), []),
            key=lambda item: item.get("recorded_at") or "",
        )
        first_success = next((item for item in related if item.get("event_type") == "resume_succeeded"), None)
        first_reblock = next((item for item in related if item.get("event_type") == "resume_blocked_again"), None)
        outcome = "-"
        retry_wait = None
        retry_gain = "-"

        if first_success is not None:
            outcome = "resume_succeeded"
            retry_wait = first_success.get("seconds_since_block")
            retry_gain = str(first_success.get("newly_completed_videos", "-"))
        elif first_reblock is not None:
            outcome = "blocked_again"
            retry_wait = first_reblock.get("seconds_since_prior_block")
            retry_gain = str(first_reblock.get("newly_completed_videos_before_reblock", "-"))

        rows.append(
            {
                "blocked_at": block.get("blocked_at", "-"),
                "channel": (block.get("channel_url") or "-").replace("https://www.youtube.com/", ""),
                "session_id": block.get("session_id", "-"),
                "videos_before_block": f"{block.get('completed_videos', '-')} / {block.get('total_videos', '-')}",
                "is_resume_run": str(bool(block.get("is_resume_run"))),
                "block_count": str(block.get("block_count", "-")),
                "suggested_max": str(block.get("suggested_max_videos", "-")),
                "cooldown": _format_seconds(block.get("cooldown_seconds")),
                "retry_wait": _format_seconds(retry_wait),
                "retry_outcome": outcome,
                "videos_after_retry": retry_gain,
            }
        )

    return rows


def print_summary(incidents: list[dict], *, channel_filter: str | None = None) -> None:
    block_events = [
        incident
        for incident in incidents
        if incident.get("event_type") == "request_blocked"
        and (not channel_filter or channel_filter.lower() in (incident.get("channel_url") or "").lower())
    ]
    successful_resumes = [
        incident
        for incident in incidents
        if incident.get("event_type") == "resume_succeeded"
        and (not channel_filter or channel_filter.lower() in (incident.get("channel_url") or "").lower())
    ]
    blocked_again = [
        incident
        for incident in incidents
        if incident.get("event_type") == "resume_blocked_again"
        and (not channel_filter or channel_filter.lower() in (incident.get("channel_url") or "").lower())
    ]

    videos_before_block = [
        float(incident["completed_videos"])
        for incident in block_events
        if isinstance(incident.get("completed_videos"), (int, float))
    ]
    successful_waits = [
        float(incident["seconds_since_block"])
        for incident in successful_resumes
        if isinstance(incident.get("seconds_since_block"), (int, float))
    ]
    failed_waits = [
        float(incident["seconds_since_prior_block"])
        for incident in blocked_again
        if isinstance(incident.get("seconds_since_prior_block"), (int, float))
    ]

    print("Summary")
    print(f"- blocked_cases: {len(block_events)}")
    print(f"- resume_succeeded: {len(successful_resumes)}")
    print(f"- resume_blocked_again: {len(blocked_again)}")
    print(f"- mean_videos_before_block: {_safe_mean(videos_before_block)}")
    print(f"- median_videos_before_block: {_safe_median(videos_before_block)}")
    print(f"- mean_success_wait_seconds: {_safe_mean(successful_waits)}")
    print(f"- median_success_wait_seconds: {_safe_median(successful_waits)}")
    print(f"- mean_failed_wait_seconds: {_safe_mean(failed_waits)}")
    print(f"- median_failed_wait_seconds: {_safe_median(failed_waits)}")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Report practical YouTube block timings from the persistent incident log.",
    )
    parser.add_argument("--log-path", help="Path to the incident jsonl log.")
    parser.add_argument("--channel", help="Filter rows by channel URL fragment.")
    args = parser.parse_args()

    log_path = resolve_incident_log_path(args.log_path)
    incidents = read_incidents(log_path)

    print(f"Log path: {log_path}")
    print(f"Incident count: {len(incidents)}")
    print()
    print_summary(incidents, channel_filter=args.channel)
    print()
    print("Block cases")
    _print_table(build_case_rows(incidents, channel_filter=args.channel))


if __name__ == "__main__":
    main()
