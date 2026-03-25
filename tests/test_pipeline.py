import json
import sqlite3
import tempfile
import unittest
import zipfile
from pathlib import Path

from autonovel.generator import DryRunStoryGenerator
from autonovel.models import NovelRequest
from autonovel.pipeline import NovelPipeline


class NovelPipelineTests(unittest.TestCase):
    def test_pipeline_generates_expected_files(self) -> None:
        request = NovelRequest.from_dict(
            {
                "premise": "测试一个现实被剧情入侵的故事",
                "chapter_count": 3,
                "target_chars_per_chapter": 800,
            }
        )

        with tempfile.TemporaryDirectory() as tmpdir:
            pipeline = NovelPipeline(
                generator=DryRunStoryGenerator(),
                output_root=Path(tmpdir),
            )
            run_dir = pipeline.run(request)

            self.assertTrue((run_dir / "outline.md").exists())
            self.assertTrue((run_dir / "novel.md").exists())
            self.assertTrue((run_dir / "word").is_dir())
            self.assertTrue((run_dir / "word" / "novel.docx").exists())
            self.assertTrue((run_dir / "chapter-01.md").exists())
            self.assertTrue((run_dir / "chapter-01-outline.md").exists())
            self.assertTrue((run_dir / "chapter-01-outline.json").exists())
            self.assertTrue((run_dir / "story_state.json").exists())
            self.assertTrue((run_dir / "连续性审查.json").exists())
            self.assertTrue((run_dir / "连续性审查.md").exists())
            self.assertTrue((run_dir / "设定集" / "主角卡.md").exists())
            self.assertTrue((run_dir / "大纲" / "总纲.md").exists())
            self.assertTrue((run_dir / ".webnovel" / "state.json").exists())
            self.assertTrue((run_dir / ".webnovel" / "index.db").exists())
            compiled = (run_dir / "novel.md").read_text(encoding="utf-8")
            self.assertIn("爆款叙事接管现实", compiled)
            self.assertIn("第1章", compiled)
            outline_text = (run_dir / "outline.md").read_text(encoding="utf-8")
            self.assertIn("场景拆解", outline_text)
            self.assertIn("连续性必守", outline_text)

            manifest = json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(manifest["artifacts"]["novel_docx"], "word/novel.docx")
            self.assertEqual(manifest["artifacts"]["webnovel_state"], ".webnovel/state.json")
            self.assertEqual(manifest["artifacts"]["master_outline"], "大纲/总纲.md")
            self.assertEqual(manifest["artifacts"]["story_state"], "story_state.json")
            self.assertEqual(manifest["artifacts"]["chapter_detail_pattern"], "chapter-XX-outline.md")
            self.assertIn("continuity_report_markdown", manifest["artifacts"])
            self.assertIn("continuity_review", manifest)

            state = json.loads((run_dir / ".webnovel" / "state.json").read_text(encoding="utf-8"))
            self.assertEqual(state["project_info"]["target_chapters"], 3)
            self.assertEqual(state["progress"]["current_chapter"], 3)
            self.assertGreater(state["progress"]["total_words"], 0)
            self.assertIn("continuity_review", state)
            self.assertTrue(state["review_checkpoints"])

            with sqlite3.connect(run_dir / ".webnovel" / "index.db") as conn:
                chapter_count = conn.execute("SELECT COUNT(*) FROM chapters").fetchone()[0]
                reading_count = conn.execute("SELECT COUNT(*) FROM chapter_reading_power").fetchone()[0]
                review_count = conn.execute("SELECT COUNT(*) FROM review_metrics").fetchone()[0]
            self.assertEqual(chapter_count, 3)
            self.assertEqual(reading_count, 3)
            self.assertEqual(review_count, 1)

            with zipfile.ZipFile(run_dir / "word" / "novel.docx") as archive:
                document_xml = archive.read("word/document.xml").decode("utf-8")
            self.assertIn('TOC \\o "1-1" \\h \\z \\u', document_xml)
            self.assertNotIn("作品信息", document_xml)
            self.assertNotIn("本章总结", document_xml)
            self.assertNotIn("章末钩子", document_xml)
            self.assertNotIn("一名普通人发现现实会被爆款小说逻辑篡改，只能反向利用叙事规则自救。", document_xml)


if __name__ == "__main__":
    unittest.main()
