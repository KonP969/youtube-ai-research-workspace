import os
import tempfile
import unittest
from pathlib import Path

from backend.services.scraper import process_channel_transcripts_detailed


class ScraperResumeTests(unittest.TestCase):
    def test_resume_uses_seed_videos_without_refetching_or_cleanup(self):
        cwd = os.getcwd()

        with tempfile.TemporaryDirectory() as tmpdir:
            os.chdir(tmpdir)
            try:
                output_dir = Path("transcriptions") / "@cspenn_transcriptions_txt"
                output_dir.mkdir(parents=True)
                existing_file = output_dir / "video-1.en.txt"
                existing_file.write_text("existing", encoding="utf-8")

                captured = {"downloaded_ids": []}

                def fail_get_channel_videos(*args, **kwargs):
                    raise AssertionError("get_channel_videos should not be called during resume")

                def fail_cleanup(*args, **kwargs):
                    raise AssertionError("cleanup should not run during resume")

                def fake_download(video, destination, language="en", transcript_api=None):
                    captured["downloaded_ids"].append(video["id"])
                    target = Path(destination) / f"{video['id']}.en.txt"
                    target.write_text(f"Title: {video['title']}\nHello\n", encoding="utf-8")
                    return str(target)

                result = process_channel_transcripts_detailed(
                    channel_url="https://www.youtube.com/@cspenn",
                    option="videos",
                    value=3,
                    get_channel_videos_fn=fail_get_channel_videos,
                    download_transcript_txt_fn=fake_download,
                    cleanup_directories_fn=fail_cleanup,
                    transcript_api_factory=lambda: object(),
                    seed_videos=[
                        {
                            "id": "video-2",
                            "title": "Video 2",
                            "url": "https://www.youtube.com/watch?v=video-2",
                        }
                    ],
                    preserve_existing_outputs=True,
                    progress_offset=1,
                    progress_total=3,
                )

                self.assertTrue(existing_file.exists())
                self.assertEqual(captured["downloaded_ids"], ["video-2"])
                self.assertEqual(result.saved_transcripts, 1)
                self.assertEqual(result.total_videos, 3)
            finally:
                os.chdir(cwd)

    def test_request_blocked_checkpoint_uses_adaptive_cooldown_and_guidance(self):
        cwd = os.getcwd()

        with tempfile.TemporaryDirectory() as tmpdir:
            os.chdir(tmpdir)
            try:
                Path("transcriptions").mkdir()

                def fake_download(video, destination, language="en", transcript_api=None):
                    raise RuntimeError("YouTube is blocking requests from your IP")

                result = process_channel_transcripts_detailed(
                    channel_url="https://www.youtube.com/@cspenn",
                    option="videos",
                    value=3,
                    download_transcript_txt_fn=fake_download,
                    transcript_api_factory=lambda: object(),
                    seed_videos=[
                        {
                            "id": "video-2",
                            "title": "Video 2",
                            "url": "https://www.youtube.com/watch?v=video-2",
                        }
                    ],
                    preserve_existing_outputs=True,
                    progress_offset=1,
                    progress_total=3,
                    prior_block_history=[{"completed_videos": 1}],
                )

                self.assertIsNotNone(result.resume_checkpoint)
                self.assertEqual(result.resume_checkpoint["block_count"], 2)
                self.assertGreaterEqual(result.resume_checkpoint["cooldown_seconds"], 28800)
                self.assertEqual(result.resume_checkpoint["resume_strategy"], "probe_then_continue")
                self.assertIn("heuristic estimate", result.resume_checkpoint["warning_message"])
            finally:
                os.chdir(cwd)


if __name__ == "__main__":
    unittest.main()
