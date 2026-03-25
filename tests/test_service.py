import json
import tempfile
import unittest
from pathlib import Path

from autonovel.service import GenerationOptions, generate_novel, inspect_project, lines_to_list


class ServiceTests(unittest.TestCase):
    def test_lines_to_list_splits_non_empty_lines(self) -> None:
        self.assertEqual(lines_to_list("a\n\n b \n"), ["a", "b"])

    def test_generate_novel_supports_dry_run(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            run_dir = generate_novel(
                {
                    "premise": "一个实习编辑发现现实在按爆款套路重写。",
                    "chapter_count": 2,
                    "target_chars_per_chapter": 900,
                },
                GenerationOptions(
                    output_dir=Path(tmpdir),
                    dry_run=True,
                    dotenv_path=None,
                ),
            )
            self.assertTrue((run_dir / "novel.md").exists())
            self.assertTrue((run_dir / "manifest.json").exists())

    def test_generate_novel_can_resume_existing_project_in_place(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            output_root = Path(tmpdir)
            initial_run_dir = generate_novel(
                {
                    "premise": "一个落魄账房发现旧册子会提前写出命案。",
                    "chapter_count": 2,
                    "target_chars_per_chapter": 900,
                },
                GenerationOptions(
                    output_dir=output_root,
                    dry_run=True,
                    dotenv_path=None,
                ),
            )

            resumed_run_dir = generate_novel(
                {
                    "chapter_count": 4,
                },
                GenerationOptions(
                    output_dir=output_root,
                    dry_run=True,
                    dotenv_path=None,
                    resume_from=initial_run_dir,
                ),
            )

            self.assertEqual(resumed_run_dir, initial_run_dir)
            self.assertTrue((initial_run_dir / "chapter-03.md").exists())
            self.assertTrue((initial_run_dir / "chapter-04.md").exists())
            self.assertTrue((initial_run_dir / "chapter-03-outline.md").exists())
            self.assertTrue((initial_run_dir / "word" / "novel.docx").exists())
            self.assertTrue((initial_run_dir / "story_state.json").exists())
            manifest = json.loads((initial_run_dir / "manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(manifest["chapter_count"], 4)
            self.assertEqual(manifest["artifacts"]["story_state"], "story_state.json")

            project = inspect_project(initial_run_dir)
            self.assertEqual(project["completed_chapters"], 4)
            self.assertEqual(project["existing_target_chapters"], 4)

    def test_generate_novel_can_rewrite_existing_project_with_backup(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            output_root = Path(tmpdir)
            initial_run_dir = generate_novel(
                {
                    "premise": "一个落魄账房发现旧册子会提前写出命案。",
                    "chapter_count": 2,
                    "target_chars_per_chapter": 900,
                },
                GenerationOptions(
                    output_dir=output_root,
                    dry_run=True,
                    dotenv_path=None,
                ),
            )
            original_outline = (initial_run_dir / "outline.md").read_text(encoding="utf-8")

            rewritten_run_dir = generate_novel(
                {
                    "premise": "一个矿奴发现灵石会记住持有者的因果债。",
                    "genre": "玄幻升级",
                    "chapter_count": 1,
                    "target_chars_per_chapter": 800,
                },
                GenerationOptions(
                    output_dir=output_root,
                    dry_run=True,
                    dotenv_path=None,
                    resume_from=initial_run_dir,
                    project_mode="rewrite",
                ),
            )

            self.assertEqual(rewritten_run_dir, initial_run_dir)
            backup_root = initial_run_dir / ".rewrite-backups"
            backup_dirs = [path for path in backup_root.iterdir() if path.is_dir()]
            self.assertTrue(backup_dirs)
            latest_backup = sorted(backup_dirs)[-1]
            self.assertTrue((latest_backup / "outline.md").exists())
            self.assertIn("落魄账房", (latest_backup / "request.json").read_text(encoding="utf-8"))
            self.assertNotEqual((initial_run_dir / "outline.md").read_text(encoding="utf-8"), original_outline)
            self.assertTrue((initial_run_dir / "chapter-01-outline.md").exists())
            self.assertFalse((initial_run_dir / "chapter-02.md").exists())


if __name__ == "__main__":
    unittest.main()
