import os
import unittest

from backend.services.background_jobs import (
    SummarizationProcessingResult,
    _build_fallback_aggregate_summary,
    run_session_processing,
    run_session_summarization,
)
from backend.services.scraper import ProcessingCancelled, ProcessingResult
from backend.services.summarizer import VideoSummary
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

    def test_run_session_processing_stores_resume_checkpoint_when_ip_block_happens(self):
        session = session_store.create(
            channel_url="https://www.youtube.com/@cspenn",
            option="videos",
            value=5,
        )

        def fake_process_fn(**kwargs):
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
                total_videos=5,
                message="Wait and resume from Video 2.",
                resume_checkpoint={
                    "reason_code": "REQUEST_BLOCKED",
                    "message": "Wait and resume from Video 2.",
                    "cooldown_seconds": 900,
                    "resume_after": "2026-04-14T18:15:00+00:00",
                    "blocked_at": "2026-04-14T18:00:00+00:00",
                    "total_videos": 5,
                    "completed_videos": 1,
                    "remaining_videos": [
                        {
                            "id": "video-2",
                            "title": "Video 2",
                            "url": "https://www.youtube.com/watch?v=video-2",
                        }
                    ],
                },
            )

        run_session_processing(session.session_id, process_fn=fake_process_fn)
        snapshot = session_store.get_snapshot(session.session_id)

        self.assertEqual(snapshot["status"], "partial_failure")
        self.assertTrue(snapshot["resume"]["can_resume"])
        self.assertEqual(snapshot["resume"]["remaining_videos"][0]["title"], "Video 2")
        self.assertEqual(snapshot["events"][-1]["message"], "Wait and resume from Video 2.")

    def test_run_session_processing_reuses_checkpoint_inputs_when_resuming(self):
        session = session_store.create(
            channel_url="https://www.youtube.com/@cspenn",
            option="videos",
            value=3,
        )
        session.add_output(
            filename="video-1.en.txt",
            path=os.path.join("transcriptions", "@cspenn_transcriptions_txt", "video-1.en.txt"),
            title="Video 1",
            source_id="video-1",
        )
        session.record_progress(current=1, total=3, video_title="Video 1", message="Processed 1/3 transcript(s).")
        session.set_resume_checkpoint(
            reason_code="REQUEST_BLOCKED",
            message="Resume from Video 2.",
            cooldown_seconds=900,
            resume_after="2026-04-14T18:15:00+00:00",
            blocked_at="2026-04-14T18:00:00+00:00",
            total_videos=3,
            completed_videos=1,
            remaining_videos=[
                {
                    "id": "video-2",
                    "title": "Video 2",
                    "url": "https://www.youtube.com/watch?v=video-2",
                }
            ],
        )
        captured = {}

        def fake_process_fn(**kwargs):
            captured["seed_videos"] = kwargs["seed_videos"]
            captured["preserve_existing_outputs"] = kwargs["preserve_existing_outputs"]
            captured["progress_offset"] = kwargs["progress_offset"]
            captured["progress_total"] = kwargs["progress_total"]
            kwargs["output_callback"](
                {
                    "filename": "video-2.en.txt",
                    "path": os.path.join("transcriptions", "@cspenn_transcriptions_txt", "video-2.en.txt"),
                    "title": "Video 2",
                    "kind": "transcript",
                }
            )
            return ProcessingResult(
                output_dir=os.path.join("transcriptions", "@cspenn_transcriptions_txt"),
                saved_transcripts=1,
                total_videos=3,
                message="Resumed successfully.",
            )

        run_session_processing(session.session_id, process_fn=fake_process_fn)
        snapshot = session_store.get_snapshot(session.session_id)

        self.assertEqual(snapshot["status"], "done")
        self.assertFalse(snapshot["resume"]["can_resume"])
        self.assertEqual(captured["progress_offset"], 1)
        self.assertEqual(captured["progress_total"], 3)
        self.assertTrue(captured["preserve_existing_outputs"])
        self.assertEqual(captured["seed_videos"][0]["title"], "Video 2")
        self.assertTrue(snapshot["run_context"]["is_resume_run"])
        self.assertEqual(snapshot["run_context"]["completed_videos_before_resume"], 1)

    def test_run_session_processing_filters_out_already_saved_videos_during_resume(self):
        session = session_store.create(
            channel_url="https://www.youtube.com/@cspenn",
            option="videos",
            value=4,
        )
        session.add_output(
            filename="video-1.en.txt",
            path=os.path.join("transcriptions", "@cspenn_transcriptions_txt", "video-1.en.txt"),
            title="Video 1",
            source_id="video-1",
        )
        session.add_output(
            filename="video-2.en.txt",
            path=os.path.join("transcriptions", "@cspenn_transcriptions_txt", "video-2.en.txt"),
            title="Video 2",
            source_id="video-2",
        )
        session.record_progress(current=2, total=4, video_title="Video 2", message="Processed 2/4 transcript(s).")
        session.set_resume_checkpoint(
            reason_code="REQUEST_BLOCKED",
            message="Resume from Video 3.",
            cooldown_seconds=1800,
            resume_after="2026-04-14T18:30:00+00:00",
            blocked_at="2026-04-14T18:00:00+00:00",
            total_videos=4,
            completed_videos=2,
            remaining_videos=[
                {
                    "id": "video-2",
                    "title": "Video 2",
                    "url": "https://www.youtube.com/watch?v=video-2",
                },
                {
                    "id": "video-3",
                    "title": "Video 3",
                    "url": "https://www.youtube.com/watch?v=video-3",
                },
            ],
        )
        captured = {}

        def fake_process_fn(**kwargs):
            captured["seed_videos"] = kwargs["seed_videos"]
            return ProcessingResult(
                output_dir=os.path.join("transcriptions", "@cspenn_transcriptions_txt"),
                saved_transcripts=0,
                total_videos=4,
                message="Resume probe prepared.",
            )

        run_session_processing(session.session_id, process_fn=fake_process_fn)

        self.assertEqual(len(captured["seed_videos"]), 1)
        self.assertEqual(captured["seed_videos"][0]["id"], "video-3")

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

    def test_fallback_aggregate_summary_is_user_facing(self):
        summary = _build_fallback_aggregate_summary(
            [
                VideoSummary(
                    filename="a.en.txt",
                    title="Video A",
                    publish_date=None,
                    duration_text=None,
                    overview="The video explains how to connect AI discovery with measurable marketing outcomes.",
                    key_topics=["Answer Engine Optimization", "CRM attribution"],
                    main_insights=["Add source fields to forms so AI referrals can be tracked."],
                    notable_quotes=[],
                    tags=[],
                )
            ],
            mode="channel",
            title="Channel summary",
        )

        self.assertIn("summarizes 1 video", summary.executive_summary[0])
        self.assertNotIn("aggregate model response", summary.executive_summary[0])
        self.assertIn("Answer Engine Optimization", summary.topic_frequency[0])
        self.assertEqual(summary.video_index[0].title, "Video A")


if __name__ == "__main__":
    unittest.main()
