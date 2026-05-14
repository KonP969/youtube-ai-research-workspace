from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from threading import Lock
from typing import Any


DEFAULT_INCIDENT_LOG_PATH = os.path.join(".runtime", "yt_scrape_incidents.jsonl")
INCIDENT_LOG_PATH_ENV = "YT_INCIDENT_LOG_PATH"

_log_lock = Lock()


def ensure_utc_datetime(value: datetime | None = None) -> datetime:
    current = value or datetime.now(timezone.utc)
    if current.tzinfo is None:
        return current.replace(tzinfo=timezone.utc)
    return current.astimezone(timezone.utc)


def utc_now_iso(*, now_fn=None) -> str:
    if now_fn is None:
        return ensure_utc_datetime().isoformat()
    return ensure_utc_datetime(now_fn()).isoformat()


def parse_iso_datetime(raw_value: str | None) -> datetime | None:
    if not raw_value:
        return None

    try:
        parsed = datetime.fromisoformat(raw_value)
    except ValueError:
        return None

    return ensure_utc_datetime(parsed)


def seconds_between(later: datetime | str | None, earlier: datetime | str | None) -> int | None:
    if later is None or earlier is None:
        return None

    later_dt = parse_iso_datetime(later) if isinstance(later, str) else ensure_utc_datetime(later)
    earlier_dt = parse_iso_datetime(earlier) if isinstance(earlier, str) else ensure_utc_datetime(earlier)
    if later_dt is None or earlier_dt is None:
        return None

    return int((later_dt - earlier_dt).total_seconds())


def build_block_id(session_id: str, blocked_at: str | None) -> str | None:
    if not session_id or not blocked_at:
        return None
    return f"{session_id}:{blocked_at}"


def resolve_incident_log_path(path: str | None = None) -> str:
    configured = path or os.getenv(INCIDENT_LOG_PATH_ENV) or DEFAULT_INCIDENT_LOG_PATH
    return os.path.abspath(configured)


def append_incident(event_type: str, payload: dict[str, Any], *, path: str | None = None, now_fn=None) -> str:
    record = {
        "event_type": event_type,
        "recorded_at": utc_now_iso(now_fn=now_fn),
        **payload,
    }
    target_path = resolve_incident_log_path(path)
    target_dir = os.path.dirname(target_path)
    if target_dir:
        os.makedirs(target_dir, exist_ok=True)

    line = json.dumps(record, ensure_ascii=True)
    with _log_lock:
        with open(target_path, "a", encoding="utf-8") as handle:
            handle.write(line)
            handle.write("\n")

    return target_path


def read_incidents(path: str | None = None) -> list[dict[str, Any]]:
    target_path = resolve_incident_log_path(path)
    if not os.path.isfile(target_path):
        return []

    records: list[dict[str, Any]] = []
    with open(target_path, "r", encoding="utf-8") as handle:
        for raw_line in handle:
            line = raw_line.strip()
            if not line:
                continue
            records.append(json.loads(line))
    return records
