import unittest
from datetime import datetime, timezone

from backend.services.report_builder import (
    build_aggregate_summary_markdown,
    build_summary_filename,
    build_video_summary_markdown,
    markdown_to_plain_text,
)
from backend.services.summarizer import AggregateSummary, VideoIndexEntry, VideoSummary


class ReportBuilderTests(unittest.TestCase):
    def test_build_summary_filename_uses_mode_and_timestamp(self):
        filename = build_summary_filename(
            mode="channel",
            extension="md",
            now_fn=lambda: datetime(2026, 4, 5, 12, 30, 0, tzinfo=timezone.utc),
        )

        self.assertEqual(filename, "summary_channel_20260405_123000.md")

    def test_build_video_summary_markdown_renders_expected_sections(self):
        markdown = build_video_summary_markdown(
            VideoSummary(
                filename="video-a.en.txt",
                title="Video A",
                publish_date="2026-04-01",
                duration_text="15m",
                overview="Video overview",
                key_topics=["Topic A", "Topic B"],
                main_insights=["Insight A"],
                notable_quotes=["Quote A"],
                tags=["ai", "marketing"],
            )
        )

        self.assertIn("# Video A", markdown)
        self.assertIn("## Metadata", markdown)
        self.assertIn("- Publish date: 2026-04-01", markdown)
        self.assertIn("## Main Insights", markdown)
        self.assertIn("Video overview", markdown)

    def test_build_aggregate_summary_markdown_renders_video_index(self):
        markdown = build_aggregate_summary_markdown(
            AggregateSummary(
                mode="channel",
                title="Channel Summary",
                executive_summary=["Paragraph one.", "Paragraph two."],
                topic_frequency=["AI agents - 4 videos"],
                content_evolution=["Shifted toward practical tutorials."],
                key_recurring_insights=["Automation keeps coming back."],
                video_index=[VideoIndexEntry(title="Video A", date="2026-04-01", one_liner="A summary")],
                source_titles=["Video A"],
            )
        )

        self.assertIn("# Channel Summary", markdown)
        self.assertIn("## Summary", markdown)
        self.assertIn("## Key Insights", markdown)
        self.assertIn("## One Thing to Remember", markdown)
        self.assertNotIn("## Themes to Watch", markdown)
        self.assertNotIn("## How the Ideas Connect", markdown)
        self.assertIn("- Video A (2026-04-01): A summary", markdown)

    def test_markdown_to_plain_text_strips_basic_markdown(self):
        plain = markdown_to_plain_text("# Title\n\n- One\n- Two\n\n**Bold** text\n")

        self.assertEqual(plain, "Title\n\nOne\nTwo\n\nBold text\n")


if __name__ == "__main__":
    unittest.main()
