from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, Dict, Optional

from autonovel.openai_client import OpenAIAPIError
from autonovel.service import GenerationOptions, generate_novel


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="自动写小说 CLI")
    subparsers = parser.add_subparsers(dest="command", required=True)

    write_parser = subparsers.add_parser("write", help="生成小说大纲和章节")
    write_parser.add_argument("--spec-file", type=Path, help="JSON 格式的小说需求文件")
    write_parser.add_argument("--premise", help="故事 premise")
    write_parser.add_argument("--genre", help="题材")
    write_parser.add_argument("--setting", help="故事背景")
    write_parser.add_argument("--hook", dest="core_hook", help="核心爆点")
    write_parser.add_argument("--audience", dest="target_reader", help="目标读者")
    write_parser.add_argument("--tone", help="整体氛围")
    write_parser.add_argument("--style", dest="writing_style", help="文风")
    write_parser.add_argument("--chapters", dest="chapter_count", type=int, help="章节数")
    write_parser.add_argument(
        "--chars-per-chapter",
        dest="target_chars_per_chapter",
        type=int,
        help="目标单章字数",
    )
    write_parser.add_argument("--language", help="输出语言，默认 zh-CN")
    write_parser.add_argument(
        "--must-include",
        action="append",
        default=[],
        help="必须包含的元素，可多次传入",
    )
    write_parser.add_argument(
        "--avoid",
        action="append",
        default=[],
        help="需要避免的元素，可多次传入",
    )
    write_parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("outputs"),
        help="结果输出目录，默认 outputs/",
    )
    write_parser.add_argument(
        "--model",
        help="OpenAI 模型名，默认读取环境变量/.env 中的 AUTONOVEL_MODEL 或 mimo-v2-flash",
    )
    write_parser.add_argument(
        "--dry-run",
        action="store_true",
        help="离线演示模式，不调用 OpenAI API",
    )
    write_parser.add_argument(
        "--dotenv-file",
        type=Path,
        default=Path(".env"),
        help="环境变量文件路径，默认 .env",
    )
    write_parser.add_argument(
        "--resume-dir",
        type=Path,
        help="导入一个已生成到一半的项目目录，在原目录里断点续写",
    )
    return parser


def load_spec(path: Optional[Path]) -> Dict[str, Any]:
    if path is None:
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def merge_request_data(spec_data: Dict[str, Any], args: argparse.Namespace) -> Dict[str, Any]:
    merged = dict(spec_data)
    for key in [
        "premise",
        "genre",
        "setting",
        "core_hook",
        "target_reader",
        "tone",
        "writing_style",
        "chapter_count",
        "target_chars_per_chapter",
        "language",
    ]:
        value = getattr(args, key, None)
        if value not in (None, ""):
            merged[key] = value

    if args.must_include:
        merged["must_include"] = list(spec_data.get("must_include", [])) + args.must_include
    if args.avoid:
        merged["avoid"] = list(spec_data.get("avoid", [])) + args.avoid
    return merged


def run_write(args: argparse.Namespace) -> int:
    request_data = merge_request_data(load_spec(args.spec_file), args)
    run_dir = generate_novel(
        request_data,
        GenerationOptions(
            output_dir=args.output_dir,
            model=args.model,
            dry_run=args.dry_run,
            dotenv_path=args.dotenv_file,
            resume_from=args.resume_dir,
        ),
    )
    print(f"小说已生成到: {run_dir}")
    print(f"总稿路径: {run_dir / 'novel.md'}")
    print(f"大纲路径: {run_dir / 'outline.md'}")
    return 0


def main(argv: Optional[list] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        if args.command == "write":
            return run_write(args)
    except (ValueError, OpenAIAPIError, json.JSONDecodeError) as exc:
        parser.error(str(exc))
    return 1
