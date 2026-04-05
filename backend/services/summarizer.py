from __future__ import annotations

import json
import math
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from backend.services.ai_provider import AIProviderConfig, complete_chat, resolve_ai_provider_config
from backend.services.chunker import TextChunk, chunk_text


MODEL_CALL_STAGE_CHUNK = "chunk_summary"
MODEL_CALL_STAGE_VIDEO_MERGE = "video_merge"
MODEL_CALL_STAGE_SELECTION_AGGREGATE = "selection_aggregate"
MODEL_CALL_STAGE_CHANNEL_AGGREGATE = "channel_aggregate"


class SummarizationError(RuntimeError):
    """Raised when AI summarization cannot produce a valid structured response."""


@dataclass(frozen=True)
class TranscriptDocument:
    filename: str
    title: str
    content: str
    publish_date: str | None = None
    duration_text: str | None = None
    path: str | None = None


@dataclass(frozen=True)
class ChunkSummary:
    chunk_index: int
    chunk_count: int
    summary: str
    key_topics: list[str] = field(default_factory=list)
    insights: list[str] = field(default_factory=list)
    quotes: list[str] = field(default_factory=list)
    tags: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class VideoSummary:
    filename: str
    title: str
    publish_date: str | None
    duration_text: str | None
    overview: str
    key_topics: list[str] = field(default_factory=list)
    main_insights: list[str] = field(default_factory=list)
    notable_quotes: list[str] = field(default_factory=list)
    tags: list[str] = field(default_factory=list)
    chunk_summaries: list[ChunkSummary] = field(default_factory=list)


@dataclass(frozen=True)
class VideoIndexEntry:
    title: str
    date: str | None
    one_liner: str


@dataclass(frozen=True)
class AggregateSummary:
    mode: str
    title: str
    executive_summary: list[str] = field(default_factory=list)
    topic_frequency: list[str] = field(default_factory=list)
    content_evolution: list[str] = field(default_factory=list)
    key_recurring_insights: list[str] = field(default_factory=list)
    video_index: list[VideoIndexEntry] = field(default_factory=list)
    source_titles: list[str] = field(default_factory=list)


CompletionFn = Callable[..., str]


def infer_transcript_title(content: str, *, fallback: str | None = None) -> str:
    first_line = content.splitlines()[0].strip() if content.strip() else ""
    if first_line.lower().startswith("title:"):
        inferred = first_line.split(":", 1)[1].strip()
        if inferred:
            return inferred
    return fallback or "Untitled transcript"


def load_transcript_document(path: str, *, title: str | None = None, publish_date: str | None = None) -> TranscriptDocument:
    content = Path(path).read_text(encoding="utf-8")
    filename = os.path.basename(path)
    resolved_title = title or infer_transcript_title(content, fallback=os.path.splitext(filename)[0])
    return TranscriptDocument(
        filename=filename,
        title=resolved_title,
        content=content,
        publish_date=publish_date,
        path=path,
    )


def _extract_json_candidate(raw_text: str) -> str:
    fenced_match = re.search(r"```(?:json)?\s*(\{.*\})\s*```", raw_text, flags=re.DOTALL)
    if fenced_match:
        return fenced_match.group(1)

    object_match = re.search(r"\{.*\}", raw_text, flags=re.DOTALL)
    if object_match:
        return object_match.group(0)

    return raw_text.strip()


def _ensure_list(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        cleaned = value.strip()
        return [cleaned] if cleaned else []
    if isinstance(value, list):
        result: list[str] = []
        for item in value:
            if item is None:
                continue
            cleaned = item.strip() if isinstance(item, str) else str(item).strip()
            if cleaned:
                result.append(cleaned)
        return result
    cleaned = str(value).strip()
    return [cleaned] if cleaned else []


def _parse_json_object(raw_text: str) -> dict[str, Any]:
    candidate = _extract_json_candidate(raw_text)
    try:
        payload = json.loads(candidate)
    except json.JSONDecodeError as error:
        raise SummarizationError(f"Model response did not contain valid JSON. Response: {raw_text[:240]}") from error

    if not isinstance(payload, dict):
        raise SummarizationError("Model response must be a JSON object.")

    return payload


def _normalize_chunk_payload(payload: dict[str, Any], *, chunk_index: int, chunk_count: int) -> ChunkSummary:
    summary = str(payload.get("summary") or payload.get("overview") or "").strip()
    if not summary:
        raise SummarizationError("Chunk summary payload is missing `summary`.")

    return ChunkSummary(
        chunk_index=chunk_index,
        chunk_count=chunk_count,
        summary=summary,
        key_topics=_ensure_list(payload.get("key_topics")),
        insights=_ensure_list(payload.get("insights")),
        quotes=_ensure_list(payload.get("quotes")),
        tags=_ensure_list(payload.get("tags")),
    )


def _normalize_video_payload(payload: dict[str, Any], *, transcript: TranscriptDocument, chunk_summaries: list[ChunkSummary]) -> VideoSummary:
    overview = str(payload.get("overview") or payload.get("summary") or "").strip()
    if not overview:
        raise SummarizationError("Video summary payload is missing `overview`.")

    return VideoSummary(
        filename=transcript.filename,
        title=transcript.title,
        publish_date=transcript.publish_date,
        duration_text=transcript.duration_text,
        overview=overview,
        key_topics=_ensure_list(payload.get("key_topics")),
        main_insights=_ensure_list(payload.get("main_insights") or payload.get("insights")),
        notable_quotes=_ensure_list(payload.get("notable_quotes") or payload.get("quotes")),
        tags=_ensure_list(payload.get("tags")),
        chunk_summaries=chunk_summaries,
    )


def _normalize_video_index(value: Any) -> list[VideoIndexEntry]:
    if not isinstance(value, list):
        return []

    result: list[VideoIndexEntry] = []
    for item in value:
        if not isinstance(item, dict):
            continue
        title = str(item.get("title") or "").strip()
        one_liner = str(item.get("one_liner") or item.get("summary") or "").strip()
        date = str(item.get("date")).strip() if item.get("date") is not None else None
        if title and one_liner:
            result.append(VideoIndexEntry(title=title, date=date or None, one_liner=one_liner))
    return result


def _normalize_aggregate_payload(payload: dict[str, Any], *, mode: str, title: str, source_titles: list[str]) -> AggregateSummary:
    executive_summary = _ensure_list(payload.get("executive_summary"))
    if not executive_summary:
        overview = str(payload.get("overview") or payload.get("summary") or "").strip()
        if overview:
            executive_summary = [overview]

    if not executive_summary:
        raise SummarizationError("Aggregate summary payload is missing `executive_summary`.")

    return AggregateSummary(
        mode=mode,
        title=title,
        executive_summary=executive_summary,
        topic_frequency=_ensure_list(payload.get("topic_frequency")),
        content_evolution=_ensure_list(payload.get("content_evolution")),
        key_recurring_insights=_ensure_list(payload.get("key_recurring_insights") or payload.get("insights")),
        video_index=_normalize_video_index(payload.get("video_index")),
        source_titles=source_titles,
    )


def _serialize_chunk_summary(summary: ChunkSummary) -> str:
    parts = [f"Chunk {summary.chunk_index}/{summary.chunk_count}", f"Summary: {summary.summary}"]
    if summary.key_topics:
        parts.append("Topics: " + "; ".join(summary.key_topics))
    if summary.insights:
        parts.append("Insights: " + "; ".join(summary.insights))
    if summary.quotes:
        parts.append("Quotes: " + "; ".join(summary.quotes))
    if summary.tags:
        parts.append("Tags: " + ", ".join(summary.tags))
    return "\n".join(parts)


def _serialize_video_summary(summary: VideoSummary) -> str:
    parts = [f"Title: {summary.title}", f"Overview: {summary.overview}"]
    if summary.publish_date:
        parts.append(f"Publish date: {summary.publish_date}")
    if summary.key_topics:
        parts.append("Topics: " + "; ".join(summary.key_topics))
    if summary.main_insights:
        parts.append("Insights: " + "; ".join(summary.main_insights))
    if summary.notable_quotes:
        parts.append("Quotes: " + "; ".join(summary.notable_quotes))
    if summary.tags:
        parts.append("Tags: " + ", ".join(summary.tags))
    return "\n".join(parts)


def _group_serialized_units(units: list[str], *, max_tokens: int, token_counter) -> list[list[str]]:
    groups: list[list[str]] = []
    current_group: list[str] = []

    for unit in units:
        candidate_group = [*current_group, unit]
        candidate_text = "\n\n".join(candidate_group)

        if current_group and token_counter(candidate_text) > max_tokens:
            groups.append(current_group)
            current_group = [unit]
            continue

        current_group = candidate_group

    if current_group:
        groups.append(current_group)

    return groups


def _default_completion_fn(*, config: AIProviderConfig, messages: list[dict[str, str]], stage: str) -> str:
    return complete_chat(config=config, messages=messages)


def _call_json_completion(
    *,
    config: AIProviderConfig,
    messages: list[dict[str, str]],
    stage: str,
    completion_fn: CompletionFn | None = None,
) -> dict[str, Any]:
    completion_fn = completion_fn or _default_completion_fn
    raw_response = completion_fn(config=config, messages=messages, stage=stage)
    return _parse_json_object(raw_response)


def _build_chunk_summary_messages(transcript: TranscriptDocument, chunk: TextChunk, total_chunks: int) -> list[dict[str, str]]:
    return [
        {
            "role": "system",
            "content": "You summarize transcript chunks. Return valid JSON only with keys: summary, key_topics, insights, quotes, tags.",
        },
        {
            "role": "user",
            "content": f"Transcript title: {transcript.title}\nChunk {chunk.index} of {total_chunks}\n\n{chunk.text}",
        },
    ]


def _build_video_merge_messages(transcript: TranscriptDocument, serialized_summaries: str, *, is_reduction: bool) -> list[dict[str, str]]:
    task = "reduce intermediate chunk summaries" if is_reduction else "merge chunk summaries into a final video summary"
    return [
        {
            "role": "system",
            "content": "You merge transcript summaries. Return valid JSON only with keys: overview, key_topics, main_insights, notable_quotes, tags.",
        },
        {
            "role": "user",
            "content": f"Task: {task}\nTranscript title: {transcript.title}\n\n{serialized_summaries}",
        },
    ]


def _build_aggregate_messages(summaries_text: str, *, mode: str, title: str, is_reduction: bool) -> list[dict[str, str]]:
    task = "reduce intermediate report groups" if is_reduction else f"build a {mode} report"
    return [
        {
            "role": "system",
            "content": "You aggregate multiple video summaries. Return valid JSON only with keys: executive_summary, topic_frequency, content_evolution, key_recurring_insights, video_index.",
        },
        {
            "role": "user",
            "content": f"Task: {task}\nReport title: {title}\n\n{summaries_text}",
        },
    ]


def summarize_transcript_chunk(
    transcript: TranscriptDocument,
    chunk: TextChunk,
    *,
    config: AIProviderConfig,
    completion_fn: CompletionFn | None = None,
    total_chunks: int | None = None,
) -> ChunkSummary:
    total_chunks = total_chunks or chunk.index
    payload = _call_json_completion(
        config=config,
        messages=_build_chunk_summary_messages(transcript, chunk, total_chunks),
        stage=MODEL_CALL_STAGE_CHUNK,
        completion_fn=completion_fn,
    )
    return _normalize_chunk_payload(payload, chunk_index=chunk.index, chunk_count=total_chunks)


def merge_chunk_summaries(
    transcript: TranscriptDocument,
    chunk_summaries: list[ChunkSummary],
    *,
    config: AIProviderConfig,
    completion_fn: CompletionFn | None = None,
    merge_input_token_limit: int = 2400,
    token_counter: Callable[[str], int] | None = None,
) -> VideoSummary:
    if not chunk_summaries:
        raise ValueError("At least one chunk summary is required.")

    token_counter = token_counter or (lambda value: max(1, math.ceil(len(value.split()) * 1.3)))
    current_units = [_serialize_chunk_summary(summary) for summary in chunk_summaries]

    while len(current_units) > 1 and token_counter("\n\n".join(current_units)) > merge_input_token_limit:
        previous_total_tokens = token_counter("\n\n".join(current_units))
        grouped_units = _group_serialized_units(current_units, max_tokens=merge_input_token_limit, token_counter=token_counter)
        reduced_units: list[str] = []

        for group in grouped_units:
            payload = _call_json_completion(
                config=config,
                messages=_build_video_merge_messages(transcript, "\n\n".join(group), is_reduction=True),
                stage=MODEL_CALL_STAGE_VIDEO_MERGE,
                completion_fn=completion_fn,
            )
            reduced_units.append(
                _serialize_video_summary(_normalize_video_payload(payload, transcript=transcript, chunk_summaries=chunk_summaries))
            )

        next_total_tokens = token_counter("\n\n".join(reduced_units))
        if len(reduced_units) == len(current_units) and next_total_tokens >= previous_total_tokens:
            current_units = reduced_units
            break

        current_units = reduced_units

    payload = _call_json_completion(
        config=config,
        messages=_build_video_merge_messages(transcript, "\n\n".join(current_units), is_reduction=False),
        stage=MODEL_CALL_STAGE_VIDEO_MERGE,
        completion_fn=completion_fn,
    )
    return _normalize_video_payload(payload, transcript=transcript, chunk_summaries=chunk_summaries)


def summarize_video_transcript(
    transcript: TranscriptDocument,
    *,
    provider: str | None = None,
    model: str | None = None,
    base_url: str | None = None,
    api_key: str | None = None,
    chunk_size_tokens: int | None = None,
    merge_input_token_limit: int = 2400,
    completion_fn: CompletionFn | None = None,
    sentence_splitter=None,
    token_counter: Callable[[str], int] | None = None,
) -> VideoSummary:
    config = resolve_ai_provider_config(provider=provider, model=model, base_url=base_url, api_key=api_key)
    chunks = chunk_text(
        transcript.content,
        chunk_size_tokens=chunk_size_tokens,
        provider=config.provider,
        model=config.model,
        sentence_splitter=sentence_splitter,
        token_counter=token_counter,
    )

    if not chunks:
        raise ValueError("Transcript content is empty.")

    chunk_summaries = [
        summarize_transcript_chunk(transcript, chunk, config=config, completion_fn=completion_fn, total_chunks=len(chunks))
        for chunk in chunks
    ]
    return merge_chunk_summaries(
        transcript,
        chunk_summaries,
        config=config,
        completion_fn=completion_fn,
        merge_input_token_limit=merge_input_token_limit,
        token_counter=token_counter,
    )


def summarize_transcript_batch(
    video_summaries: list[VideoSummary],
    *,
    mode: str,
    provider: str | None = None,
    model: str | None = None,
    base_url: str | None = None,
    api_key: str | None = None,
    title: str | None = None,
    aggregate_input_token_limit: int = 3200,
    completion_fn: CompletionFn | None = None,
    token_counter: Callable[[str], int] | None = None,
) -> AggregateSummary:
    if mode not in {"selection", "channel"}:
        raise ValueError("mode must be either 'selection' or 'channel'.")
    if not video_summaries:
        raise ValueError("At least one video summary is required.")

    config = resolve_ai_provider_config(provider=provider, model=model, base_url=base_url, api_key=api_key)
    token_counter = token_counter or (lambda value: max(1, math.ceil(len(value.split()) * 1.3)))
    report_title = title or ("Selected videos summary" if mode == "selection" else "Channel summary")
    current_units = [_serialize_video_summary(summary) for summary in video_summaries]
    source_titles = [summary.title for summary in video_summaries]
    stage = MODEL_CALL_STAGE_SELECTION_AGGREGATE if mode == "selection" else MODEL_CALL_STAGE_CHANNEL_AGGREGATE

    while len(current_units) > 1 and token_counter("\n\n".join(current_units)) > aggregate_input_token_limit:
        previous_total_tokens = token_counter("\n\n".join(current_units))
        grouped_units = _group_serialized_units(current_units, max_tokens=aggregate_input_token_limit, token_counter=token_counter)
        reduced_units: list[str] = []

        for group in grouped_units:
            payload = _call_json_completion(
                config=config,
                messages=_build_aggregate_messages("\n\n".join(group), mode=mode, title=report_title, is_reduction=True),
                stage=stage,
                completion_fn=completion_fn,
            )
            reduced_units.append(
                "\n".join(
                    [
                        "Executive summary: " + " ".join(_ensure_list(payload.get("executive_summary"))),
                        "Recurring insights: " + "; ".join(_ensure_list(payload.get("key_recurring_insights"))),
                        "Topic frequency: " + "; ".join(_ensure_list(payload.get("topic_frequency"))),
                    ]
                )
            )

        next_total_tokens = token_counter("\n\n".join(reduced_units))
        if len(reduced_units) == len(current_units) and next_total_tokens >= previous_total_tokens:
            current_units = reduced_units
            break

        current_units = reduced_units

    payload = _call_json_completion(
        config=config,
        messages=_build_aggregate_messages("\n\n".join(current_units), mode=mode, title=report_title, is_reduction=False),
        stage=stage,
        completion_fn=completion_fn,
    )
    return _normalize_aggregate_payload(payload, mode=mode, title=report_title, source_titles=source_titles)
