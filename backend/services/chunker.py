from __future__ import annotations

import os
import re
from dataclasses import dataclass


DEFAULT_TOKEN_ENCODING = "cl100k_base"


class ChunkingDependencyError(RuntimeError):
    """Raised when chunking dependencies are unavailable."""


@dataclass(frozen=True)
class TextChunk:
    index: int
    text: str
    token_count: int


def _normalize_text(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip()


def determine_chunk_size_tokens(*, provider: str | None = None, model: str | None = None, env_getter=os.getenv) -> int:
    override = (env_getter("CHUNK_SIZE_TOKENS") or "").strip()
    if override:
        try:
            parsed_override = int(override)
        except ValueError as error:
            raise ValueError("CHUNK_SIZE_TOKENS must be an integer.") from error

        if parsed_override <= 0:
            raise ValueError("CHUNK_SIZE_TOKENS must be greater than zero.")

        return parsed_override

    normalized_provider = (provider or "ollama").strip().lower()
    normalized_model = (model or "").strip().lower()

    if normalized_provider == "groq" or "70b" in normalized_model:
        return 12000

    if "14b" in normalized_model:
        return 6000

    smaller_model_match = re.search(r"(\d+(?:\.\d+)?)b", normalized_model)
    if normalized_provider == "ollama" and smaller_model_match is not None and float(smaller_model_match.group(1)) <= 8:
        return 1000

    if smaller_model_match is not None and float(smaller_model_match.group(1)) <= 8:
        return 4000

    return 6000


def get_token_encoder(*, model: str | None = None, encoding_name: str = DEFAULT_TOKEN_ENCODING):
    try:
        import tiktoken
    except ImportError as error:
        raise ChunkingDependencyError(
            "The tiktoken package is not installed. Run `pip install -r requirements.txt`."
        ) from error

    if model:
        try:
            return tiktoken.encoding_for_model(model)
        except KeyError:
            pass

    return tiktoken.get_encoding(encoding_name)


def count_tokens(text: str, *, model: str | None = None, encoding_name: str = DEFAULT_TOKEN_ENCODING) -> int:
    normalized = _normalize_text(text)
    if not normalized:
        return 0

    encoder = get_token_encoder(model=model, encoding_name=encoding_name)
    return len(encoder.encode(normalized))


def ensure_sentence_tokenizer_available(download_fn=None, find_fn=None):
    try:
        import nltk
    except ImportError as error:
        raise ChunkingDependencyError("The nltk package is not installed. Run `pip install -r requirements.txt`.") from error

    download_fn = download_fn or nltk.download
    find_fn = find_fn or nltk.data.find
    candidate_resources = (
        ("tokenizers/punkt_tab/english/", "punkt_tab"),
        ("tokenizers/punkt/english.pickle", "punkt"),
    )

    for resource_path, _package_name in candidate_resources:
        try:
            find_fn(resource_path)
            return
        except LookupError:
            continue

    for resource_path, package_name in candidate_resources:
        download_fn(package_name, quiet=True)
        try:
            find_fn(resource_path)
            return
        except LookupError:
            continue

    raise ChunkingDependencyError(
        "NLTK sentence tokenizer data is unavailable. Download `punkt_tab` with nltk.download('punkt_tab')."
    )


def split_sentences(text: str, *, sentence_splitter=None) -> list[str]:
    normalized_text = _normalize_text(text)
    if not normalized_text:
        return []

    if sentence_splitter is None:
        ensure_sentence_tokenizer_available()
        try:
            from nltk.tokenize import sent_tokenize
        except ImportError as error:
            raise ChunkingDependencyError(
                "The nltk package is not installed. Run `pip install -r requirements.txt`."
            ) from error

        sentence_splitter = sent_tokenize

    sentences = [_normalize_text(sentence) for sentence in sentence_splitter(normalized_text)]
    sentences = [sentence for sentence in sentences if sentence]
    return sentences or [normalized_text]


def _split_oversized_segment(segment: str, *, max_tokens: int, token_counter) -> list[str]:
    words = [word for word in segment.split(" ") if word]
    if not words:
        return []

    parts: list[str] = []
    current_words: list[str] = []

    for word in words:
        candidate_words = [*current_words, word]
        candidate_text = " ".join(candidate_words)

        if current_words and token_counter(candidate_text) > max_tokens:
            parts.append(" ".join(current_words))
            current_words = [word]
            continue

        if not current_words and token_counter(candidate_text) > max_tokens:
            parts.append(word)
            current_words = []
            continue

        current_words = candidate_words

    if current_words:
        parts.append(" ".join(current_words))

    return parts


def chunk_text(
    text: str,
    *,
    chunk_size_tokens: int | None = None,
    provider: str | None = None,
    model: str | None = None,
    encoding_name: str = DEFAULT_TOKEN_ENCODING,
    sentence_splitter=None,
    token_counter=None,
) -> list[TextChunk]:
    normalized_text = _normalize_text(text)
    if not normalized_text:
        return []

    if chunk_size_tokens is not None and chunk_size_tokens <= 0:
        raise ValueError("chunk_size_tokens must be greater than zero.")

    max_tokens = chunk_size_tokens if chunk_size_tokens is not None else determine_chunk_size_tokens(
        provider=provider,
        model=model,
    )
    token_counter = token_counter or (
        lambda value: count_tokens(value, model=model, encoding_name=encoding_name)
    )

    chunks: list[str] = []
    current_segments: list[str] = []

    for sentence in split_sentences(normalized_text, sentence_splitter=sentence_splitter):
        if token_counter(sentence) > max_tokens:
            if current_segments:
                chunks.append(" ".join(current_segments))
                current_segments = []

            chunks.extend(_split_oversized_segment(sentence, max_tokens=max_tokens, token_counter=token_counter))
            continue

        candidate_segments = [*current_segments, sentence]
        candidate_text = " ".join(candidate_segments)

        if current_segments and token_counter(candidate_text) > max_tokens:
            chunks.append(" ".join(current_segments))
            current_segments = [sentence]
            continue

        current_segments = candidate_segments

    if current_segments:
        chunks.append(" ".join(current_segments))

    return [
        TextChunk(index=index, text=chunk, token_count=token_counter(chunk))
        for index, chunk in enumerate(chunks, start=1)
    ]
