import tempfile
import time
import unittest
import errno
import json
from dataclasses import replace
from unittest.mock import patch
from pathlib import Path

from autonovel.idea_generator import DEFAULT_NOVEL_TYPE
from autonovel.service import GenerationOptions, generate_novel
from autonovel.webapp import INDEX_HTML, JobManager, JobRecord, build_model_options, create_server_with_fallback


class WebAppTests(unittest.TestCase):
    def test_build_model_options_includes_custom_default_model(self) -> None:
        options = build_model_options("claude-sonnet-x")
        values = [item["value"] for item in options]
        self.assertIn("mimo-v2-flash", values)
        self.assertIn("claude-sonnet-x", values)
        self.assertIn("__custom__", values)

    def test_create_server_with_fallback_uses_next_available_port(self) -> None:
        server_instance = object()

        def fake_create_server(host: str, port: int):
            if port == 8765:
                raise OSError(errno.EADDRINUSE, "Address already in use")
            if port == 8766:
                return server_instance
            raise AssertionError(f"unexpected port: {port}")

        with patch("autonovel.webapp.create_server", side_effect=fake_create_server):
            with patch("autonovel.webapp._port_is_available", side_effect=lambda host, port: port == 8766):
                server, actual_port = create_server_with_fallback("127.0.0.1", 8765, max_fallbacks=2)

        self.assertIs(server, server_instance)
        self.assertEqual(actual_port, 8766)

    def test_bootstrap_payload_exposes_safe_defaults(self) -> None:
        manager = JobManager(
            base_dir=Path.cwd(),
            example_spec_path=Path("examples/spec.example.json"),
            dotenv_path=Path(".env"),
        )
        payload = manager.bootstrap_payload()
        self.assertIn("example", payload)
        self.assertIn("defaults", payload)
        self.assertIn("novel_types", payload)
        self.assertIn("model_options", payload)
        self.assertIn("model", payload["defaults"])
        self.assertIn("output_dir", payload["defaults"])
        self.assertIn("has_api_key", payload["defaults"])
        self.assertIn("default_novel_type", payload["defaults"])
        self.assertEqual(payload["defaults"]["default_novel_type"], DEFAULT_NOVEL_TYPE)
        self.assertTrue(any(item["value"] == DEFAULT_NOVEL_TYPE for item in payload["novel_types"]))
        self.assertTrue(any(item["value"] == payload["defaults"]["model"] for item in payload["model_options"]))
        self.assertTrue(any(item["value"] == "规则怪谈" for item in payload["novel_types"]))
        self.assertTrue(any(item["value"] == "修仙玄幻" for item in payload["novel_types"]))
        self.assertTrue(any(item["value"] == "都市爽文" for item in payload["novel_types"]))
        self.assertTrue(any(item["value"] == "gpt-5.4" for item in payload["model_options"]))
        self.assertTrue(any(item["value"] == "gpt-5.4-mini" for item in payload["model_options"]))

    def test_index_html_uses_system_settings_and_streaming_outline_layout(self) -> None:
        self.assertIn("系统设置", INDEX_HTML)
        self.assertIn('id="pickProjectButton"', INDEX_HTML)
        self.assertIn('id="clearProjectButton"', INDEX_HTML)
        self.assertIn('id="streamMetrics"', INDEX_HTML)
        self.assertIn('id="outlineChapterList"', INDEX_HTML)
        self.assertIn('id="outlineDetailPanel"', INDEX_HTML)
        self.assertIn("总纲 / 细纲", INDEX_HTML)
        self.assertIn("正文流预览", INDEX_HTML)
        self.assertNotIn('id="resumeDir"', INDEX_HTML)
        self.assertNotIn('id="outputDir"', INDEX_HTML)

    def test_generate_idea_pack_uses_fallback_without_leaking_key(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            manager = JobManager(
                base_dir=Path.cwd(),
                example_spec_path=Path("examples/spec.example.json"),
                dotenv_path=Path(tmpdir) / "missing.env",
            )

            with patch.dict("os.environ", {}, clear=True):
                response = manager.generate_idea_pack(
                    DEFAULT_NOVEL_TYPE,
                    {"api_key": "", "model": "", "output_dir": tmpdir},
                )

            self.assertEqual(response["source"], "fallback")
            self.assertEqual(response["idea_pack"]["novel_type"], DEFAULT_NOVEL_TYPE)
            self.assertIn("premise", response["idea_pack"])
            self.assertIn("saved_json_path", response)
            self.assertIn("saved_markdown_path", response)
            self.assertTrue(Path(response["saved_json_path"]).exists())
            self.assertTrue(Path(response["saved_markdown_path"]).exists())
            self.assertIn("idea-packs", response["saved_json_path"])
            saved_json = Path(response["saved_json_path"]).read_text(encoding="utf-8")
            self.assertIn('"saved_from": "random_idea_pack"', saved_json)

    def test_pick_directory_delegates_to_native_picker(self) -> None:
        manager = JobManager(
            base_dir=Path.cwd(),
            example_spec_path=Path("examples/spec.example.json"),
            dotenv_path=Path(".env"),
        )

        with patch("autonovel.webapp.pick_directory_dialog", return_value="/tmp/demo-project") as picker:
            selected = manager.pick_directory()

        self.assertEqual(selected, "/tmp/demo-project")
        picker.assert_called_once()

    def test_job_manager_runs_dry_run_without_leaking_api_key(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            manager = JobManager(
                base_dir=Path.cwd(),
                example_spec_path=Path("examples/spec.example.json"),
                dotenv_path=Path(".env"),
            )
            snapshot = manager.start_job(
                request_data={
                    "premise": "一个实习编辑发现现实会顺着爆款套路改写。",
                    "chapter_count": 2,
                    "target_chars_per_chapter": 900,
                },
                options_data={
                    "dry_run": True,
                    "output_dir": tmpdir,
                    "api_key": "sk-secret",
                },
            )

            self.assertNotIn("api_key", snapshot["options_data"])

            deadline = time.time() + 5
            while time.time() < deadline:
                job = manager.get_job(snapshot["id"])
                if job["status"] in {"done", "error"}:
                    break
                time.sleep(0.05)
            else:
                self.fail("dry-run job did not finish within timeout")

            self.assertEqual(job["status"], "done")
            self.assertTrue(job["run_dir"])
            self.assertTrue((Path(job["run_dir"]) / "novel.md").exists())
            self.assertTrue((Path(job["run_dir"]) / "story_state.json").exists())
            self.assertNotIn("api_key", job["options_data"])
            self.assertIn("story_state", job)
            self.assertEqual(job["story_state"].get("last_chapter"), 2)
            self.assertTrue(job["story_state"].get("characters"))

    def test_get_job_refreshes_structured_streaming_artifacts(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            run_dir = generate_novel(
                {
                    "premise": "一个女史发现自己记下的宫规会在次日变成现实。",
                    "chapter_count": 2,
                    "target_chars_per_chapter": 900,
                },
                GenerationOptions(
                    output_dir=Path(tmpdir),
                    dry_run=True,
                    dotenv_path=None,
                ),
            )
            (run_dir / "novel.md").unlink()

            manager = JobManager(
                base_dir=Path.cwd(),
                example_spec_path=Path("examples/spec.example.json"),
                dotenv_path=Path(".env"),
            )
            job = JobRecord(id="stream123", status="running", run_dir=str(run_dir))
            manager._jobs[job.id] = replace(job)

            snapshot = manager.get_job(job.id)

            self.assertIn("outline_data", snapshot)
            self.assertEqual(len(snapshot["outline_data"]["chapter_outline"]), 2)
            self.assertEqual(len(snapshot["chapter_drafts"]), 2)
            self.assertIn("1", snapshot["chapter_details"])
            self.assertEqual(snapshot["stream"]["target_chapters"], 2)
            self.assertEqual(snapshot["stream"]["completed_chapters"], 2)
            self.assertEqual(snapshot["stream"]["detail_ready_chapters"], 2)
            self.assertTrue(snapshot["stream"]["outline_ready"])
            self.assertIn(snapshot["outline_data"]["title"], snapshot["novel"])

    def test_get_job_refreshes_outline_while_running(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            run_dir = Path(tmpdir) / "demo-run"
            run_dir.mkdir()
            (run_dir / "outline.md").write_text("# 临时大纲\n\n## 章节规划", encoding="utf-8")
            (run_dir / "story_state.json").write_text(
                json.dumps({"last_chapter": 0, "characters": {"沈墨": {"name": "沈墨"}}}, ensure_ascii=False),
                encoding="utf-8",
            )

            manager = JobManager(
                base_dir=Path.cwd(),
                example_spec_path=Path("examples/spec.example.json"),
                dotenv_path=Path(".env"),
            )
            job = JobRecord(id="demo123", status="running", run_dir=str(run_dir))
            manager._jobs[job.id] = replace(job)

            snapshot = manager.get_job(job.id)

            self.assertIn("临时大纲", snapshot["outline"])
            self.assertIn("story_state", snapshot)
            self.assertIn("沈墨", snapshot["story_state"]["characters"])

    def test_import_project_returns_resume_metadata(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            run_dir = generate_novel(
                {
                    "premise": "一个书吏发现县志会先写出第二天的命案。",
                    "chapter_count": 2,
                    "target_chars_per_chapter": 900,
                },
                GenerationOptions(
                    output_dir=Path(tmpdir),
                    dry_run=True,
                    dotenv_path=None,
                ),
            )

            manager = JobManager(
                base_dir=Path.cwd(),
                example_spec_path=Path("examples/spec.example.json"),
                dotenv_path=Path(".env"),
            )
            project = manager.import_project(str(run_dir))

            self.assertEqual(project["run_dir"], str(run_dir))
            self.assertEqual(project["completed_chapters"], 2)
            self.assertEqual(project["existing_target_chapters"], 2)
            self.assertEqual(project["supported_modes"], ["resume", "rewrite"])
            self.assertEqual(project["default_mode"], "resume")
            self.assertEqual(project["request"]["premise"], "一个书吏发现县志会先写出第二天的命案。")
            self.assertEqual(project["output_dir"], str(run_dir.parent))


if __name__ == "__main__":
    unittest.main()
