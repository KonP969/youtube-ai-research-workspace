import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import app as app_module
from backend.services.background_jobs import run_session_processing
from backend.services.incident_log import read_incidents
from backend.services.scraper import ProcessingResult
from backend.state.session_store import session_store


class IncidentLogTests(unittest.TestCase):
    def setUp(self):
        session_store.clear()

    def tearDown(self):
        session_store.clear()

    def test_resume_session_logs_attempt_and_start(self):
        session = session_store.create(
            channel_url="https://www.youtube.com/@cspenn",
            option="videos",
            value=5,
        )
        blocked_at = (datetime.now(timezone.utc) - timedelta(minutes=20)).isoformat()
        session.set_resume_checkpoint(
            reason_code="REQUEST_BLOCKED",
            message="Resume later.",
            cooldown_seconds=900,
            resume_after=(datetime.now(timezone.utc) - timedelta(minutes=5)).isoformat(),
            blocked_at=blocked_at,
            total_videos=5,
            completed_videos=2,
            remaining_videos=[
                {
                    "id": "video-3",
                    "title": "Video 3",
                    "url": "https://www.youtube.com/watch?v=video-3",
                }
            ],
            block_count=1,
            risk_level="medium",
            suggested_max_videos=6,
        )
        session.mark_done(output_dir=os.path.join("transcriptions", "@cspenn_transcriptions_txt"), message="Blocked")

        with tempfile.TemporaryDirectory() as tmpdir, patch.dict(
            os.environ,
            {"YT_INCIDENT_LOG_PATH": os.path.join(tmpdir, "incidents.jsonl")},
            clear=False,
        ), patch("app.start_session_processing") as start_mock:
            with app_module.app.test_request_context(f"/api/resume/{session.session_id}", method="POST"):
                response, status_code = app_module.resume_session(session.session_id)

            self.assertEqual(status_code, 202)
            self.assertEqual(response.get_json()["status"], "accepted")
            start_mock.assert_called_once_with(session.session_id)

            records = read_incidents()

        self.assertEqual([record["event_type"] for record in records], ["resume_requested", "resume_started"])
        self.assertEqual(records[0]["block_id"], f"{session.session_id}:{blocked_at}")
        self.assertGreater(records[0]["seconds_since_block"], 0)

    def test_resume_session_logs_cooldown_rejection(self):
        session = session_store.create(
            channel_url="https://www.youtube.com/@cspenn",
            option="videos",
            value=5,
        )
        session.set_resume_checkpoint(
            reason_code="REQUEST_BLOCKED",
            message="Resume later.",
            cooldown_seconds=900,
            resume_after=(datetime.now(timezone.utc) + timedelta(minutes=5)).isoformat(),
            blocked_at=datetime.now(timezone.utc).isoformat(),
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
        )
        session.mark_done(output_dir=os.path.join("transcriptions", "@cspenn_transcriptions_txt"), message="Blocked")

        with tempfile.TemporaryDirectory() as tmpdir, patch.dict(
            os.environ,
            {"YT_INCIDENT_LOG_PATH": os.path.join(tmpdir, "incidents.jsonl")},
            clear=False,
        ):
            with app_module.app.test_request_context(f"/api/resume/{session.session_id}", method="POST"):
                response, status_code = app_module.resume_session(session.session_id)

            self.assertEqual(status_code, 409)
            self.assertEqual(response.get_json()["code"], "COOLDOWN_ACTIVE")
            records = read_incidents()

        self.assertEqual(
            [record["event_type"] for record in records],
            ["resume_requested", "resume_rejected_cooldown"],
        )
        self.assertGreater(records[1]["remaining_cooldown_seconds"], 0)

    def test_run_session_processing_logs_request_block_and_reblock_on_resume(self):
        session = session_store.create(
            channel_url="https://www.youtube.com/@cspenn",
            option="videos",
            value=3,
        )
        original_blocked_at = (datetime.now(timezone.utc) - timedelta(hours=3)).isoformat()
        session.add_output(
            filename="video-1.en.txt",
            path=os.path.join("transcriptions", "@cspenn_transcriptions_txt", "video-1.en.txt"),
            title="Video 1",
            source_id="video-1",
        )
        session.set_resume_checkpoint(
            reason_code="REQUEST_BLOCKED",
            message="Resume from Video 2.",
            cooldown_seconds=7200,
            resume_after=(datetime.now(timezone.utc) - timedelta(hours=1)).isoformat(),
            blocked_at=original_blocked_at,
            total_videos=3,
            completed_videos=1,
            remaining_videos=[
                {
                    "id": "video-2",
                    "title": "Video 2",
                    "url": "https://www.youtube.com/watch?v=video-2",
                }
            ],
            block_count=1,
            risk_level="high",
            suggested_max_videos=5,
        )
        session.mark_done(output_dir=os.path.join("transcriptions", "@cspenn_transcriptions_txt"), message="Blocked")

        new_blocked_at = datetime.now(timezone.utc).isoformat()

        def fake_process_fn(**kwargs):
            return ProcessingResult(
                output_dir=os.path.join("transcriptions", "@cspenn_transcriptions_txt"),
                saved_transcripts=0,
                total_videos=3,
                message="Blocked again.",
                resume_checkpoint={
                    "reason_code": "REQUEST_BLOCKED",
                    "message": "Blocked again.",
                    "cooldown_seconds": 28800,
                    "resume_after": (datetime.now(timezone.utc) + timedelta(hours=8)).isoformat(),
                    "blocked_at": new_blocked_at,
                    "total_videos": 3,
                    "completed_videos": 1,
                    "remaining_videos": [
                        {
                            "id": "video-2",
                            "title": "Video 2",
                            "url": "https://www.youtube.com/watch?v=video-2",
                        }
                    ],
                    "block_count": 2,
                    "risk_level": "critical",
                    "suggested_max_videos": 3,
                    "resume_strategy": "probe_then_continue",
                    "original_error_message": "YouTube is blocking requests from your IP",
                },
            )

        with tempfile.TemporaryDirectory() as tmpdir, patch.dict(
            os.environ,
            {"YT_INCIDENT_LOG_PATH": os.path.join(tmpdir, "incidents.jsonl")},
            clear=False,
        ):
            run_session_processing(session.session_id, process_fn=fake_process_fn)
            records = read_incidents()

        self.assertEqual(
            [record["event_type"] for record in records],
            ["request_blocked", "resume_blocked_again"],
        )
        self.assertEqual(records[0]["block_id"], f"{session.session_id}:{new_blocked_at}")
        self.assertEqual(records[1]["block_id"], f"{session.session_id}:{original_blocked_at}")
        self.assertEqual(records[1]["new_block_id"], f"{session.session_id}:{new_blocked_at}")

    def test_run_session_processing_logs_successful_resume_outcome(self):
        session = session_store.create(
            channel_url="https://www.youtube.com/@cspenn",
            option="videos",
            value=3,
        )
        blocked_at = (datetime.now(timezone.utc) - timedelta(hours=2)).isoformat()
        session.add_output(
            filename="video-1.en.txt",
            path=os.path.join("transcriptions", "@cspenn_transcriptions_txt", "video-1.en.txt"),
            title="Video 1",
            source_id="video-1",
        )
        session.set_resume_checkpoint(
            reason_code="REQUEST_BLOCKED",
            message="Resume from Video 2.",
            cooldown_seconds=7200,
            resume_after=(datetime.now(timezone.utc) - timedelta(minutes=5)).isoformat(),
            blocked_at=blocked_at,
            total_videos=3,
            completed_videos=1,
            remaining_videos=[
                {
                    "id": "video-2",
                    "title": "Video 2",
                    "url": "https://www.youtube.com/watch?v=video-2",
                }
            ],
            block_count=1,
            risk_level="high",
            suggested_max_videos=5,
        )
        session.mark_done(output_dir=os.path.join("transcriptions", "@cspenn_transcriptions_txt"), message="Blocked")

        def fake_process_fn(**kwargs):
            return ProcessingResult(
                output_dir=os.path.join("transcriptions", "@cspenn_transcriptions_txt"),
                saved_transcripts=1,
                total_videos=3,
                message="Resumed successfully.",
            )

        with tempfile.TemporaryDirectory() as tmpdir, patch.dict(
            os.environ,
            {"YT_INCIDENT_LOG_PATH": os.path.join(tmpdir, "incidents.jsonl")},
            clear=False,
        ):
            run_session_processing(session.session_id, process_fn=fake_process_fn)
            records = read_incidents()

        self.assertEqual([record["event_type"] for record in records], ["resume_succeeded"])
        self.assertEqual(records[0]["block_id"], f"{session.session_id}:{blocked_at}")
        self.assertEqual(records[0]["newly_completed_videos"], 1)


if __name__ == "__main__":
    unittest.main()
