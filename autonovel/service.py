from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from autonovel.config import load_runtime_env
from autonovel.generator import DryRunStoryGenerator, OpenAIStoryGenerator
from autonovel.models import ChapterDraft, NovelRequest, Outline
from autonovel.openai_client import build_client_from_env
from autonovel.pipeline import NovelPipeline


ProgressCallback = Optional[Callable[[str], None]]


@dataclass
class GenerationOptions:
    output_dir: Path = Path("outputs")
    model: Optional[str] = None
    dry_run: bool = False
    api_key: Optional[str] = None
    dotenv_path: Optional[Path] = Path(".env")
    resume_from: Optional[Path] = None
    project_mode: str = "resume"


@dataclass
class ProjectSnapshot:
    run_dir: Path
    request: NovelRequest
    outline: Outline
    chapters: List[ChapterDraft]


def lines_to_list(text: str) -> List[str]:
    return [line.strip() for line in text.splitlines() if line.strip()]


def inspect_project(project_dir: Path) -> Dict[str, Any]:
    if not str(project_dir).strip():
        raise ValueError("项目目录不能为空。")
    snapshot = load_project_snapshot(project_dir)
    completed_chapters = len(snapshot.chapters)
    existing_target = len(snapshot.outline.chapter_outline)
    return {
        "run_dir": str(snapshot.run_dir),
        "title": snapshot.outline.title,
        "completed_chapters": completed_chapters,
        "existing_target_chapters": existing_target,
        "next_chapter_number": completed_chapters + 1,
        "supported_modes": ["resume", "rewrite"],
        "default_mode": "resume",
        "request": {
            **snapshot.request.to_dict(),
            "novel_type": snapshot.request.genre,
        },
    }


def load_project_snapshot(project_dir: Path) -> ProjectSnapshot:
    run_dir = Path(project_dir).expanduser()
    if not run_dir.exists() or not run_dir.is_dir():
        raise FileNotFoundError(f"项目目录不存在：{run_dir}")

    request_path = run_dir / "request.json"
    outline_path = run_dir / "outline.json"
    if not request_path.exists():
        raise FileNotFoundError(f"缺少 request.json：{request_path}")
    if not outline_path.exists():
        raise FileNotFoundError(f"缺少 outline.json：{outline_path}")

    request = NovelRequest.from_dict(json.loads(request_path.read_text(encoding="utf-8")))
    outline = Outline.from_dict(json.loads(outline_path.read_text(encoding="utf-8")))
    chapters = _load_contiguous_chapters(run_dir)

    return ProjectSnapshot(
        run_dir=run_dir,
        request=request,
        outline=outline,
        chapters=chapters,
    )


def _load_contiguous_chapters(run_dir: Path) -> List[ChapterDraft]:
    chapters: List[ChapterDraft] = []
    chapter_number = 1
    while True:
        json_path = run_dir / f"chapter-{chapter_number:02d}.json"
        md_path = run_dir / f"chapter-{chapter_number:02d}.md"
        chapter: Optional[ChapterDraft] = None
        if json_path.exists():
            chapter = ChapterDraft.from_dict(json.loads(json_path.read_text(encoding="utf-8")))
        elif md_path.exists():
            chapter = _parse_chapter_markdown(md_path, chapter_number)
        else:
            break

        if chapter.chapter_number != chapter_number:
            chapter.chapter_number = chapter_number
        chapters.append(chapter)
        chapter_number += 1
    return chapters


def _parse_chapter_markdown(path: Path, chapter_number: int) -> ChapterDraft:
    text = path.read_text(encoding="utf-8").strip()
    if not text:
        raise ValueError(f"章节 Markdown 为空：{path}")

    title_match = re.match(r"^#\s+(.+?)\n", text)
    title = title_match.group(1).strip() if title_match else f"第{chapter_number}章"

    summary_match = re.search(
        r"\n\n>\s*本章总结：(?P<recap>.*?)\n\n>\s*章末钩子：(?P<hook>.*)\s*$",
        text,
        flags=re.DOTALL,
    )
    recap = ""
    ending_hook = ""
    body_text = text
    if summary_match:
        recap = summary_match.group("recap").strip()
        ending_hook = summary_match.group("hook").strip()
        body_text = text[: summary_match.start()].rstrip()

    if body_text.startswith("#"):
        split_index = body_text.find("\n\n")
        if split_index != -1:
            body_text = body_text[split_index + 2 :].strip()

    return ChapterDraft(
        chapter_number=chapter_number,
        title=title,
        recap=recap,
        body_markdown=body_text,
        ending_hook=ending_hook,
    )


def _merge_request_payloads(base_request: NovelRequest, overrides: Dict[str, Any]) -> Dict[str, Any]:
    merged = base_request.to_dict()
    for key, value in overrides.items():
        merged[key] = value
    return merged


def generate_novel(
    request_data: Dict[str, Any],
    options: GenerationOptions,
    progress_callback: ProgressCallback = None,
) -> Path:
    runtime_env = load_runtime_env(options.dotenv_path)
    if options.api_key:
        runtime_env["OPENAI_API_KEY"] = options.api_key.strip()

    model = (options.model or runtime_env.get("AUTONOVEL_MODEL") or "mimo-v2-flash").strip()

    if options.dry_run:
        generator = DryRunStoryGenerator()
    else:
        client = build_client_from_env(runtime_env)
        generator = OpenAIStoryGenerator(client=client, model=model)

    pipeline = NovelPipeline(
        generator=generator,
        output_root=options.output_dir,
        progress_callback=progress_callback,
    )

    if options.resume_from is not None:
        snapshot = load_project_snapshot(options.resume_from)
        request = NovelRequest.from_dict(_merge_request_payloads(snapshot.request, request_data))
        if _normalize_project_mode(options.project_mode) == "rewrite":
            return pipeline.rewrite(
                request=request,
                run_dir=snapshot.run_dir,
            )
        return pipeline.resume(
            request=request,
            run_dir=snapshot.run_dir,
            outline=snapshot.outline,
            existing_chapters=snapshot.chapters,
        )

    request = NovelRequest.from_dict(request_data)
    return pipeline.run(request)


def _normalize_project_mode(value: str | None) -> str:
    normalized = str(value or "").strip().lower()
    if normalized == "rewrite":
        return "rewrite"
    return "resume"
