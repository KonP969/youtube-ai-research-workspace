import os
import unittest

from backend.services.background_jobs import run_session_processing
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


if __name__ == "__main__":
    unittest.main()
