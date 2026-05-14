import os
import tempfile
import unittest

from backend.state.session_store import SessionStatus, SessionStore


class SessionStoreTests(unittest.TestCase):
    def setUp(self):
        self.store = SessionStore()

    def test_create_session_starts_queued_with_metadata(self):
        session = self.store.create(
            channel_url="https://www.youtube.com/@cspenn",
            option="videos",
            value=5,
            language="en",
            consolidate=True,
        )

        snapshot = self.store.get_snapshot(session.session_id)

        self.assertIsNotNone(snapshot)
        self.assertEqual(snapshot["status"], SessionStatus.QUEUED.value)
        self.assertEqual(snapshot["channel_url"], "https://www.youtube.com/@cspenn")
        self.assertEqual(snapshot["option"], "videos")
        self.assertEqual(snapshot["value"], 5)
        self.assertTrue(snapshot["consolidate"])
        self.assertFalse(snapshot["cancel_requested"])

    def test_session_can_track_progress_outputs_and_partial_failure(self):
        session = self.store.create(
            channel_url="https://www.youtube.com/@cspenn",
            option="months",
            value=3,
        )

        session.mark_running(total=4, message="Started")
        session.record_progress(current=1, video_title="Video 1")
        session.add_output(
            filename="video-1.en.txt",
            path=os.path.join("transcriptions", "@cspenn_transcriptions_txt", "video-1.en.txt"),
            title="Video 1",
        )
        session.add_video_error(
            code="NO_SUBTITLES",
            title="Video 2",
            message="No subtitles",
            retriable=False,
            url="https://youtu.be/xyz",
        )
        session.mark_done(
            output_dir=os.path.join("transcriptions", "@cspenn_transcriptions_txt"),
            message="Finished with some failures",
        )

        snapshot = self.store.get_snapshot(session.session_id)

        self.assertEqual(snapshot["status"], SessionStatus.PARTIAL_FAILURE.value)
        self.assertEqual(snapshot["current"], 1)
        self.assertEqual(snapshot["total"], 4)
        self.assertEqual(snapshot["output_dir"], os.path.join("transcriptions", "@cspenn_transcriptions_txt"))
        self.assertEqual(len(snapshot["outputs"]), 1)
        self.assertEqual(len(snapshot["video_errors"]), 1)
        self.assertEqual(snapshot["video_errors"][0]["code"], "NO_SUBTITLES")
        self.assertEqual(snapshot["events"][-1]["status"], SessionStatus.PARTIAL_FAILURE.value)

    def test_session_can_be_marked_failed(self):
        session = self.store.create(
            channel_url="https://www.youtube.com/@cspenn",
            option="videos",
            value=2,
        )

        session.mark_failed("yt-dlp timeout", code="TIMEOUT", retriable=True)
        snapshot = self.store.get_snapshot(session.session_id)

        self.assertEqual(snapshot["status"], SessionStatus.FAILED.value)
        self.assertEqual(snapshot["error"], "yt-dlp timeout")
        self.assertEqual(snapshot["error_info"]["code"], "TIMEOUT")
        self.assertEqual(snapshot["events"][-1]["message"], "yt-dlp timeout")

    def test_session_can_be_cancelled(self):
        session = self.store.create(
            channel_url="https://www.youtube.com/@cspenn",
            option="videos",
            value=2,
        )

        self.store.request_cancel(session.session_id)
        self.store.mark_cancelled(
            session.session_id,
            output_dir=os.path.join("transcriptions", "@cspenn_transcriptions_txt"),
        )
        snapshot = self.store.get_snapshot(session.session_id)

        self.assertEqual(snapshot["status"], SessionStatus.CANCELLED.value)
        self.assertFalse(snapshot["cancel_requested"])
        self.assertEqual(snapshot["error_info"]["code"], "CANCELLED")
        self.assertEqual(snapshot["output_dir"], os.path.join("transcriptions", "@cspenn_transcriptions_txt"))

    def test_session_starts_with_idle_summarization_state(self):
        session = self.store.create(
            channel_url="https://www.youtube.com/@cspenn",
            option="videos",
            value=2,
        )

        snapshot = self.store.get_snapshot(session.session_id)

        self.assertEqual(snapshot["summarization"]["status"], "idle")
        self.assertEqual(snapshot["summarization"]["stage"], "idle")
        self.assertEqual(snapshot["summarization"]["outputs"], [])

    def test_session_can_track_summarization_progress_and_outputs(self):
        session = self.store.create(
            channel_url="https://www.youtube.com/@cspenn",
            option="videos",
            value=2,
        )

        session.queue_summarization(
            mode="selection",
            provider="ollama",
            model="qwen2.5:14b",
            request_id="sum-123",
            target_filenames=["video-1.en.txt", "video-2.en.txt"],
            total_videos=2,
        )
        session.mark_summarization_running(message="Started summarization")
        session.record_summarization_progress(
            event="chunk_processed",
            stage="summarizing",
            current_video=1,
            total_videos=2,
            current_chunk=2,
            total_chunks=4,
            video_title="Video 1",
            message="Processed chunk 2/4",
        )
        session.add_summarization_output(
            filename="summary_selection_20260405.md",
            path=os.path.join("transcriptions", "@cspenn_transcriptions_txt", "summary_selection_20260405.md"),
            title="Selection summary report",
            kind="summary_md",
        )
        session.mark_summarization_done(message="Summary ready")

        snapshot = self.store.get_snapshot(session.session_id)

        self.assertEqual(snapshot["summarization"]["status"], "done")
        self.assertEqual(snapshot["summarization"]["completed_outputs"], 1)
        self.assertEqual(snapshot["summarization"]["events"][0]["event"], "summarization_started")
        self.assertEqual(snapshot["summarization"]["events"][-1]["event"], "summarization_done")
        self.assertEqual(snapshot["outputs"][-1]["kind"], "summary_md")

    def test_session_can_store_resume_checkpoint_and_expose_it_in_snapshot(self):
        session = self.store.create(
            channel_url="https://www.youtube.com/@cspenn",
            option="videos",
            value=5,
        )
        session.add_output(
            filename="video-1.en.txt",
            path=os.path.join("transcriptions", "@cspenn_transcriptions_txt", "video-1.en.txt"),
            title="Video 1",
            source_id="video-1",
        )
        session.set_resume_checkpoint(
            reason_code="REQUEST_BLOCKED",
            message="Wait 15 minutes and resume.",
            cooldown_seconds=900,
            resume_after="2026-04-14T18:15:00+00:00",
            blocked_at="2026-04-14T18:00:00+00:00",
            total_videos=5,
            completed_videos=1,
            remaining_videos=[
                {
                    "id": "video-2",
                    "title": "Video 2",
                    "url": "https://www.youtube.com/watch?v=video-2",
                }
            ],
            block_count=1,
            risk_level="medium",
            suggested_max_videos=6,
            warning_message="Cooldown is estimated.",
            resume_strategy="probe_then_continue",
            original_error_message="YouTube is blocking requests from your IP",
        )
        session.mark_done(
            output_dir=os.path.join("transcriptions", "@cspenn_transcriptions_txt"),
            message="Blocked by YouTube. Resume later.",
        )

        snapshot = self.store.get_snapshot(session.session_id)

        self.assertEqual(snapshot["status"], SessionStatus.PARTIAL_FAILURE.value)
        self.assertTrue(snapshot["resume"]["can_resume"])
        self.assertEqual(snapshot["resume"]["reason_code"], "REQUEST_BLOCKED")
        self.assertEqual(snapshot["resume"]["completed_videos"], 1)
        self.assertEqual(snapshot["resume"]["remaining_videos"][0]["title"], "Video 2")
        self.assertEqual(snapshot["resume"]["block_count"], 1)
        self.assertEqual(snapshot["resume"]["risk_level"], "medium")
        self.assertEqual(snapshot["outputs"][0]["source_id"], "video-1")

    def test_resume_checkpoint_is_restored_after_store_restart(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            store_path = os.path.join(tmpdir, "session-store.json")
            first_store = SessionStore(storage_path=store_path)
            session = first_store.create(
                channel_url="https://www.youtube.com/@aiadvantage",
                option="videos",
                value=25,
                consolidate=True,
            )

            first_store.add_output(
                session.session_id,
                filename="video-1.en.txt",
                path=os.path.join("transcriptions", "@aiadvantage_transcriptions_txt", "video-1.en.txt"),
                title="Video 1",
                source_id="video-1",
            )
            first_store.set_resume_checkpoint(
                session.session_id,
                reason_code="REQUEST_BLOCKED",
                message="Wait 2 hours and resume from Video 23.",
                cooldown_seconds=7200,
                resume_after="2026-04-21T20:53:56.286394+00:00",
                blocked_at="2026-04-21T18:53:56.286394+00:00",
                total_videos=25,
                completed_videos=22,
                remaining_videos=[
                    {
                        "id": "NxuPRvgP6Q8",
                        "title": "I Paid $1000 to Test Clawdbot (So You Don't Have To)",
                        "url": "https://www.youtube.com/watch?v=NxuPRvgP6Q8",
                    },
                    {
                        "id": "rYLWrh6vSMs",
                        "title": "Claude is Officially Better Than ChatGPT & More AI News You Can Use",
                        "url": "https://www.youtube.com/watch?v=rYLWrh6vSMs",
                    },
                ],
                block_count=1,
                risk_level="high",
                suggested_max_videos=8,
                warning_message="Cooldown is estimated.",
                resume_strategy="probe_then_continue",
                original_error_message="YouTube is blocking requests from your IP",
            )
            first_store.mark_done(
                session.session_id,
                output_dir=os.path.join("transcriptions", "@aiadvantage_transcriptions_txt"),
                message="Blocked by YouTube. Resume later.",
            )

            second_store = SessionStore(storage_path=store_path)
            snapshot = second_store.get_snapshot(session.session_id)

        self.assertIsNotNone(snapshot)
        self.assertEqual(snapshot["status"], SessionStatus.PARTIAL_FAILURE.value)
        self.assertTrue(snapshot["resume"]["can_resume"])
        self.assertEqual(snapshot["resume"]["completed_videos"], 22)
        self.assertEqual(snapshot["resume"]["remaining_videos"][0]["id"], "NxuPRvgP6Q8")
        self.assertEqual(snapshot["resume"]["suggested_max_videos"], 8)
        self.assertTrue(snapshot["consolidate"])


if __name__ == "__main__":
    unittest.main()
