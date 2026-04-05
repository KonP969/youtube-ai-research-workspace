import os
import unittest

from backend.services.background_jobs import SummarizationProcessingResult, run_session_processing, run_session_summarization
from backend.services.scraper import ProcessingCancelled, ProcessingResult
from backend.state.session_store import session_store


class BackgroundJobTests(unittest.TestCase):
    def setUp(self):
        session_store.clear()

    def tearDown(self):
        session_store.clear()

    def test_run_session_processing_marks_session_done_and_collects_outputs(self):
        session = session_store.create(
            channel_url="https://www.youtube.com/@cspenn",
            option="videos",
            value=2,
        )

        def fake_process_fn(**kwargs):
            kwargs["progress_callback"](
                status="processing",
                current=1,
                total=2,
                video_title="Video 1",
                message="Processed 1/2 transcript(s).",
            )
            kwargs["output_callback"](
                {
                    "filename": "video-1.en.txt",
                    "path": os.path.join("transcriptions", "@cspenn_transcriptions_txt", "video-1.en.txt"),
                    "title": "Video 1",
                    "kind": "transcript",
                }
            )
            return ProcessingResult(
                output_dir=os.path.join("transcriptions", "@cspenn_transcriptions_txt"),
                saved_transcripts=1,
                total_videos=2,
            )

        run_session_processing(session.session_id, process_fn=fake_process_fn)
        snapshot = session_store.get_snapshot(session.session_id)

        self.assertEqual(snapshot["status"], "done")
        self.assertEqual(snapshot["output_dir"], os.path.join("transcriptions", "@cspenn_transcriptions_txt"))
        self.assertEqual(len(snapshot["outputs"]), 1)
        self.assertEqual(snapshot["events"][-1]["status"], "done")

    def test_run_session_processing_marks_session_failed_on_exception(self):
        session = session_store.create(
            channel_url="https://www.youtube.com/@cspenn",
            option="videos",
            value=2,
        )

        def fake_process_fn(**kwargs):
            raise RuntimeError("yt-dlp exploded")

        run_session_processing(session.session_id, process_fn=fake_process_fn)
        snapshot = session_store.get_snapshot(session.session_id)

        self.assertEqual(snapshot["status"], "failed")
        self.assertEqual(snapshot["error"], "yt-dlp exploded")
        self.assertEqual(snapshot["error_info"]["code"], "PROCESSING_ERROR")

    def test_run_session_processing_marks_session_cancelled_when_stop_requested(self):
        session = session_store.create(
            channel_url="https://www.youtube.com/@cspenn",
            option="videos",
            value=2,
        )
        session_store.request_cancel(session.session_id)

        run_session_processing(session.session_id)
        snapshot = session_store.get_snapshot(session.session_id)

        self.assertEqual(snapshot["status"], "cancelled")
        self.assertEqual(snapshot["error_info"]["code"], "CANCELLED")

    def test_run_session_processing_marks_session_cancelled_when_process_fn_stops(self):
        session = session_store.create(
            channel_url="https://www.youtube.com/@cspenn",
            option="videos",
            value=2,
        )

        def fake_process_fn(**kwargs):
            raise ProcessingCancelled("Processing was stopped by the user.")

        run_session_processing(session.session_id, process_fn=fake_process_fn)
        snapshot = session_store.get_snapshot(session.session_id)

        self.assertEqual(snapshot["status"], "cancelled")
        self.assertEqual(snapshot["error_info"]["code"], "CANCELLED")

    def test_run_session_summarization_marks_summary_done_and_collects_outputs(self):
        session = session_store.create(
            channel_url="https://www.youtube.com/@cspenn",
            option="videos",
            value=2,
        )
        session.mark_done(output_dir=os.path.join("transcriptions", "@cspenn_transcriptions_txt"), message="Done")
        session.add_output(
            filename="video-1.en.txt",
            path=os.path.join("transcriptions", "@cspenn_transcriptions_txt", "video-1.en.txt"),
            title="Video 1",
        )
        session.queue_summarization(
            mode="single",
            provider="ollama",
            model="qwen2.5:14b",
            request_id="sum-123",
            target_filenames=["video-1.en.txt"],
            total_videos=1,
        )

        def fake_process_fn(**kwargs):
            kwargs["progress_callback"](
                event="chunk_processed",
                status="running",
                stage="summarizing",
                current_video=1,
                total_videos=1,
                current_chunk=1,
                total_chunks=1,
                video_title="Video 1",
                message="Processed chunk 1/1.",
            )
            kwargs["output_callback"](
                {
                    "filename": "summary_single_20260405.md",
                    "path": os.path.join("transcriptions", "@cspenn_transcriptions_txt", "summary_single_20260405.md"),
                    "title": "Summary report - Video 1",
                    "kind": "summary_md",
                    "status": "ready",
                }
            )
            return SummarizationProcessingResult(
                output_dir=os.path.join("transcriptions", "@cspenn_transcriptions_txt"),
                outputs=[],
                message="Generated summary output.",
            )

        run_session_summarization(session.session_id, process_fn=fake_process_fn)
        snapshot = session_store.get_snapshot(session.session_id)

        self.assertEqual(snapshot["summarization"]["status"], "done")
        self.assertEqual(snapshot["summarization"]["events"][0]["event"], "summarization_started")
        self.assertEqual(snapshot["summarization"]["events"][-1]["event"], "summarization_done")
        self.assertEqual(snapshot["outputs"][-1]["kind"], "summary_md")

    def test_run_session_summarization_marks_summary_failed_when_no_inputs_are_available(self):
        session = session_store.create(
            channel_url="https://www.youtube.com/@cspenn",
            option="videos",
            value=2,
        )
        session.mark_done(output_dir=os.path.join("transcriptions", "@cspenn_transcriptions_txt"), message="Done")
        session.queue_summarization(
            mode="channel",
            provider="ollama",
            model="qwen2.5:14b",
            request_id="sum-456",
            target_filenames=[],
            total_videos=0,
        )

        run_session_summarization(session.session_id)
        snapshot = session_store.get_snapshot(session.session_id)

        self.assertEqual(snapshot["summarization"]["status"], "failed")
        self.assertEqual(snapshot["summarization"]["error_info"]["code"], "NO_TRANSCRIPTS_SELECTED")


if __name__ == "__main__":
    unittest.main()
