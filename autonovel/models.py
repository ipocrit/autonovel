from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List


def _coerce_string_list(value: Any) -> List[str]:
    if value is None:
        return []
    if isinstance(value, list):
        return [str(item).strip() for item in value if str(item).strip()]
    if isinstance(value, str):
        stripped = value.strip()
        return [stripped] if stripped else []
    raise TypeError("Expected a string or a list of strings.")


@dataclass
class NovelRequest:
    premise: str
    genre: str = "都市爽文"
    setting: str = ""
    core_hook: str = ""
    target_reader: str = "中文网文读者"
    tone: str = "节奏快、强冲突、强悬念"
    writing_style: str = "中文连载小说"
    chapter_count: int = 6
    target_chars_per_chapter: int = 1800
    must_include: List[str] = field(default_factory=list)
    avoid: List[str] = field(default_factory=list)
    language: str = "zh-CN"

    def validate(self) -> None:
        if not self.premise.strip():
            raise ValueError("`premise` 不能为空。")
        if self.chapter_count <= 0:
            raise ValueError("`chapter_count` 必须大于 0。")
        if self.target_chars_per_chapter < 400:
            raise ValueError("`target_chars_per_chapter` 不能小于 400。")

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "NovelRequest":
        request = cls(
            premise=str(data.get("premise", "")).strip(),
            genre=str(data.get("genre", "都市爽文")).strip() or "都市爽文",
            setting=str(data.get("setting", "")).strip(),
            core_hook=str(data.get("core_hook", "")).strip(),
            target_reader=str(data.get("target_reader", "中文网文读者")).strip() or "中文网文读者",
            tone=str(data.get("tone", "节奏快、强冲突、强悬念")).strip() or "节奏快、强冲突、强悬念",
            writing_style=str(data.get("writing_style", "中文连载小说")).strip() or "中文连载小说",
            chapter_count=int(data.get("chapter_count", 6)),
            target_chars_per_chapter=int(data.get("target_chars_per_chapter", 1800)),
            must_include=_coerce_string_list(data.get("must_include")),
            avoid=_coerce_string_list(data.get("avoid")),
            language=str(data.get("language", "zh-CN")).strip() or "zh-CN",
        )
        request.validate()
        return request


@dataclass
class CharacterProfile:
    name: str
    role: str
    goal: str
    flaw: str
    secret: str
    arc: str

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "CharacterProfile":
        return cls(
            name=str(data["name"]).strip(),
            role=str(data["role"]).strip(),
            goal=str(data["goal"]).strip(),
            flaw=str(data["flaw"]).strip(),
            secret=str(data["secret"]).strip(),
            arc=str(data["arc"]).strip(),
        )

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class ChapterBeat:
    chapter_number: int
    title: str
    goal: str
    conflict: str
    turning_point: str
    cliffhanger: str
    summary: str
    opening_anchor: str = ""
    continuity_must_keep: List[str] = field(default_factory=list)
    scene_outline: List[str] = field(default_factory=list)
    state_targets: List[str] = field(default_factory=list)
    ending_hook_execution: str = ""

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "ChapterBeat":
        return cls(
            chapter_number=int(data["chapter_number"]),
            title=str(data["title"]).strip(),
            goal=str(data["goal"]).strip(),
            conflict=str(data["conflict"]).strip(),
            turning_point=str(data["turning_point"]).strip(),
            cliffhanger=str(data["cliffhanger"]).strip(),
            summary=str(data["summary"]).strip(),
            opening_anchor=str(data.get("opening_anchor", "")).strip(),
            continuity_must_keep=_coerce_string_list(data.get("continuity_must_keep")),
            scene_outline=_coerce_string_list(data.get("scene_outline")),
            state_targets=_coerce_string_list(data.get("state_targets")),
            ending_hook_execution=str(data.get("ending_hook_execution", "")).strip(),
        )

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    def has_detailed_outline(self) -> bool:
        return any(
            [
                self.opening_anchor.strip(),
                self.continuity_must_keep,
                self.scene_outline,
                self.state_targets,
                self.ending_hook_execution.strip(),
            ]
        )


@dataclass
class Outline:
    title: str
    one_liner: str
    selling_points: List[str]
    world_bible: List[str]
    style_rules: List[str]
    main_characters: List[CharacterProfile]
    chapter_outline: List[ChapterBeat]

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Outline":
        return cls(
            title=str(data["title"]).strip(),
            one_liner=str(data["one_liner"]).strip(),
            selling_points=_coerce_string_list(data.get("selling_points")),
            world_bible=_coerce_string_list(data.get("world_bible")),
            style_rules=_coerce_string_list(data.get("style_rules")),
            main_characters=[CharacterProfile.from_dict(item) for item in data.get("main_characters", [])],
            chapter_outline=[ChapterBeat.from_dict(item) for item in data.get("chapter_outline", [])],
        )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "title": self.title,
            "one_liner": self.one_liner,
            "selling_points": list(self.selling_points),
            "world_bible": list(self.world_bible),
            "style_rules": list(self.style_rules),
            "main_characters": [item.to_dict() for item in self.main_characters],
            "chapter_outline": [item.to_dict() for item in self.chapter_outline],
        }


@dataclass
class ChapterDraft:
    chapter_number: int
    title: str
    recap: str
    body_markdown: str
    ending_hook: str

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "ChapterDraft":
        return cls(
            chapter_number=int(data["chapter_number"]),
            title=str(data["title"]).strip(),
            recap=str(data["recap"]).strip(),
            body_markdown=str(data["body_markdown"]).strip(),
            ending_hook=str(data["ending_hook"]).strip(),
        )

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)
