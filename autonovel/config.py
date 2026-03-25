from __future__ import annotations

import os
from pathlib import Path
from typing import Dict, Optional


def parse_dotenv(content: str) -> Dict[str, str]:
    values: Dict[str, str] = {}
    for raw_line in content.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        if not key:
            continue
        value = value.strip()
        if value and value[0] == value[-1] and value[0] in {'"', "'"}:
            value = value[1:-1]
        values[key] = value
    return values


def load_dotenv_file(path: Path) -> Dict[str, str]:
    if not path.exists() or not path.is_file():
        return {}
    return parse_dotenv(path.read_text(encoding="utf-8"))


def load_runtime_env(dotenv_path: Optional[Path] = None) -> Dict[str, str]:
    env = dict(os.environ)
    if dotenv_path is None:
        return env

    dotenv_values = load_dotenv_file(dotenv_path)
    merged = dict(dotenv_values)
    merged.update(env)
    return merged

