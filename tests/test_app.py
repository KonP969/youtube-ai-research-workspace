import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import app as app_module
from backend.state.session_store import session_store


class FakeTranscript(list):
    def __init__(self, snippets, language_code="en"):
        super().__init__(snippets)
        self.language_code = language_code


class AppTests(unittest.TestCase):
    def setUp(self):
        session_store.clear()

    def tearDown(self):
        session_store.clear()

    def test_clean_vtt_file_removes_metadata_and_duplicates(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            vtt_path = Path(tmpdir) / "sample.vtt"
            vtt_path.write_text(
                "\n".join(
                    [
                        "WEBVTT",
                        "",
                        "00:00:00.000 --> 00:00:01.000",
                        "<c.colorE5E5E5>Hello</c>",
                        "Hello",
                        "NOTE this should go away",
                        "Kind: captions",
                        "Language: en",
                        "World",
                    ]
                ),
                encoding="utf-8",
            )

            cleaned = app_module.clean_vtt_file(str(vtt_path), "Sample")

            self.assertIn("Title: Sample", cleaned)
            self.assertIn("Hello", cleaned)
            self.assertIn("World", cleaned)
            self.assertNotIn("WEBVTT", cleaned)
            self.assertNotIn("NOTE", cleaned)
            self.assertEqual(cleaned.count("Hello"), 1)

    def test_get_channel_videos_uses_python_module_invocation_as_fallback(self):
        completed = Mock(returncode=0, stdout="id1\tTitle One\nid2\tTitle Two\n", stderr="")

        with patch("app.shutil.which", return_value=None), patch(
            "backend.services.scraper.os.path.isfile",
            return_value=False,
        ), patch("app.subprocess.run", return_value=completed) as run_mock:
            videos = app_module.get_channel_videos("https://www.youtube.com/@cspenn", num_videos=2)

        self.assertEqual(
            videos,
            [
                {
                    "id": "id1",
                    "title": "Title One",
                    "url": "https://www.youtube.com/watch?v=id1",
                },
                {
                    "id": "id2",
                    "title": "Title Two",
                    "url": "https://www.youtube.com/watch?v=id2",
                },
            ],
        )
        command = run_mock.call_args.args[0]
        self.assertEqual(command[:3], [sys.executable, "-m", "yt_dlp"])
        self.assertEqual(command[-1], "https://www.youtube.com/@cspenn/videos")
        self.assertIn("--compat-options", command)
        self.assertIn("no-certifi", command)
        self.assertNotIn("--no-check-certificates", command)
        self.assertIn("--sleep-requests", command)

    def test_get_channel_videos_prefers_yt_dlp_executable_when_available(self):
        completed = Mock(returncode=0, stdout="id1\tTitle One\n", stderr="")

        with patch("app.shutil.which", return_value=r"C:\tools\yt-dlp.exe"), patch(
            "backend.services.scraper.os.path.isfile",
            return_value=False,
        ), patch(
            "app.subprocess.run", return_value=completed
        ) as run_mock:
            app_module.get_channel_videos("https://www.youtube.com/@cspenn", num_videos=1)

        command = run_mock.call_args.args[0]
        self.assertEqual(command[0], r"C:\tools\yt-dlp.exe")
        self.assertIn("--compat-options", command)
        self.assertIn("no-certifi", command)
        self.assertEqual(command[-1], "https://www.youtube.com/@cspenn/videos")

    def test_get_channel_videos_months_filter_uses_approximate_dates_and_safety_cap(self):
        completed = Mock(
            returncode=0,
            stdout="\n".join(
                [
                    "20251030\tid1\tRecent Video",
                    "20250630\tid2\tOlder Video",
                    "NA\tid3\tUnknown Date Video",
                    "",
                ]
            ),
            stderr="",
        )
        captured = {}

        def fake_run(command, **kwargs):
            captured["command"] = command
            return completed

        videos = app_module.service_get_channel_videos(
            "https://www.youtube.com/@cspenn",
            months=6,
            num_videos=None,
            run_fn=fake_run,
            command_builder=lambda *args: [r"C:\tools\yt-dlp.exe", *args],
            now_fn=lambda: datetime(2026, 3, 29),
            max_months_playlist_scan=40,
        )

        self.assertEqual(
            videos,
            [
                {
                    "id": "id1",
                    "title": "Recent Video",
                    "url": "https://www.youtube.com/watch?v=id1",
                }
            ],
        )
        command = captured["command"]
        self.assertIn("--extractor-args", command)
        self.assertEqual(command[command.index("--extractor-args") + 1], "youtubetab:approximate_date")
        self.assertEqual(command[command.index("--print") + 1], "%(upload_date)s\t%(id)s\t%(title)s")
        self.assertNotIn("--dateafter", command)
        self.assertIn("--playlist-end", command)
        self.assertEqual(command[command.index("--playlist-end") + 1], "40")
        self.assertEqual(command[-1], "https://www.youtube.com/@cspenn/videos")

    def test_yt_dlp_command_prefers_executable_next_to_python(self):
        # Build paths with os.path so the test passes on Windows, macOS and Linux.
        scripts_dir = os.path.abspath(os.path.join("project", "venv", "Scripts"))
        python_executable = os.path.join(scripts_dir, "python.exe")
        global_executable = os.path.abspath(os.path.join("global-tools", "yt-dlp.exe"))

        with patch("backend.services.scraper.os.path.isfile", return_value=True):
            command = app_module.service_yt_dlp_command(
                "--version",
                which_fn=lambda name: global_executable,
                python_executable=python_executable,
            )

        self.assertEqual(command[0], os.path.join(scripts_dir, "yt-dlp.exe"))

    def test_get_channel_videos_rejects_non_positive_months(self):
        with self.assertRaises(ValueError):
            app_module.get_channel_videos("https://www.youtube.com/@cspenn", months=0)

    def test_download_transcript_txt_writes_clean_text_file(self):
        fake_api = Mock()
        fake_api.fetch.return_value = FakeTranscript(
            [
                SimpleNamespace(text="Hello"),
                SimpleNamespace(text="Hello"),
                SimpleNamespace(text="World"),
            ],
            language_code="en",
        )

        with tempfile.TemporaryDirectory() as tmpdir:
            output_path = app_module.download_transcript_txt(
                {
                    "id": "abc123",
                    "title": 'Demo: Title/With*Unsafe|Chars?',
                    "url": "https://www.youtube.com/watch?v=abc123",
                },
                tmpdir,
                transcript_api=fake_api,
            )

            content = Path(output_path).read_text(encoding="utf-8")

        self.assertTrue(output_path.endswith("Demo_ Title_With_Unsafe_Chars_.en.txt"))
        self.assertIn("Title: Demo: Title/With*Unsafe|Chars?", content)
        self.assertEqual(content.count("Hello"), 1)
        self.assertIn("World", content)

    def test_process_channel_transcripts_creates_output_and_consolidated_file(self):
        cwd = os.getcwd()
        expected_output_dir = os.path.join("transcriptions", "@cspenn_transcriptions_txt")

        with tempfile.TemporaryDirectory() as tmpdir:
            os.chdir(tmpdir)
            try:
                Path("transcriptions").mkdir()

                def fake_download(video, output_dir, language="en", transcript_api=None):
                    Path(output_dir).mkdir(exist_ok=True)
                    target = Path(output_dir) / f"{video['title']}.en.txt"
                    target.write_text(f"Title: {video['title']}\nHello world\n", encoding="utf-8")
                    return str(target)

                with patch(
                    "app.get_channel_videos",
                    return_value=[
                        {
                            "id": "abc123",
                            "title": "Demo Video",
                            "url": "https://www.youtube.com/watch?v=abc123",
                        }
                    ],
                ), patch("app.download_transcript_txt", side_effect=fake_download):
                    output_dir, saved_transcripts, total_videos = app_module.process_channel_transcripts(
                        channel_url="https://www.youtube.com/@cspenn",
                        option="videos",
                        value=3,
                        language="en",
                        consolidate=True,
                    )

                self.assertEqual(output_dir, expected_output_dir)
                self.assertEqual(saved_transcripts, 1)
                self.assertEqual(total_videos, 1)
                self.assertTrue(Path(output_dir).is_dir())
                self.assertTrue((Path(output_dir) / "Demo Video.en.txt").exists())
                self.assertTrue((Path(output_dir) / "__CONSOLIDATED_TRANSCRIPTIONS.txt").exists())
            finally:
                os.chdir(cwd)

    def test_index_post_returns_success_json(self):
        with patch(
            "app.process_channel_transcripts",
            return_value=(os.path.join("transcriptions", "@cspenn_transcriptions_txt"), 2, 3),
        ):
            with app_module.app.test_request_context(
                "/",
                method="POST",
                data={
                    "channel_url": "https://www.youtube.com/@cspenn",
                    "option": "videos",
                    "value": "3",
                    "consolidate": "yes",
                },
            ):
                response = app_module.index()

        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        self.assertEqual(payload["status"], "success")
        self.assertIn("Saved 2 transcript(s) from 3 video(s).", payload["message"])

    def test_api_process_returns_session_id_and_starts_background_job(self):
        with patch("app.start_session_processing") as start_mock:
            with app_module.app.test_request_context(
                "/api/process",
                method="POST",
                json={
                    "channelUrl": "https://www.youtube.com/@cspenn",
                    "option": "videos",
                    "value": 3,
                    "consolidate": True,
                },
            ):
                response, status_code = app_module.process_channel()

        self.assertEqual(status_code, 202)
        payload = response.get_json()
        self.assertEqual(payload["status"], "accepted")
        self.assertIn("sessionId", payload)
        start_mock.assert_called_once_with(payload["sessionId"])

        snapshot = session_store.get_snapshot(payload["sessionId"])
        self.assertIsNotNone(snapshot)
        self.assertEqual(snapshot["status"], "queued")
        self.assertTrue(snapshot["consolidate"])

    def test_api_process_rejects_month_scope_above_safe_video_limit(self):
        with patch(
            "app.get_channel_videos",
            return_value=[
                {
                    "id": f"video-{index}",
                    "title": f"Video {index}",
                    "url": f"https://www.youtube.com/watch?v=video-{index}",
                }
                for index in range(1, 24)
            ],
        ), patch("app.start_session_processing") as start_mock:
            with app_module.app.test_request_context(
                "/api/process",
                method="POST",
                json={
                    "channelUrl": "https://www.youtube.com/@cspenn",
                    "option": "months",
                    "value": 3,
                },
            ):
                response, status_code = app_module.process_channel()

        self.assertEqual(status_code, 409)
        payload = response.get_json()
        self.assertEqual(payload["code"], "MONTH_SCOPE_EXCEEDS_SAFE_LIMIT")
        self.assertIn("23 videos", payload["message"])
        self.assertEqual(payload["details"]["recommendedMaxVideos"], 20)
        self.assertEqual(payload["details"]["suggestedMonths"], 2)
        start_mock.assert_not_called()
        self.assertEqual(session_store.all(), [])

    def test_api_process_accepts_month_scope_within_safe_video_limit(self):
        with patch(
            "app.get_channel_videos",
            return_value=[
                {
                    "id": f"video-{index}",
                    "title": f"Video {index}",
                    "url": f"https://www.youtube.com/watch?v=video-{index}",
                }
                for index in range(1, 13)
            ],
        ), patch("app.start_session_processing") as start_mock:
            with app_module.app.test_request_context(
                "/api/process",
                method="POST",
                json={
                    "channelUrl": "https://www.youtube.com/@cspenn",
                    "option": "months",
                    "value": 3,
                },
            ):
                response, status_code = app_module.process_channel()

        self.assertEqual(status_code, 202)
        payload = response.get_json()
        self.assertEqual(payload["status"], "accepted")
        start_mock.assert_called_once_with(payload["sessionId"])

    def test_api_status_returns_session_snapshot(self):
        session = session_store.create(
            channel_url="https://www.youtube.com/@cspenn",
            option="videos",
            value=5,
        )
        session_store.mark_running(session.session_id, total=5, message="Started")

        with app_module.app.test_request_context(f"/api/status/{session.session_id}", method="GET"):
            response = app_module.get_status(session.session_id)

        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        self.assertEqual(payload["status"], "running")
        self.assertEqual(payload["total"], 5)
        self.assertEqual(payload["channel_url"], "https://www.youtube.com/@cspenn")

    def test_api_ai_status_returns_provider_payload(self):
        expected_payload = {
            "provider": "ollama",
            "model": "qwen2.5:14b",
            "status": "connected",
            "details": "Ollama reachable at http://localhost:11434/v1",
            "providers": {
                "ollama": {"available": True, "requiresApiKey": False, "defaultModel": "qwen2.5:14b"},
                "groq": {"available": True, "requiresApiKey": True, "defaultModel": "llama-3.3-70b-versatile"},
            },
        }

        with patch("app.get_ai_provider_status", return_value=expected_payload) as status_mock:
            with app_module.app.test_request_context(
                "/api/ai/status?provider=ollama&model=qwen2.5:14b",
                method="GET",
            ):
                response = app_module.get_ai_status_route()

        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        self.assertEqual(payload["status"], "connected")
        self.assertEqual(payload["provider"], "ollama")
        status_mock.assert_called_once_with(
            provider="ollama",
            model="qwen2.5:14b",
            base_url=None,
            api_key=None,
        )

    def test_api_ai_status_rejects_invalid_provider_config(self):
        with patch(
            "app.get_ai_provider_status",
            side_effect=app_module.AIProviderConfigurationError("Unsupported AI provider 'foo'."),
        ):
            with app_module.app.test_request_context("/api/ai/status?provider=foo", method="GET"):
                response, status_code = app_module.get_ai_status_route()

        self.assertEqual(status_code, 400)
        payload = response.get_json()
        self.assertEqual(payload["code"], "INVALID_AI_PROVIDER_CONFIG")

    def test_api_summarize_returns_request_id_and_queues_summary(self):
        session = session_store.create(
            channel_url="https://www.youtube.com/@cspenn",
            option="videos",
            value=2,
        )
        session.add_output(
            filename="video-1.en.txt",
            path=os.path.join("transcriptions", "@cspenn_transcriptions_txt", "video-1.en.txt"),
            title="Video 1",
        )
        session.mark_done(output_dir=os.path.join("transcriptions", "@cspenn_transcriptions_txt"), message="Done")

        fake_config = SimpleNamespace(
            provider="ollama",
            model="qwen2.5:14b",
            base_url="http://localhost:11434/v1",
        )

        with patch("app.resolve_ai_provider_config", return_value=fake_config), patch(
            "app.start_session_summarization"
        ) as start_mock:
            with app_module.app.test_request_context(
                f"/api/summarize/{session.session_id}",
                method="POST",
                json={
                    "mode": "single",
                    "filenames": ["video-1.en.txt"],
                    "settings": {
                        "provider": "ollama",
                        "model": "qwen2.5:14b",
                    },
                },
            ):
                response, status_code = app_module.start_summarization(session.session_id)

        self.assertEqual(status_code, 202)
        payload = response.get_json()
        self.assertEqual(payload["status"], "accepted")
        self.assertEqual(payload["summarization"]["status"], "queued")
        self.assertIn("requestId", payload)
        start_mock.assert_called_once_with(session.session_id, api_key=None)

        snapshot = session_store.get_snapshot(session.session_id)
        self.assertEqual(snapshot["summarization"]["status"], "queued")
        self.assertEqual(snapshot["summarization"]["mode"], "single")
        self.assertEqual(snapshot["summarization"]["target_filenames"], ["video-1.en.txt"])

    def test_api_summarize_progress_streams_summary_events(self):
        session = session_store.create(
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
            current_chunk=1,
            total_chunks=3,
            video_title="Video 1",
            message="Processed chunk 1/3.",
        )
        session.mark_summarization_done(message="Done")

        with app_module.app.test_request_context(f"/api/summarize/progress/{session.session_id}", method="GET"):
            response = app_module.get_summarization_progress(session.session_id)
            chunks = [chunk.decode("utf-8") if isinstance(chunk, bytes) else chunk for chunk in response.response]

        self.assertEqual(response.mimetype, "text/event-stream")
        combined = "".join(chunks)
        self.assertIn("event: summarization_started", combined)
        self.assertIn("event: chunk_processed", combined)
        self.assertIn("event: summarization_done", combined)
        self.assertIn("sum-123", combined)

    def test_api_cancel_marks_session_for_stop(self):
        session = session_store.create(
            channel_url="https://www.youtube.com/@cspenn",
            option="videos",
            value=5,
        )

        with app_module.app.test_request_context(f"/api/cancel/{session.session_id}", method="POST"):
            response, status_code = app_module.cancel_session(session.session_id)

        self.assertEqual(status_code, 202)
        payload = response.get_json()
        self.assertEqual(payload["status"], "accepted")

        snapshot = session_store.get_snapshot(session.session_id)
        self.assertTrue(snapshot["cancel_requested"])

    def test_api_resume_starts_background_job_when_checkpoint_exists(self):
        session = session_store.create(
            channel_url="https://www.youtube.com/@cspenn",
            option="videos",
            value=5,
        )
        session.set_resume_checkpoint(
            reason_code="REQUEST_BLOCKED",
            message="Resume later.",
            cooldown_seconds=900,
            resume_after=(datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat(),
            blocked_at=(datetime.now(timezone.utc) - timedelta(minutes=16)).isoformat(),
            total_videos=5,
            completed_videos=1,
            remaining_videos=[
                {
                    "id": "video-2",
                    "title": "Video 2",
                    "url": "https://www.youtube.com/watch?v=video-2",
                }
            ],
        )
        session.mark_done(output_dir=os.path.join("transcriptions", "@cspenn_transcriptions_txt"), message="Blocked")

        with patch("app.start_session_processing") as start_mock:
            with app_module.app.test_request_context(f"/api/resume/{session.session_id}", method="POST"):
                response, status_code = app_module.resume_session(session.session_id)

        self.assertEqual(status_code, 202)
        payload = response.get_json()
        self.assertEqual(payload["status"], "accepted")
        start_mock.assert_called_once_with(session.session_id)

    def test_api_resume_rejects_active_cooldown(self):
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
        )
        session.mark_done(output_dir=os.path.join("transcriptions", "@cspenn_transcriptions_txt"), message="Blocked")

        with app_module.app.test_request_context(f"/api/resume/{session.session_id}", method="POST"):
            response, status_code = app_module.resume_session(session.session_id)

        self.assertEqual(status_code, 409)
        payload = response.get_json()
        self.assertEqual(payload["code"], "COOLDOWN_ACTIVE")

    def test_api_status_returns_404_for_unknown_session(self):
        with app_module.app.test_request_context("/api/status/missing-session", method="GET"):
            response, status_code = app_module.get_status("missing-session")

        self.assertEqual(status_code, 404)
        payload = response.get_json()
        self.assertEqual(payload["code"], "SESSION_NOT_FOUND")

    def test_api_progress_streams_session_events(self):
        session = session_store.create(
            channel_url="https://www.youtube.com/@cspenn",
            option="videos",
            value=2,
        )
        session_store.mark_running(session.session_id, total=2, message="Started")
        session_store.record_progress(
            session.session_id,
            status="processing",
            current=1,
            total=2,
            video_title="Video 1",
            message="Processed 1/2 transcript(s).",
        )
        session_store.mark_done(
            session.session_id,
            output_dir=os.path.join("transcriptions", "@cspenn_transcriptions_txt"),
            message="Saved 1 transcript(s) from 2 video(s).",
        )

        with app_module.app.test_request_context(f"/api/progress/{session.session_id}", method="GET"):
            response = app_module.get_progress(session.session_id)
            chunks = [chunk.decode("utf-8") if isinstance(chunk, bytes) else chunk for chunk in response.response]

        self.assertEqual(response.mimetype, "text/event-stream")
        combined = "".join(chunks)
        self.assertIn("event: running", combined)
        self.assertIn("event: processing", combined)
        self.assertIn("event: done", combined)
        self.assertIn(session.session_id, combined)

    def test_api_progress_stream_includes_resume_payload(self):
        session = session_store.create(
            channel_url="https://www.youtube.com/@cspenn",
            option="videos",
            value=3,
        )
        session.set_resume_checkpoint(
            reason_code="REQUEST_BLOCKED",
            message="Resume from Video 2.",
            cooldown_seconds=1800,
            resume_after="2026-04-19T10:30:00+00:00",
            blocked_at="2026-04-19T10:00:00+00:00",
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
        session.mark_done(
            output_dir=os.path.join("transcriptions", "@cspenn_transcriptions_txt"),
            message="Blocked",
        )

        with app_module.app.test_request_context(f"/api/progress/{session.session_id}", method="GET"):
            response = app_module.get_progress(session.session_id)
            chunks = [chunk.decode("utf-8") if isinstance(chunk, bytes) else chunk for chunk in response.response]

        combined = "".join(chunks)
        self.assertIn('"resume":', combined)
        self.assertIn('"can_resume": true', combined)
        self.assertIn('"remaining_videos"', combined)

    def test_results_endpoint_returns_manifest_with_errors(self):
        session = session_store.create(
            channel_url="https://www.youtube.com/@cspenn",
            option="videos",
            value=2,
        )
        session.add_output(
            filename="video-1.en.txt",
            path="video-1.en.txt",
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

        with app_module.app.test_request_context(f"/api/results/{session.session_id}", method="GET"):
            response = app_module.get_results(session.session_id)

        payload = response.get_json()
        self.assertEqual(payload["status"], "partial_failure")
        self.assertEqual(payload["summary"]["outputCount"], 1)
        self.assertEqual(payload["summary"]["videoErrorCount"], 1)
        self.assertEqual(payload["videoErrors"][0]["code"], "NO_SUBTITLES")

    def test_results_endpoint_returns_manifest_with_summarization_counts(self):
        session = session_store.create(
            channel_url="https://www.youtube.com/@cspenn",
            option="videos",
            value=2,
        )
        session.add_output(filename="video-1.en.txt", path="video-1.en.txt", title="Video 1")
        session.queue_summarization(
            mode="selection",
            provider="ollama",
            model="qwen2.5:14b",
            request_id="sum-123",
            target_filenames=["video-1.en.txt"],
            total_videos=1,
        )
        session.mark_summarization_running(message="Started")
        session.add_summarization_output(
            filename="summary_selection_20260405.md",
            path="summary_selection_20260405.md",
            title="Selection summary report",
            kind="summary_md",
        )
        session.mark_summarization_done(message="Done")
        session.mark_done(output_dir=os.path.join("transcriptions", "@cspenn_transcriptions_txt"), message="Finished")

        with app_module.app.test_request_context(f"/api/results/{session.session_id}", method="GET"):
            response = app_module.get_results(session.session_id)

        payload = response.get_json()
        self.assertEqual(payload["summary"]["transcriptCount"], 1)
        self.assertEqual(payload["summary"]["summaryCount"], 1)
        self.assertEqual(payload["summarization"]["status"], "done")
        self.assertEqual(payload["summarization"]["completed_outputs"], 1)

    def test_results_endpoint_includes_resume_metadata(self):
        session = session_store.create(
            channel_url="https://www.youtube.com/@cspenn",
            option="videos",
            value=5,
        )
        session.set_resume_checkpoint(
            reason_code="REQUEST_BLOCKED",
            message="Resume from Video 2.",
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
        )
        session.mark_done(output_dir=os.path.join("transcriptions", "@cspenn_transcriptions_txt"), message="Blocked")

        with app_module.app.test_request_context(f"/api/results/{session.session_id}", method="GET"):
            response = app_module.get_results(session.session_id)

        payload = response.get_json()
        self.assertTrue(payload["resume"]["can_resume"])
        self.assertEqual(payload["resume"]["reason_code"], "REQUEST_BLOCKED")
        self.assertEqual(payload["resume"]["next_video_title"], "Video 2")
        self.assertEqual(payload["resume"]["remaining_videos"], 1)

    def test_preview_and_download_endpoints_use_session_outputs(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            output_path = Path(tmpdir) / "video-1.en.txt"
            output_path.write_text("Title: Video 1\nHello world\n", encoding="utf-8")

            session = session_store.create(
                channel_url="https://www.youtube.com/@cspenn",
                option="videos",
                value=1,
            )
            session.add_output(
                filename="video-1.en.txt",
                path=str(output_path),
                title="Video 1",
            )
            session.mark_done(output_dir=os.path.join("transcriptions", "@cspenn_transcriptions_txt"), message="Done")

            with app_module.app.test_request_context(
                f"/api/preview/{session.session_id}/video-1.en.txt",
                method="GET",
            ):
                preview_response = app_module.get_preview(session.session_id, "video-1.en.txt")

            preview_payload = preview_response.get_json()
            self.assertIn("Hello world", preview_payload["content"])

            with app_module.app.test_request_context(
                f"/api/download/{session.session_id}/video-1.en.txt",
                method="GET",
            ):
                download_response = app_module.download_output(session.session_id, "video-1.en.txt")
                download_response.direct_passthrough = False
                downloaded = download_response.get_data(as_text=True)
                download_response.close()

            self.assertIn("Hello world", downloaded)

    def test_download_zip_builds_archive_from_selected_outputs(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            first = Path(tmpdir) / "first.txt"
            second = Path(tmpdir) / "second.txt"
            first.write_text("first", encoding="utf-8")
            second.write_text("second", encoding="utf-8")

            session = session_store.create(
                channel_url="https://www.youtube.com/@cspenn",
                option="videos",
                value=2,
            )
            session.add_output(filename="first.txt", path=str(first), title="First")
            session.add_output(filename="second.txt", path=str(second), title="Second")
            session.mark_done(output_dir=os.path.join("transcriptions", "@cspenn_transcriptions_txt"), message="Done")

            with app_module.app.test_request_context(
                f"/api/download-zip/{session.session_id}",
                method="POST",
                json={"filenames": ["first.txt"]},
            ):
                response = app_module.download_zip(session.session_id)
                response.direct_passthrough = False
                payload = response.get_data()

        self.assertTrue(payload.startswith(b"PK"))


if __name__ == "__main__":
    unittest.main()
