from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.services.summarizer import (  # noqa: E402
    load_transcript_document,
    summarize_transcript_batch,
    summarize_video_transcript,
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run a local Ollama summarization smoke test.")
    parser.add_argument("paths", nargs="+", help="Transcript .txt files to summarize.")
    parser.add_argument("--model", default="llama3.2:latest")
    parser.add_argument("--base-url", default="http://localhost:11434/v1")
    parser.add_argument("--chunk-size", type=int, default=500)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    summaries = []

    for raw_path in args.paths:
        transcript = load_transcript_document(raw_path)
        summary = summarize_video_transcript(
            transcript,
            provider="ollama",
            model=args.model,
            base_url=args.base_url,
            chunk_size_tokens=args.chunk_size,
        )
        summaries.append(summary)
        print(
            json.dumps(
                {
                    "title": summary.title,
                    "chunks": len(summary.chunk_summaries),
                    "overview": summary.overview[:240],
                },
                ensure_ascii=False,
            )
        )

    if len(summaries) > 1:
        aggregate = summarize_transcript_batch(
            summaries,
            mode="selection",
            provider="ollama",
            model=args.model,
            base_url=args.base_url,
        )
        print(
            json.dumps(
                {
                    "aggregate": aggregate.title,
                    "source_count": len(aggregate.source_titles),
                    "executive_summary": aggregate.executive_summary[:3],
                },
                ensure_ascii=False,
            )
        )

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
