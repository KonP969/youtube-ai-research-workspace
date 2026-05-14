from __future__ import annotations

import json
import os
import tempfile
from copy import deepcopy
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from enum import Enum
from threading import Lock
from typing import Any
from uuid import uuid4


def _utc_now():
    return datetime.now(timezone.utc).isoformat()


DEFAULT_SESSION_STORE_PATH = os.path.join(".runtime", "session_store.json")
SESSION_STORE_PATH_ENV = "YT_SESSION_STORE_PATH"


class SessionStatus(str, Enum):
    QUEUED = "queued"
    RUNNING = "running"
    DONE = "done"
    PARTIAL_FAILURE = "partial_failure"
    FAILED = "failed"
    CANCELLED = "cancelled"


@dataclass
class SessionOutput:
    filename: str
    path: str
    title: str
    kind: str = "transcript"
    status: str = "ready"
    source_id: str | None = None


@dataclass
class SessionVideoError:
    code: str
    title: str
    message: str
    retriable: bool = False
    scope: str = "video"
    url: str | None = None
    details: dict[str, Any] | None = None


@dataclass
class SessionError:
    code: str
    message: str
    retriable: bool = False
    scope: str = "global"
    details: dict[str, Any] | None = None


@dataclass
class SessionResumeState:
    can_resume: bool = False
    reason_code: str | None = None
    message: str | None = None
    cooldown_seconds: int | None = None
    resume_after: str | None = None
    blocked_at: str | None = None
    total_videos: int = 0
    completed_videos: int = 0
    remaining_videos: list[dict[str, Any]] = field(default_factory=list)
    block_count: int = 0
    risk_level: str | None = None
    suggested_max_videos: int | None = None
    warning_message: str | None = None
    resume_strategy: str | None = None
    original_error_message: str | None = None
    updated_at: str = field(default_factory=_utc_now)

    def _touch(self):
        self.updated_at = _utc_now()

    def clear(self):
        self.can_resume = False
        self.reason_code = None
        self.message = None
        self.cooldown_seconds = None
        self.resume_after = None
        self.blocked_at = None
        self.total_videos = 0
        self.completed_videos = 0
        self.remaining_videos = []
        self.block_count = 0
        self.risk_level = None
        self.suggested_max_videos = None
        self.warning_message = None
        self.resume_strategy = None
        self.original_error_message = None
        self._touch()

    def configure(
        self,
        *,
        reason_code,
        message,
        cooldown_seconds,
        resume_after,
        blocked_at,
        total_videos,
        completed_videos,
        remaining_videos,
        block_count=0,
        risk_level=None,
        suggested_max_videos=None,
        warning_message=None,
        resume_strategy=None,
        original_error_message=None,
    ):
        self.can_resume = True
        self.reason_code = reason_code
        self.message = message
        self.cooldown_seconds = cooldown_seconds
        self.resume_after = resume_after
        self.blocked_at = blocked_at
        self.total_videos = total_videos
        self.completed_videos = completed_videos
        self.remaining_videos = list(remaining_videos)
        self.block_count = block_count
        self.risk_level = risk_level
        self.suggested_max_videos = suggested_max_videos
        self.warning_message = warning_message
        self.resume_strategy = resume_strategy
        self.original_error_message = original_error_message
        self._touch()


@dataclass
class SessionBlockRecord:
    reason_code: str
    blocked_at: str
    cooldown_seconds: int
    completed_videos: int
    total_videos: int
    remaining_videos: int
    risk_level: str | None = None
    suggested_max_videos: int | None = None
    resume_strategy: str | None = None
    message: str | None = None
    warning_message: str | None = None
    original_error_message: str | None = None


@dataclass
class SessionRunContext:
    is_resume_run: bool = False
    resumed_from_video: int | None = None
    completed_videos_before_resume: int = 0
    total_videos: int = 0
    pending_videos: int = 0
    next_video_title: str | None = None
    resume_strategy: str | None = None
    message: str | None = None
    started_at: str | None = None
    last_blocked_at: str | None = None
    risk_level: str | None = None
    suggested_max_videos: int | None = None
    updated_at: str = field(default_factory=_utc_now)

    def _touch(self):
        self.updated_at = _utc_now()

    def clear(self):
        self.is_resume_run = False
        self.resumed_from_video = None
        self.completed_videos_before_resume = 0
        self.total_videos = 0
        self.pending_videos = 0
        self.next_video_title = None
        self.resume_strategy = None
        self.message = None
        self.started_at = None
        self.last_blocked_at = None
        self.risk_level = None
        self.suggested_max_videos = None
        self._touch()

    def configure_resume(
        self,
        *,
        resumed_from_video,
        completed_videos_before_resume,
        total_videos,
        pending_videos,
        next_video_title,
        resume_strategy,
        message,
        last_blocked_at,
        risk_level,
        suggested_max_videos,
    ):
        self.is_resume_run = True
        self.resumed_from_video = resumed_from_video
        self.completed_videos_before_resume = completed_videos_before_resume
        self.total_videos = total_videos
        self.pending_videos = pending_videos
        self.next_video_title = next_video_title
        self.resume_strategy = resume_strategy
        self.message = message
        self.started_at = _utc_now()
        self.last_blocked_at = last_blocked_at
        self.risk_level = risk_level
        self.suggested_max_videos = suggested_max_videos
        self._touch()


@dataclass
class SessionEvent:
    status: str
    current: int = 0
    total: int = 0
    video_title: str | None = None
    message: str | None = None
    created_at: str = field(default_factory=_utc_now)


@dataclass
class SessionSummarizationEvent:
    event: str
    status: str
    stage: str = "idle"
    mode: str | None = None
    provider: str | None = None
    model: str | None = None
    request_id: str | None = None
    current_video: int = 0
    total_videos: int = 0
    current_chunk: int = 0
    total_chunks: int = 0
    video_title: str | None = None
    message: str | None = None
    created_at: str = field(default_factory=_utc_now)


@dataclass
class SessionSummarizationState:
    status: str = "idle"
    mode: str | None = None
    provider: str | None = None
    model: str | None = None
    base_url: str | None = None
    chunk_size_tokens: int | None = None
    request_id: str | None = None
    stage: str = "idle"
    current_video: int = 0
    total_videos: int = 0
    current_chunk: int = 0
    total_chunks: int = 0
    completed_outputs: int = 0
    target_filenames: list[str] = field(default_factory=list)
    outputs: list[SessionOutput] = field(default_factory=list)
    errors: list[SessionVideoError] = field(default_factory=list)
    error_info: SessionError | None = None
    events: list[SessionSummarizationEvent] = field(default_factory=list)
    started_at: str | None = None
    finished_at: str | None = None
    updated_at: str = field(default_factory=_utc_now)

    def _touch(self):
        self.updated_at = _utc_now()

    def queue(
        self,
        *,
        mode,
        provider,
        model,
        base_url=None,
        chunk_size_tokens=None,
        request_id,
        target_filenames=None,
        total_videos=0,
    ):
        self.status = "queued"
        self.mode = mode
        self.provider = provider
        self.model = model
        self.base_url = base_url
        self.chunk_size_tokens = chunk_size_tokens
        self.request_id = request_id
        self.stage = "preparing"
        self.current_video = 0
        self.total_videos = total_videos
        self.current_chunk = 0
        self.total_chunks = 0
        self.completed_outputs = 0
        self.target_filenames = list(target_filenames or [])
        self.outputs = []
        self.errors = []
        self.error_info = None
        self.events = []
        self.started_at = None
        self.finished_at = None
        self._touch()

    def add_event(
        self,
        *,
        event,
        status=None,
        stage=None,
        mode=None,
        provider=None,
        model=None,
        request_id=None,
        current_video=None,
        total_videos=None,
        current_chunk=None,
        total_chunks=None,
        video_title=None,
        message=None,
    ):
        if status is not None:
            self.status = status
        if stage is not None:
            self.stage = stage
        if mode is not None:
            self.mode = mode
        if provider is not None:
            self.provider = provider
        if model is not None:
            self.model = model
        if request_id is not None:
            self.request_id = request_id
        if current_video is not None:
            self.current_video = current_video
        if total_videos is not None:
            self.total_videos = total_videos
        if current_chunk is not None:
            self.current_chunk = current_chunk
        if total_chunks is not None:
            self.total_chunks = total_chunks

        self.events.append(
            SessionSummarizationEvent(
                event=event,
                status=self.status,
                stage=self.stage,
                mode=self.mode,
                provider=self.provider,
                model=self.model,
                request_id=self.request_id,
                current_video=self.current_video,
                total_videos=self.total_videos,
                current_chunk=self.current_chunk,
                total_chunks=self.total_chunks,
                video_title=video_title,
                message=message,
            )
        )
        self._touch()

    def mark_running(self, *, message=None):
        if self.started_at is None:
            self.started_at = _utc_now()
        self.add_event(event="summarization_started", status="running", stage="preparing", message=message)

    def add_output(self, *, filename, path, title, kind, status="ready"):
        self.outputs.append(
            SessionOutput(
                filename=filename,
                path=path,
                title=title,
                kind=kind,
                status=status,
            )
        )
        self.completed_outputs = len(self.outputs)
        self._touch()

    def add_error(self, *, code, title, message, retriable=False, scope="summarization", url=None, details=None):
        self.errors.append(
            SessionVideoError(
                code=code,
                title=title,
                message=message,
                retriable=retriable,
                scope=scope,
                url=url,
                details=details,
            )
        )
        self._touch()

    def mark_done(self, *, message=None):
        self.finished_at = _utc_now()
        final_status = "partial_failure" if self.errors else "done"
        self.add_event(event="summarization_done", status=final_status, stage="done", message=message)

    def mark_failed(self, message, *, code="SUMMARIZATION_ERROR", retriable=False, details=None):
        self.finished_at = _utc_now()
        self.error_info = SessionError(
            code=code,
            message=message,
            retriable=retriable,
            scope="summarization",
            details=details,
        )
        self.add_event(event="summarization_error", status="failed", stage="done", message=message)


@dataclass
class SessionState:
    session_id: str
    channel_url: str
    option: str
    value: int
    language: str = "en"
    consolidate: bool = False
    status: SessionStatus = SessionStatus.QUEUED
    cancel_requested: bool = False
    current: int = 0
    total: int = 0
    output_dir: str | None = None
    error: str | None = None
    error_info: SessionError | None = None
    outputs: list[SessionOutput] = field(default_factory=list)
    video_errors: list[SessionVideoError] = field(default_factory=list)
    events: list[SessionEvent] = field(default_factory=list)
    resume: SessionResumeState = field(default_factory=SessionResumeState)
    block_history: list[SessionBlockRecord] = field(default_factory=list)
    run_context: SessionRunContext = field(default_factory=SessionRunContext)
    summarization: SessionSummarizationState = field(default_factory=SessionSummarizationState)
    created_at: str = field(default_factory=_utc_now)
    updated_at: str = field(default_factory=_utc_now)

    def _touch(self):
        self.updated_at = _utc_now()

    def add_event(self, *, status, current=None, total=None, video_title=None, message=None):
        if current is not None:
            self.current = current
        if total is not None:
            self.total = total

        self.events.append(
            SessionEvent(
                status=status,
                current=self.current,
                total=self.total,
                video_title=video_title,
                message=message,
            )
        )
        self._touch()

    def mark_running(self, *, total=None, message=None):
        self.cancel_requested = False
        self.error = None
        self.error_info = None
        self.status = SessionStatus.RUNNING
        self.run_context.clear()
        self.add_event(status=self.status.value, total=total, message=message)

    def record_progress(self, *, current, total=None, video_title=None, message=None, status="downloading"):
        self.add_event(
            status=status,
            current=current,
            total=total,
            video_title=video_title,
            message=message,
        )

    def add_output(self, *, filename, path, title, kind="transcript", status="ready", source_id=None):
        output = SessionOutput(
            filename=filename,
            path=path,
            title=title,
            kind=kind,
            status=status,
            source_id=source_id,
        )
        for index, existing in enumerate(self.outputs):
            if existing.filename == filename:
                self.outputs[index] = output
                self._touch()
                return

        self.outputs.append(output)
        self._touch()

    def add_video_error(self, *, code, title, message, retriable=False, scope="video", url=None, details=None):
        self.video_errors.append(
            SessionVideoError(
                code=code,
                title=title,
                message=message,
                retriable=retriable,
                scope=scope,
                url=url,
                details=details,
            )
        )
        self._touch()

    def mark_done(self, *, output_dir=None, message=None):
        if output_dir is not None:
            self.output_dir = output_dir

        self.cancel_requested = False
        self.error = None
        self.error_info = None
        self.status = SessionStatus.PARTIAL_FAILURE if self.video_errors or self.resume.can_resume else SessionStatus.DONE
        self.add_event(status=self.status.value, message=message)

    def mark_failed(self, message, *, code="PROCESSING_ERROR", retriable=False, scope="global", details=None):
        self.cancel_requested = False
        self.error = message
        self.error_info = SessionError(
            code=code,
            message=message,
            retriable=retriable,
            scope=scope,
            details=details,
        )
        self.status = SessionStatus.FAILED
        self.add_event(status=self.status.value, message=message)

    def request_cancel(self, message="Stop requested. Finishing the current step before shutting down."):
        if self.status in {
            SessionStatus.DONE,
            SessionStatus.PARTIAL_FAILURE,
            SessionStatus.FAILED,
            SessionStatus.CANCELLED,
        }:
            return

        self.cancel_requested = True
        self.add_event(status=self.status.value, message=message)

    def mark_cancelled(self, message="Processing was stopped by the user.", *, output_dir=None):
        if output_dir is not None:
            self.output_dir = output_dir

        self.cancel_requested = False
        self.error = message
        self.error_info = SessionError(
            code="CANCELLED",
            message=message,
            retriable=True,
            scope="global",
        )
        self.status = SessionStatus.CANCELLED
        self.add_event(status=self.status.value, message=message)

    def set_resume_checkpoint(
        self,
        *,
        reason_code,
        message,
        cooldown_seconds,
        resume_after,
        blocked_at,
        total_videos,
        completed_videos,
        remaining_videos,
        block_count=0,
        risk_level=None,
        suggested_max_videos=None,
        warning_message=None,
        resume_strategy=None,
        original_error_message=None,
    ):
        self.resume.configure(
            reason_code=reason_code,
            message=message,
            cooldown_seconds=cooldown_seconds,
            resume_after=resume_after,
            blocked_at=blocked_at,
            total_videos=total_videos,
            completed_videos=completed_videos,
            remaining_videos=remaining_videos,
            block_count=block_count,
            risk_level=risk_level,
            suggested_max_videos=suggested_max_videos,
            warning_message=warning_message,
            resume_strategy=resume_strategy,
            original_error_message=original_error_message,
        )
        self._touch()

    def clear_resume(self):
        self.resume.clear()
        self._touch()

    def add_block_record(
        self,
        *,
        reason_code,
        blocked_at,
        cooldown_seconds,
        completed_videos,
        total_videos,
        remaining_videos,
        risk_level=None,
        suggested_max_videos=None,
        resume_strategy=None,
        message=None,
        warning_message=None,
        original_error_message=None,
    ):
        self.block_history.append(
            SessionBlockRecord(
                reason_code=reason_code,
                blocked_at=blocked_at,
                cooldown_seconds=cooldown_seconds,
                completed_videos=completed_videos,
                total_videos=total_videos,
                remaining_videos=remaining_videos,
                risk_level=risk_level,
                suggested_max_videos=suggested_max_videos,
                resume_strategy=resume_strategy,
                message=message,
                warning_message=warning_message,
                original_error_message=original_error_message,
            )
        )
        self._touch()

    def set_resume_run_context(
        self,
        *,
        resumed_from_video,
        completed_videos_before_resume,
        total_videos,
        pending_videos,
        next_video_title,
        resume_strategy=None,
        message=None,
        last_blocked_at=None,
        risk_level=None,
        suggested_max_videos=None,
    ):
        self.run_context.configure_resume(
            resumed_from_video=resumed_from_video,
            completed_videos_before_resume=completed_videos_before_resume,
            total_videos=total_videos,
            pending_videos=pending_videos,
            next_video_title=next_video_title,
            resume_strategy=resume_strategy,
            message=message,
            last_blocked_at=last_blocked_at,
            risk_level=risk_level,
            suggested_max_videos=suggested_max_videos,
        )
        self._touch()

    def queue_summarization(
        self,
        *,
        mode,
        provider,
        model,
        base_url=None,
        chunk_size_tokens=None,
        request_id,
        target_filenames=None,
        total_videos=0,
    ):
        self.summarization.queue(
            mode=mode,
            provider=provider,
            model=model,
            base_url=base_url,
            chunk_size_tokens=chunk_size_tokens,
            request_id=request_id,
            target_filenames=target_filenames,
            total_videos=total_videos,
        )
        self._touch()

    def mark_summarization_running(self, *, message=None):
        self.summarization.mark_running(message=message)
        self._touch()

    def record_summarization_progress(
        self,
        *,
        event,
        status=None,
        stage=None,
        mode=None,
        provider=None,
        model=None,
        request_id=None,
        current_video=None,
        total_videos=None,
        current_chunk=None,
        total_chunks=None,
        video_title=None,
        message=None,
    ):
        self.summarization.add_event(
            event=event,
            status=status,
            stage=stage,
            mode=mode,
            provider=provider,
            model=model,
            request_id=request_id,
            current_video=current_video,
            total_videos=total_videos,
            current_chunk=current_chunk,
            total_chunks=total_chunks,
            video_title=video_title,
            message=message,
        )
        self._touch()

    def add_summarization_output(self, *, filename, path, title, kind, status="ready"):
        self.add_output(filename=filename, path=path, title=title, kind=kind, status=status)
        self.summarization.add_output(filename=filename, path=path, title=title, kind=kind, status=status)
        self._touch()

    def add_summarization_error(self, *, code, title, message, retriable=False, scope="summarization", url=None, details=None):
        self.summarization.add_error(
            code=code,
            title=title,
            message=message,
            retriable=retriable,
            scope=scope,
            url=url,
            details=details,
        )
        self._touch()

    def mark_summarization_done(self, *, message=None):
        self.summarization.mark_done(message=message)
        self._touch()

    def mark_summarization_failed(self, message, *, code="SUMMARIZATION_ERROR", retriable=False, details=None):
        self.summarization.mark_failed(message, code=code, retriable=retriable, details=details)
        self._touch()

    def to_dict(self):
        payload = asdict(self)
        payload["status"] = self.status.value
        return payload

    @classmethod
    def from_dict(cls, payload):
        resume_payload = payload.get("resume") or {}
        summarization_payload = payload.get("summarization") or {}

        return cls(
            session_id=payload["session_id"],
            channel_url=payload["channel_url"],
            option=payload["option"],
            value=payload["value"],
            language=payload.get("language", "en"),
            consolidate=payload.get("consolidate", False),
            status=SessionStatus(payload.get("status", SessionStatus.QUEUED.value)),
            cancel_requested=payload.get("cancel_requested", False),
            current=payload.get("current", 0),
            total=payload.get("total", 0),
            output_dir=payload.get("output_dir"),
            error=payload.get("error"),
            error_info=SessionError(**payload["error_info"]) if payload.get("error_info") else None,
            outputs=[SessionOutput(**output) for output in payload.get("outputs", [])],
            video_errors=[SessionVideoError(**error) for error in payload.get("video_errors", [])],
            events=[SessionEvent(**event) for event in payload.get("events", [])],
            resume=SessionResumeState(**resume_payload),
            block_history=[SessionBlockRecord(**record) for record in payload.get("block_history", [])],
            run_context=SessionRunContext(**(payload.get("run_context") or {})),
            summarization=SessionSummarizationState(
                **{
                    **summarization_payload,
                    "outputs": [
                        SessionOutput(**output) for output in summarization_payload.get("outputs", [])
                    ],
                    "errors": [
                        SessionVideoError(**error) for error in summarization_payload.get("errors", [])
                    ],
                    "error_info": (
                        SessionError(**summarization_payload["error_info"])
                        if summarization_payload.get("error_info")
                        else None
                    ),
                    "events": [
                        SessionSummarizationEvent(**event)
                        for event in summarization_payload.get("events", [])
                    ],
                }
            ),
            created_at=payload.get("created_at", _utc_now()),
            updated_at=payload.get("updated_at", _utc_now()),
        )


class SessionStore:
    def __init__(self, storage_path=None):
        self._sessions: dict[str, SessionState] = {}
        self._lock = Lock()
        self._storage_path = os.path.abspath(storage_path or os.getenv(SESSION_STORE_PATH_ENV, DEFAULT_SESSION_STORE_PATH))
        self._load_persisted_sessions()

    def _persist_locked(self):
        target_dir = os.path.dirname(self._storage_path)
        if target_dir:
            os.makedirs(target_dir, exist_ok=True)

        payload = {
            "sessions": [session.to_dict() for session in self._sessions.values()],
        }
        fd, temp_path = tempfile.mkstemp(
            prefix="session_store_",
            suffix=".json.tmp",
            dir=target_dir or None,
        )
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=True)
        try:
            os.replace(temp_path, self._storage_path)
        except PermissionError:
            with open(self._storage_path, "w", encoding="utf-8") as handle:
                json.dump(payload, handle, ensure_ascii=True)
            try:
                os.remove(temp_path)
            except OSError:
                pass

    def _load_persisted_sessions(self):
        if not os.path.isfile(self._storage_path):
            return

        try:
            with open(self._storage_path, "r", encoding="utf-8") as handle:
                payload = json.load(handle)
        except (OSError, ValueError, json.JSONDecodeError):
            return

        sessions = {}
        for session_payload in payload.get("sessions", []):
            try:
                session = SessionState.from_dict(session_payload)
            except Exception:
                continue
            sessions[session.session_id] = session

        self._sessions = sessions

    def _with_session(self, session_id, callback):
        with self._lock:
            session = self._sessions.get(session_id)
            if session is None:
                return None
            callback(session)
            self._persist_locked()
            return session

    def create(self, *, channel_url, option, value, language="en", consolidate=False):
        session = SessionState(
            session_id=str(uuid4()),
            channel_url=channel_url,
            option=option,
            value=value,
            language=language,
            consolidate=consolidate,
        )
        with self._lock:
            self._sessions[session.session_id] = session
            self._persist_locked()
        return session

    def get(self, session_id):
        with self._lock:
            return self._sessions.get(session_id)

    def get_snapshot(self, session_id):
        with self._lock:
            session = self._sessions.get(session_id)
            return deepcopy(session.to_dict()) if session else None

    def is_cancel_requested(self, session_id):
        with self._lock:
            session = self._sessions.get(session_id)
            return bool(session.cancel_requested) if session else False

    def all(self):
        with self._lock:
            return [deepcopy(session.to_dict()) for session in self._sessions.values()]

    def mark_running(self, session_id, *, total=None, message=None):
        return self._with_session(session_id, lambda session: session.mark_running(total=total, message=message))

    def record_progress(self, session_id, *, current, total=None, video_title=None, message=None, status="downloading"):
        return self._with_session(
            session_id,
            lambda session: session.record_progress(
                current=current,
                total=total,
                video_title=video_title,
                message=message,
                status=status,
            ),
        )

    def add_output(self, session_id, *, filename, path, title, kind="transcript", status="ready", source_id=None):
        return self._with_session(
            session_id,
            lambda session: session.add_output(
                filename=filename,
                path=path,
                title=title,
                kind=kind,
                status=status,
                source_id=source_id,
            ),
        )

    def add_video_error(self, session_id, *, code, title, message, retriable=False, scope="video", url=None, details=None):
        return self._with_session(
            session_id,
            lambda session: session.add_video_error(
                code=code,
                title=title,
                message=message,
                retriable=retriable,
                scope=scope,
                url=url,
                details=details,
            ),
        )

    def mark_done(self, session_id, *, output_dir=None, message=None):
        return self._with_session(session_id, lambda session: session.mark_done(output_dir=output_dir, message=message))

    def mark_failed(self, session_id, *, message, code="PROCESSING_ERROR", retriable=False, scope="global", details=None):
        return self._with_session(
            session_id,
            lambda session: session.mark_failed(
                message,
                code=code,
                retriable=retriable,
                scope=scope,
                details=details,
            ),
        )

    def request_cancel(self, session_id, *, message="Stop requested. Finishing the current step before shutting down."):
        return self._with_session(session_id, lambda session: session.request_cancel(message=message))

    def mark_cancelled(self, session_id, *, message="Processing was stopped by the user.", output_dir=None):
        return self._with_session(
            session_id,
            lambda session: session.mark_cancelled(message=message, output_dir=output_dir),
        )

    def set_resume_checkpoint(
        self,
        session_id,
        *,
        reason_code,
        message,
        cooldown_seconds,
        resume_after,
        blocked_at,
        total_videos,
        completed_videos,
        remaining_videos,
        block_count=0,
        risk_level=None,
        suggested_max_videos=None,
        warning_message=None,
        resume_strategy=None,
        original_error_message=None,
    ):
        return self._with_session(
            session_id,
            lambda session: session.set_resume_checkpoint(
                reason_code=reason_code,
                message=message,
                cooldown_seconds=cooldown_seconds,
                resume_after=resume_after,
                blocked_at=blocked_at,
                total_videos=total_videos,
                completed_videos=completed_videos,
                remaining_videos=remaining_videos,
                block_count=block_count,
                risk_level=risk_level,
                suggested_max_videos=suggested_max_videos,
                warning_message=warning_message,
                resume_strategy=resume_strategy,
                original_error_message=original_error_message,
            ),
        )

    def clear_resume(self, session_id):
        return self._with_session(session_id, lambda session: session.clear_resume())

    def add_block_record(
        self,
        session_id,
        *,
        reason_code,
        blocked_at,
        cooldown_seconds,
        completed_videos,
        total_videos,
        remaining_videos,
        risk_level=None,
        suggested_max_videos=None,
        resume_strategy=None,
        message=None,
        warning_message=None,
        original_error_message=None,
    ):
        return self._with_session(
            session_id,
            lambda session: session.add_block_record(
                reason_code=reason_code,
                blocked_at=blocked_at,
                cooldown_seconds=cooldown_seconds,
                completed_videos=completed_videos,
                total_videos=total_videos,
                remaining_videos=remaining_videos,
                risk_level=risk_level,
                suggested_max_videos=suggested_max_videos,
                resume_strategy=resume_strategy,
                message=message,
                warning_message=warning_message,
                original_error_message=original_error_message,
            ),
        )

    def set_resume_run_context(
        self,
        session_id,
        *,
        resumed_from_video,
        completed_videos_before_resume,
        total_videos,
        pending_videos,
        next_video_title,
        resume_strategy=None,
        message=None,
        last_blocked_at=None,
        risk_level=None,
        suggested_max_videos=None,
    ):
        return self._with_session(
            session_id,
            lambda session: session.set_resume_run_context(
                resumed_from_video=resumed_from_video,
                completed_videos_before_resume=completed_videos_before_resume,
                total_videos=total_videos,
                pending_videos=pending_videos,
                next_video_title=next_video_title,
                resume_strategy=resume_strategy,
                message=message,
                last_blocked_at=last_blocked_at,
                risk_level=risk_level,
                suggested_max_videos=suggested_max_videos,
            ),
        )

    def queue_summarization(
        self,
        session_id,
        *,
        mode,
        provider,
        model,
        base_url=None,
        chunk_size_tokens=None,
        request_id,
        target_filenames=None,
        total_videos=0,
    ):
        return self._with_session(
            session_id,
            lambda session: session.queue_summarization(
                mode=mode,
                provider=provider,
                model=model,
                base_url=base_url,
                chunk_size_tokens=chunk_size_tokens,
                request_id=request_id,
                target_filenames=target_filenames,
                total_videos=total_videos,
            ),
        )

    def mark_summarization_running(self, session_id, *, message=None):
        return self._with_session(session_id, lambda session: session.mark_summarization_running(message=message))

    def record_summarization_progress(
        self,
        session_id,
        *,
        event,
        status=None,
        stage=None,
        mode=None,
        provider=None,
        model=None,
        request_id=None,
        current_video=None,
        total_videos=None,
        current_chunk=None,
        total_chunks=None,
        video_title=None,
        message=None,
    ):
        return self._with_session(
            session_id,
            lambda session: session.record_summarization_progress(
                event=event,
                status=status,
                stage=stage,
                mode=mode,
                provider=provider,
                model=model,
                request_id=request_id,
                current_video=current_video,
                total_videos=total_videos,
                current_chunk=current_chunk,
                total_chunks=total_chunks,
                video_title=video_title,
                message=message,
            ),
        )

    def add_summarization_output(self, session_id, *, filename, path, title, kind, status="ready"):
        return self._with_session(
            session_id,
            lambda session: session.add_summarization_output(
                filename=filename,
                path=path,
                title=title,
                kind=kind,
                status=status,
            ),
        )

    def add_summarization_error(
        self,
        session_id,
        *,
        code,
        title,
        message,
        retriable=False,
        scope="summarization",
        url=None,
        details=None,
    ):
        return self._with_session(
            session_id,
            lambda session: session.add_summarization_error(
                code=code,
                title=title,
                message=message,
                retriable=retriable,
                scope=scope,
                url=url,
                details=details,
            ),
        )

    def mark_summarization_done(self, session_id, *, message=None):
        return self._with_session(session_id, lambda session: session.mark_summarization_done(message=message))

    def mark_summarization_failed(self, session_id, *, message, code="SUMMARIZATION_ERROR", retriable=False, details=None):
        return self._with_session(
            session_id,
            lambda session: session.mark_summarization_failed(
                message,
                code=code,
                retriable=retriable,
                details=details,
            ),
        )

    def clear(self):
        with self._lock:
            self._sessions.clear()
            self._persist_locked()


session_store = SessionStore()
