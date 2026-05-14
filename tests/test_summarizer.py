import tempfile
import unittest
from pathlib import Path

from backend.services.summarizer import (
    MODEL_CALL_STAGE_CHANNEL_AGGREGATE,
    MODEL_CALL_STAGE_CHUNK,
    MODEL_CALL_STAGE_SELECTION_AGGREGATE,
    MODEL_CALL_STAGE_VIDEO_MERGE,
    TranscriptDocument,
    load_transcript_document,
    summarize_transcript_batch,
    summarize_video_transcript,
)


def fake_sentence_splitter(text):
    return [part.strip() for part in text.split("|") if part.strip()]


def fake_token_counter(text):
    return len(text.split())


def make_video_completion_fn():
    def completion_fn(*, stage, messages, config):
        if stage == MODEL_CALL_STAGE_CHUNK:
            content = messages[-1]["content"]
            chunk_match = "Chunk 1 of" if "Chunk 1 of" in content else "Chunk 2 of" if "Chunk 2 of" in content else "Chunk"
            return (
                "{"
                f"\"summary\": \"{chunk_match} summary\", "
                "\"key_topics\": [\"Topic\"], "
                "\"insights\": [\"Insight\"], "
                "\"quotes\": [\"Quote\"], "
                "\"tags\": [\"tag\"]"
                "}"
            )

        if stage == MODEL_CALL_STAGE_VIDEO_MERGE:
            return (
                "{"
                "\"overview\": \"Video overview\", "
                "\"key_topics\": [\"Topic\"], "
                "\"main_insights\": [\"Insight\"], "
                "\"notable_quotes\": [\"Quote\"], "
                "\"tags\": [\"tag\"]"
                "}"
            )

        raise AssertionError(f"Unexpected stage: {stage}")

    return completion_fn


class SummarizerTests(unittest.TestCase):
    def test_load_transcript_document_infers_title_from_file_content(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            path = Path(tmpdir) / "demo.en.txt"
            path.write_text("Title: Demo Video\n\nHello world", encoding="utf-8")

            document = load_transcript_document(str(path))

        self.assertEqual(document.filename, "demo.en.txt")
        self.assertEqual(document.title, "Demo Video")
        self.assertIn("Hello world", document.content)

    def test_summarize_video_transcript_runs_chunk_then_merge_flow(self):
        transcript = TranscriptDocument(
            filename="demo.en.txt",
            title="Demo Video",
            content="first chunk text|second chunk text",
        )
        stage_calls = []
        chunk_counter = {"value": 0}

        def completion_fn(*, stage, messages, config):
            stage_calls.append(stage)

            if stage == MODEL_CALL_STAGE_CHUNK:
                chunk_counter["value"] += 1
                return (
                    "{"
                    f"\"summary\": \"Chunk {chunk_counter['value']} summary\", "
                    f"\"key_topics\": [\"Topic {chunk_counter['value']}\"], "
                    f"\"insights\": [\"Insight {chunk_counter['value']}\"], "
                    f"\"quotes\": [\"Quote {chunk_counter['value']}\"], "
                    f"\"tags\": [\"tag-{chunk_counter['value']}\"]"
                    "}"
                )

            if stage == MODEL_CALL_STAGE_VIDEO_MERGE:
                self.assertIn("Chunk 1/2", messages[-1]["content"])
                return (
                    "{"
                    "\"overview\": \"Final overview\", "
                    "\"key_topics\": [\"Topic A\", \"Topic B\"], "
                    "\"main_insights\": [\"Insight A\"], "
                    "\"notable_quotes\": [\"Quote A\"], "
                    "\"tags\": [\"education\"]"
                    "}"
                )

            self.fail(f"Unexpected stage: {stage}")

        summary = summarize_video_transcript(
            transcript,
            provider="ollama",
            model="qwen2.5:14b",
            chunk_size_tokens=3,
            completion_fn=completion_fn,
            sentence_splitter=fake_sentence_splitter,
            token_counter=fake_token_counter,
        )

        self.assertEqual(stage_calls, [MODEL_CALL_STAGE_CHUNK, MODEL_CALL_STAGE_CHUNK, MODEL_CALL_STAGE_VIDEO_MERGE])
        self.assertEqual(summary.title, "Demo Video")
        self.assertEqual(summary.overview, "Final overview")
        self.assertEqual(len(summary.chunk_summaries), 2)
        self.assertEqual(summary.key_topics, ["Topic A", "Topic B"])

    def test_summarize_video_transcript_disables_qwen3_thinking(self):
        transcript = TranscriptDocument(
            filename="demo.en.txt",
            title="Demo Video",
            content="single chunk text",
        )

        def completion_fn(*, stage, messages, config):
            self.assertTrue(messages[0]["content"].startswith("/no_think\n"))

            if stage == MODEL_CALL_STAGE_CHUNK:
                return (
                    "{"
                    "\"summary\": \"Chunk summary\", "
                    "\"key_topics\": [\"Topic\"], "
                    "\"insights\": [\"Insight\"], "
                    "\"quotes\": [], "
                    "\"tags\": []"
                    "}"
                )

            if stage == MODEL_CALL_STAGE_VIDEO_MERGE:
                return (
                    "{"
                    "\"overview\": \"Final overview\", "
                    "\"key_topics\": [\"Topic\"], "
                    "\"main_insights\": [\"Insight\"], "
                    "\"notable_quotes\": [], "
                    "\"tags\": []"
                    "}"
                )

            self.fail(f"Unexpected stage: {stage}")

        summary = summarize_video_transcript(
            transcript,
            provider="ollama",
            model="qwen3:4b",
            chunk_size_tokens=10,
            completion_fn=completion_fn,
            sentence_splitter=lambda text: [text],
            token_counter=fake_token_counter,
        )

        self.assertEqual(summary.overview, "Final overview")

    def test_summarize_video_transcript_uses_recursive_merge_when_needed(self):
        transcript = TranscriptDocument(
            filename="demo.en.txt",
            title="Recursive Demo",
            content="one two|three four|five six|seven eight",
        )
        merge_calls = []
        chunk_counter = {"value": 0}

        def completion_fn(*, stage, messages, config):
            if stage == MODEL_CALL_STAGE_CHUNK:
                chunk_counter["value"] += 1
                return (
                    "{"
                    f"\"summary\": \"Chunk {chunk_counter['value']} summary\", "
                    f"\"key_topics\": [\"Topic {chunk_counter['value']}\"], "
                    "\"insights\": [\"Insight\"], "
                    "\"quotes\": [], "
                    "\"tags\": []"
                    "}"
                )

            if stage == MODEL_CALL_STAGE_VIDEO_MERGE:
                merge_calls.append(messages[-1]["content"])
                return (
                    "{"
                    "\"overview\": \"Reduced overview\", "
                    "\"key_topics\": [\"Merged Topic\"], "
                    "\"main_insights\": [\"Merged Insight\"], "
                    "\"notable_quotes\": [], "
                    "\"tags\": [\"merged\"]"
                    "}"
                )

            self.fail(f"Unexpected stage: {stage}")

        summary = summarize_video_transcript(
            transcript,
            provider="ollama",
            model="qwen2.5:14b",
            chunk_size_tokens=2,
            merge_input_token_limit=8,
            completion_fn=completion_fn,
            sentence_splitter=fake_sentence_splitter,
            token_counter=fake_token_counter,
        )

        self.assertEqual(summary.overview, "Reduced overview")
        self.assertGreaterEqual(len(merge_calls), 3)

    def test_summarize_transcript_batch_builds_selection_report(self):
        summaries = [
            summarize_video_transcript(
                TranscriptDocument(filename="a.en.txt", title="Video A", content="one two"),
                provider="ollama",
                model="qwen2.5:14b",
                chunk_size_tokens=10,
                completion_fn=make_video_completion_fn(),
                sentence_splitter=lambda text: [text],
                token_counter=fake_token_counter,
            ),
            summarize_video_transcript(
                TranscriptDocument(filename="b.en.txt", title="Video B", content="three four"),
                provider="ollama",
                model="qwen2.5:14b",
                chunk_size_tokens=10,
                completion_fn=make_video_completion_fn(),
                sentence_splitter=lambda text: [text],
                token_counter=fake_token_counter,
            ),
        ]
        stage_calls = []

        def aggregate_completion(*, stage, messages, config):
            stage_calls.append(stage)
            return (
                "{"
                "\"executive_summary\": [\"Combined executive summary.\"], "
                "\"topic_frequency\": [\"Topic - 2 videos\"], "
                "\"content_evolution\": [\"Stayed consistent over time.\"], "
                "\"key_recurring_insights\": [\"Insight shared across videos.\"], "
                "\"video_index\": ["
                "{\"title\": \"Video A\", \"date\": \"2026-01-01\", \"one_liner\": \"A summary\"}, "
                "{\"title\": \"Video B\", \"date\": \"2026-01-02\", \"one_liner\": \"B summary\"}"
                "]"
                "}"
            )

        report = summarize_transcript_batch(
            summaries,
            mode="selection",
            provider="ollama",
            model="qwen2.5:14b",
            completion_fn=aggregate_completion,
            token_counter=fake_token_counter,
        )

        self.assertEqual(stage_calls, [MODEL_CALL_STAGE_SELECTION_AGGREGATE])
        self.assertEqual(report.mode, "selection")
        self.assertEqual(report.source_titles, ["Video A", "Video B"])
        self.assertEqual(len(report.video_index), 2)

    def test_summarize_transcript_batch_accepts_loose_aggregate_schema(self):
        summaries = [
            summarize_video_transcript(
                TranscriptDocument(filename="a.en.txt", title="Video A", content="one two"),
                provider="ollama",
                model="qwen2.5:14b",
                chunk_size_tokens=10,
                completion_fn=make_video_completion_fn(),
                sentence_splitter=lambda text: [text],
                token_counter=fake_token_counter,
            )
        ]

        def aggregate_completion(*, stage, messages, config):
            return (
                "{"
                "\"main_insights\": [\"Loose but useful aggregate insight.\"], "
                "\"topic_frequency\": {\"Topic A\": 1}, "
                "\"video_index\": [{\"title\": \"Video A\", \"source\": \"Source Video 1\"}]"
                "}"
            )

        report = summarize_transcript_batch(
            summaries,
            mode="selection",
            provider="ollama",
            model="qwen2.5:14b",
            completion_fn=aggregate_completion,
            token_counter=fake_token_counter,
        )

        self.assertEqual(report.executive_summary, ["Loose but useful aggregate insight."])
        self.assertEqual(report.topic_frequency, ["Topic A - 1"])
        self.assertEqual(report.video_index[0].one_liner, "Included in the source set.")

    def test_summarize_transcript_batch_unwraps_nested_aggregate_payload(self):
        summaries = [
            summarize_video_transcript(
                TranscriptDocument(filename="a.en.txt", title="Video A", content="one two"),
                provider="ollama",
                model="qwen2.5:14b",
                chunk_size_tokens=10,
                completion_fn=make_video_completion_fn(),
                sentence_splitter=lambda text: [text],
                token_counter=fake_token_counter,
            )
        ]

        def aggregate_completion(*, stage, messages, config):
            return (
                "{"
                "\"channel_summary\": {"
                "\"executive_summary\": \"Useful channel-level conclusion.\", "
                "\"topic_frequency\": [\"Measurement matters because it connects AI discovery to CRM outcomes.\"], "
                "\"content_evolution\": [], "
                "\"key_recurring_insights\": [\"Track source fields consistently.\"], "
                "\"video_index\": [{\"title\": \"Video A\", \"one_liner\": \"A practical measurement video.\"}]"
                "}"
                "}"
            )

        report = summarize_transcript_batch(
            summaries,
            mode="channel",
            provider="ollama",
            model="qwen2.5:14b",
            completion_fn=aggregate_completion,
            token_counter=fake_token_counter,
        )

        self.assertEqual(report.executive_summary, ["Useful channel-level conclusion."])
        self.assertEqual(
            report.topic_frequency,
            ["Measurement matters because it connects AI discovery to CRM outcomes."],
        )
        self.assertEqual(report.key_recurring_insights, ["Track source fields consistently."])

    def test_summarize_transcript_batch_uses_channel_stage(self):
        summary = summarize_video_transcript(
            TranscriptDocument(filename="demo.en.txt", title="Video A", content="one two"),
            provider="ollama",
            model="qwen2.5:14b",
            chunk_size_tokens=10,
            completion_fn=make_video_completion_fn(),
            sentence_splitter=lambda text: [text],
            token_counter=fake_token_counter,
        )
        stage_calls = []

        def aggregate_completion(*, stage, messages, config):
            stage_calls.append(stage)
            return (
                "{"
                "\"executive_summary\": [\"Channel executive summary.\"], "
                "\"topic_frequency\": [\"Topic - 1 video\"], "
                "\"content_evolution\": [\"No major shift yet.\"], "
                "\"key_recurring_insights\": [\"Core insight.\"], "
                "\"video_index\": [{\"title\": \"Video A\", \"date\": null, \"one_liner\": \"A summary\"}]"
                "}"
            )

        report = summarize_transcript_batch(
            [summary],
            mode="channel",
            provider="ollama",
            model="qwen2.5:14b",
            completion_fn=aggregate_completion,
            token_counter=fake_token_counter,
        )

        self.assertEqual(stage_calls, [MODEL_CALL_STAGE_CHANNEL_AGGREGATE])
        self.assertEqual(report.mode, "channel")
        self.assertEqual(report.video_index[0].title, "Video A")


if __name__ == "__main__":
    unittest.main()
