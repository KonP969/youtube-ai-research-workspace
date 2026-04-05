from __future__ import annotations

from copy import deepcopy
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from enum import Enum
from threading import Lock
from typing import Any
from uuid import uuid4


def _utc_now():
    return datetime.now(timezone.utc).isoformat()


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
        self.status = SessionStatus.RUNNING
        self.add_event(status=self.status.value, total=total, message=message)

    def record_progress(self, *, current, total=None, video_title=None, message=None, status="downloading"):
        self.add_event(
            status=status,
            current=current,
            total=total,
            video_title=video_title,
            message=message,
        )

    def add_output(self, *, filename, path, title, kind="transcript", status="ready"):
        self.outputs.append(
            SessionOutput(
                filename=filename,
                path=path,
                title=title,
                kind=kind,
                status=status,
            )
        )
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
        self.status = SessionStatus.PARTIAL_FAILURE if self.video_errors else SessionStatus.DONE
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


class SessionStore:
    def __init__(self):
        self._sessions: dict[str, SessionState] = {}
        self._lock = Lock()

    def _with_session(self, session_id, callback):
        with self._lock:
            session = self._sessions.get(session_id)
            if session is None:
                return None
            callback(session)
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

    def add_output(self, session_id, *, filename, path, title, kind="transcript", status="ready"):
        return self._with_session(
            session_id,
            lambda session: session.add_output(filename=filename, path=path, title=title, kind=kind, status=status),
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


session_store = SessionStore()
