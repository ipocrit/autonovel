from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Callable, Dict, List, Optional

from autonovel.docx_export import export_novel_docx
from autonovel.generator import StoryGenerator
from autonovel.models import ChapterBeat, ChapterDraft, NovelRequest, Outline
from autonovel.utils import chapter_heading, ensure_dir, slugify, timestamp_slug, write_json, write_text
from autonovel.webnovel_overlay import export_webnovel_assets


class NovelPipeline:
    def __init__(
        self,
        generator: StoryGenerator,
        output_root: Path,
        progress_callback: Optional[Callable[[str], None]] = None,
    ) -> None:
        self.generator = generator
        self.output_root = output_root
        self.progress_callback = progress_callback

    def run(self, request: NovelRequest) -> Path:
        request.validate()
        run_dir = ensure_dir(
            self.output_root / f"{timestamp_slug()}-{slugify(request.genre)}"
        )
        self._notify(f"已创建输出目录：{run_dir}")
        self._run_fresh_project(run_dir, request)
        return run_dir

    def rewrite(
        self,
        request: NovelRequest,
        run_dir: Path,
    ) -> Path:
        request.validate()
        run_dir = ensure_dir(run_dir)
        self._notify(f"已加载重写项目：{run_dir}")
        backup_dir = self._backup_existing_project_artifacts(run_dir)
        if backup_dir is not None:
            self._notify(f"已备份旧稿到：{backup_dir}")
        else:
            self._notify("未发现可备份旧稿，将直接从第 1 章重写。")
        self._run_fresh_project(run_dir, request)
        return run_dir

    def _run_fresh_project(self, run_dir: Path, request: NovelRequest) -> None:
        
        self._notify("正在生成小说大纲...")
        outline = self.generator.generate_outline(request)
        self._write_request_and_outline(run_dir, request, outline)
        self._persist_story_state(run_dir)
        self._notify("大纲生成完成，开始逐章生成细化大纲。")

        chapters: List[ChapterDraft] = []
        self._generate_missing_chapter_details(
            run_dir=run_dir,
            request=request,
            outline=outline,
            chapters=chapters,
            start_index=0,
            target_chapter_count=request.chapter_count,
        )
        self._notify("细化大纲生成完成，开始逐章扩写。")
        self._generate_missing_chapters(
            run_dir=run_dir,
            request=request,
            outline=outline,
            chapters=chapters,
            start_index=0,
            target_chapter_count=request.chapter_count,
        )
        self._finalize_project(run_dir, request, outline, chapters)

    def resume(
        self,
        request: NovelRequest,
        run_dir: Path,
        outline: Outline,
        existing_chapters: List[ChapterDraft],
    ) -> Path:
        request.validate()
        run_dir = ensure_dir(run_dir)
        self._notify(f"已加载续写项目：{run_dir}")
        self._hydrate_story_state(run_dir, request, outline, existing_chapters)

        completed_count = len(existing_chapters)
        if request.chapter_count < completed_count:
            raise ValueError(
                f"目标章节数 {request.chapter_count} 不能小于已完成章节数 {completed_count}。"
            )

        outline = self._prepare_outline_for_resume(request, outline)
        self._write_request_and_outline(run_dir, request, outline)

        if completed_count >= request.chapter_count:
            self._notify(
                f"已识别到已完成 {completed_count}/{request.chapter_count} 章，无需继续扩写，正在重建整稿。"
            )
            chapters = list(existing_chapters[: request.chapter_count])
            self._finalize_project(run_dir, request, outline, chapters)
            return run_dir

        self._notify(
            f"已识别到已完成 {completed_count}/{request.chapter_count} 章，先补齐后续细化大纲，再从第 {completed_count + 1} 章继续。"
        )
        chapters = list(existing_chapters[: request.chapter_count])
        self._generate_missing_chapter_details(
            run_dir=run_dir,
            request=request,
            outline=outline,
            chapters=chapters,
            start_index=completed_count,
            target_chapter_count=request.chapter_count,
        )
        self._generate_missing_chapters(
            run_dir=run_dir,
            request=request,
            outline=outline,
            chapters=chapters,
            start_index=completed_count,
            target_chapter_count=request.chapter_count,
        )
        self._finalize_project(run_dir, request, outline, chapters)
        return run_dir

    def _backup_existing_project_artifacts(self, run_dir: Path) -> Path | None:
        artifact_names = {
            "request.json",
            "outline.json",
            "outline.md",
            "novel.md",
            "manifest.json",
            "story_state.json",
            "连续性审查.json",
            "连续性审查.md",
        }
        directory_names = {
            "word",
            ".webnovel",
            "设定集",
            "大纲",
        }
        candidates: List[Path] = []

        for name in artifact_names:
            path = run_dir / name
            if path.exists():
                candidates.append(path)

        for name in directory_names:
            path = run_dir / name
            if path.exists():
                candidates.append(path)

        for pattern in ("chapter-*.json", "chapter-*.md"):
            candidates.extend(
                path for path in run_dir.glob(pattern)
                if path.exists()
            )

        unique_candidates: List[Path] = []
        seen: set[Path] = set()
        for path in candidates:
            if path in seen:
                continue
            seen.add(path)
            unique_candidates.append(path)

        if not unique_candidates:
            return None

        backup_dir = ensure_dir(run_dir / ".rewrite-backups" / timestamp_slug())
        for path in unique_candidates:
            shutil.move(str(path), str(backup_dir / path.name))
        return backup_dir

    def _notify(self, message: str) -> None:
        if self.progress_callback is not None:
            self.progress_callback(message)

    def _write_request_and_outline(
        self,
        run_dir: Path,
        request: NovelRequest,
        outline: Outline,
    ) -> None:
        write_json(run_dir / "request.json", request.to_dict())
        self._write_outline_artifacts(run_dir, outline)

    def _write_outline_artifacts(self, run_dir: Path, outline: Outline) -> None:
        write_json(run_dir / "outline.json", outline.to_dict())
        write_text(run_dir / "outline.md", self._render_outline_markdown(outline))
        for beat in outline.chapter_outline:
            if not beat.has_detailed_outline():
                continue
            chapter_prefix = f"chapter-{beat.chapter_number:02d}-outline"
            write_json(run_dir / f"{chapter_prefix}.json", beat.to_dict())
            write_text(
                run_dir / f"{chapter_prefix}.md",
                self._render_chapter_outline_markdown(beat),
            )

    def _save_chapter_artifacts(self, run_dir: Path, chapter: ChapterDraft) -> None:
        chapter_prefix = f"chapter-{chapter.chapter_number:02d}"
        write_json(run_dir / f"{chapter_prefix}.json", chapter.to_dict())
        write_text(
            run_dir / f"{chapter_prefix}.md",
            self._render_chapter_markdown(chapter),
        )
        self._persist_story_state(run_dir)

    def _generate_missing_chapter_details(
        self,
        *,
        run_dir: Path,
        request: NovelRequest,
        outline: Outline,
        chapters: List[ChapterDraft],
        start_index: int,
        target_chapter_count: int,
    ) -> None:
        total_chapters = target_chapter_count
        for beat in outline.chapter_outline[start_index:target_chapter_count]:
            if beat.has_detailed_outline():
                self._write_outline_artifacts(run_dir, outline)
                continue
            self._notify(
                f"正在细化第 {beat.chapter_number}/{total_chapters} 章大纲：{chapter_heading(beat.chapter_number, beat.title)}"
            )
            detailed_beat = self.generator.generate_chapter_detail(request, outline, beat, chapters)
            outline.chapter_outline[beat.chapter_number - 1] = detailed_beat
            self._write_outline_artifacts(run_dir, outline)
            self._notify(f"第 {beat.chapter_number} 章细化大纲已保存。")

    def _generate_missing_chapters(
        self,
        *,
        run_dir: Path,
        request: NovelRequest,
        outline: Outline,
        chapters: List[ChapterDraft],
        start_index: int,
        target_chapter_count: int,
    ) -> None:
        total_chapters = target_chapter_count
        for beat in outline.chapter_outline[start_index:target_chapter_count]:
            self._notify(
                f"正在生成第 {beat.chapter_number}/{total_chapters} 章：{chapter_heading(beat.chapter_number, beat.title)}"
            )
            chapter = self.generator.generate_chapter(request, outline, beat, chapters)
            chapters.append(chapter)
            self._save_chapter_artifacts(run_dir, chapter)
            self._notify(f"第 {beat.chapter_number} 章已保存。")

    def _prepare_outline_for_resume(self, request: NovelRequest, outline: Outline) -> Outline:
        if len(outline.chapter_outline) >= request.chapter_count:
            outline.chapter_outline = outline.chapter_outline[: request.chapter_count]
            self._normalize_outline_numbers(outline)
            return outline

        existing_count = len(outline.chapter_outline)
        self._notify(f"现有大纲为 {existing_count} 章，正在补齐到 {request.chapter_count} 章。")
        extended_outline = self.generator.generate_outline(request)
        merged_outline = Outline(
            title=outline.title or extended_outline.title,
            one_liner=outline.one_liner or extended_outline.one_liner,
            selling_points=list(outline.selling_points or extended_outline.selling_points),
            world_bible=list(outline.world_bible or extended_outline.world_bible),
            style_rules=list(outline.style_rules or extended_outline.style_rules),
            main_characters=list(outline.main_characters or extended_outline.main_characters),
            chapter_outline=(
                list(outline.chapter_outline)
                + list(extended_outline.chapter_outline[existing_count: request.chapter_count])
            ),
        )
        self._normalize_outline_numbers(merged_outline)
        return merged_outline

    @staticmethod
    def _normalize_outline_numbers(outline: Outline) -> None:
        for index, beat in enumerate(outline.chapter_outline, start=1):
            beat.chapter_number = index

    def _finalize_project(
        self,
        run_dir: Path,
        request: NovelRequest,
        outline: Outline,
        chapters: List[ChapterDraft],
    ) -> None:
        write_text(run_dir / "novel.md", self._render_compiled_novel(outline, chapters))
        word_dir = ensure_dir(run_dir / "word")
        export_novel_docx(word_dir / "novel.docx", request, outline, chapters)
        extra_artifacts = export_webnovel_assets(run_dir, request, outline, chapters)
        continuity_summary = self._load_continuity_summary(run_dir)
        write_json(
            run_dir / "manifest.json",
            self._build_manifest(request, outline, chapters, extra_artifacts, continuity_summary),
        )
        self._notify("整稿、Word 文档、WebNovel 资产与运行摘要已保存。")

    @staticmethod
    def _build_manifest(
        request: NovelRequest,
        outline: Outline,
        chapters: List[ChapterDraft],
        extra_artifacts: Optional[Dict[str, str]] = None,
        continuity_review: Optional[Dict[str, object]] = None,
    ) -> Dict[str, object]:
        artifacts = {
            "outline_markdown": "outline.md",
            "novel_markdown": "novel.md",
            "novel_docx": "word/novel.docx",
            "story_state": "story_state.json",
            "chapter_detail_pattern": "chapter-XX-outline.md",
        }
        if extra_artifacts:
            artifacts.update(extra_artifacts)
        return {
            "title": outline.title,
            "model_input": request.to_dict(),
            "chapter_count": len(chapters),
            "artifacts": artifacts,
            "continuity_review": continuity_review or {},
            "chapters": [
                {
                    "chapter_number": chapter.chapter_number,
                    "title": chapter.title,
                    "recap": chapter.recap,
                }
                for chapter in chapters
            ],
        }

    @staticmethod
    def _load_continuity_summary(run_dir: Path) -> Dict[str, object]:
        report_path = run_dir / "连续性审查.json"
        if not report_path.exists():
            return {}
        payload = json.loads(report_path.read_text(encoding="utf-8"))
        findings = payload.get("findings")
        if isinstance(findings, list):
            top_findings = findings[:5]
        else:
            top_findings = []
        return {
            "overall_score": payload.get("overall_score", 100.0),
            "severity_counts": payload.get("severity_counts", {}),
            "finding_count": payload.get("finding_count", 0),
            "top_findings": top_findings,
        }

    def _persist_story_state(self, run_dir: Path) -> None:
        exporter = getattr(self.generator, "export_story_state", None)
        if not callable(exporter):
            return
        state = exporter()
        if not isinstance(state, dict) or not state:
            return
        write_json(run_dir / "story_state.json", state)

    def _hydrate_story_state(
        self,
        run_dir: Path,
        request: NovelRequest,
        outline: Outline,
        chapters: List[ChapterDraft],
    ) -> None:
        loader = getattr(self.generator, "load_story_state", None)
        if not callable(loader):
            return
        story_state_path = run_dir / "story_state.json"
        if story_state_path.exists():
            loader(json.loads(story_state_path.read_text(encoding="utf-8")))
            return

        rebuilder = getattr(self.generator, "rebuild_story_state", None)
        if not callable(rebuilder):
            return
        rebuilt = rebuilder(request, outline, chapters)
        if isinstance(rebuilt, dict) and rebuilt:
            write_json(story_state_path, rebuilt)

    @staticmethod
    def _render_outline_markdown(outline: Outline) -> str:
        lines = [
            f"# {outline.title}",
            "",
            "## 一句话卖点",
            outline.one_liner,
            "",
            "## 卖点",
        ]
        lines.extend(f"- {item}" for item in outline.selling_points)
        lines.extend(["", "## 世界观规则"])
        lines.extend(f"- {item}" for item in outline.world_bible)
        lines.extend(["", "## 写作规则"])
        lines.extend(f"- {item}" for item in outline.style_rules)
        lines.extend(["", "## 主要角色"])
        for character in outline.main_characters:
            lines.append(f"- {character.name}：{character.role}；目标：{character.goal}；缺点：{character.flaw}；秘密：{character.secret}；弧光：{character.arc}")
        lines.extend(["", "## 章节规划"])
        for beat in outline.chapter_outline:
            lines.append(f"### {chapter_heading(beat.chapter_number, beat.title)}")
            lines.append(f"- 目标：{beat.goal}")
            lines.append(f"- 冲突：{beat.conflict}")
            lines.append(f"- 转折：{beat.turning_point}")
            lines.append(f"- 钩子：{beat.cliffhanger}")
            lines.append(f"- 摘要：{beat.summary}")
            if beat.has_detailed_outline():
                lines.append("- 开场承接：")
                lines.append(f"  {beat.opening_anchor}")
                lines.append("- 连续性必守：")
                lines.extend(f"  - {item}" for item in beat.continuity_must_keep)
                lines.append("- 场景拆解：")
                lines.extend(f"  - {item}" for item in beat.scene_outline)
                lines.append("- 本章结束状态：")
                lines.extend(f"  - {item}" for item in beat.state_targets)
                lines.append("- 章末落钩方式：")
                lines.append(f"  {beat.ending_hook_execution}")
            lines.append("")
        return "\n".join(lines).strip()

    @staticmethod
    def _render_chapter_outline_markdown(beat: ChapterBeat) -> str:
        lines = [
            f"# {chapter_heading(beat.chapter_number, beat.title)} 细化大纲",
            "",
            "## 章节目标",
            beat.goal,
            "",
            "## 核心冲突",
            beat.conflict,
            "",
            "## 关键转折",
            beat.turning_point,
            "",
            "## 开场承接",
            beat.opening_anchor or "未记录",
            "",
            "## 连续性必守",
        ]
        lines.extend(f"- {item}" for item in beat.continuity_must_keep or ["未记录"])
        lines.extend(["", "## 场景拆解"])
        lines.extend(f"{index}. {item}" for index, item in enumerate(beat.scene_outline or ["未记录"], start=1))
        lines.extend(["", "## 本章结束状态"])
        lines.extend(f"- {item}" for item in beat.state_targets or ["未记录"])
        lines.extend(["", "## 章末落钩方式", beat.ending_hook_execution or beat.cliffhanger])
        return "\n".join(lines).strip()

    @staticmethod
    def _render_chapter_markdown(chapter: ChapterDraft) -> str:
        return (
            f"# {chapter_heading(chapter.chapter_number, chapter.title)}\n\n"
            f"{chapter.body_markdown}\n\n"
            f"> 本章总结：{chapter.recap}\n\n"
            f"> 章末钩子：{chapter.ending_hook}"
        )

    @staticmethod
    def _render_compiled_novel(outline: Outline, chapters: List[ChapterDraft]) -> str:
        parts = [f"# {outline.title}", "", outline.one_liner, ""]
        for chapter in chapters:
            parts.append(f"## {chapter_heading(chapter.chapter_number, chapter.title)}")
            parts.append("")
            parts.append(chapter.body_markdown)
            parts.append("")
            parts.append(f"本章总结：{chapter.recap}")
            parts.append(f"章末钩子：{chapter.ending_hook}")
            parts.append("")
        return "\n".join(parts).strip()
