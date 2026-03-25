from __future__ import annotations

import copy
from typing import Dict, List, Protocol

from autonovel.models import CharacterProfile, ChapterBeat, ChapterDraft, NovelRequest, Outline
from autonovel.openai_client import JSONModelClient
from autonovel.prompts import (
    CHAPTER_SYSTEM,
    DETAILED_OUTLINE_SYSTEM,
    OUTLINE_SYSTEM,
    STATE_EXTRACT_SYSTEM,
    STATE_REPAIR_SYSTEM,
    STYLE_POLISH_SYSTEM,
    build_chapter_detail_prompt,
    build_chapter_prompt,
    build_outline_prompt,
    build_state_extraction_prompt,
    build_state_repair_prompt,
    build_style_polish_prompt,
)
from autonovel.story_state import (
    build_initial_story_state,
    detect_story_state_conflicts,
    empty_story_state_update,
    format_story_state_conflicts,
    merge_story_state,
    normalize_story_state,
)


OUTLINE_SCHEMA: Dict[str, object] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "title": {"type": "string", "minLength": 1},
        "one_liner": {"type": "string", "minLength": 1},
        "selling_points": {
            "type": "array",
            "items": {"type": "string", "minLength": 1},
            "minItems": 3,
        },
        "world_bible": {
            "type": "array",
            "items": {"type": "string", "minLength": 1},
            "minItems": 3,
        },
        "style_rules": {
            "type": "array",
            "items": {"type": "string", "minLength": 1},
            "minItems": 3,
        },
        "main_characters": {
            "type": "array",
            "minItems": 2,
            "items": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "name": {"type": "string", "minLength": 1},
                    "role": {"type": "string", "minLength": 1},
                    "goal": {"type": "string", "minLength": 1},
                    "flaw": {"type": "string", "minLength": 1},
                    "secret": {"type": "string", "minLength": 1},
                    "arc": {"type": "string", "minLength": 1},
                },
                "required": ["name", "role", "goal", "flaw", "secret", "arc"],
            },
        },
        "chapter_outline": {
            "type": "array",
            "minItems": 1,
            "items": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "chapter_number": {"type": "integer", "minimum": 1},
                    "title": {"type": "string", "minLength": 1},
                    "goal": {"type": "string", "minLength": 1},
                    "conflict": {"type": "string", "minLength": 1},
                    "turning_point": {"type": "string", "minLength": 1},
                    "cliffhanger": {"type": "string", "minLength": 1},
                    "summary": {"type": "string", "minLength": 1},
                },
                "required": [
                    "chapter_number",
                    "title",
                    "goal",
                    "conflict",
                    "turning_point",
                    "cliffhanger",
                    "summary",
                ],
            },
        },
    },
    "required": [
        "title",
        "one_liner",
        "selling_points",
        "world_bible",
        "style_rules",
        "main_characters",
        "chapter_outline",
    ],
}


CHAPTER_SCHEMA: Dict[str, object] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "chapter_number": {"type": "integer", "minimum": 1},
        "title": {"type": "string", "minLength": 1},
        "recap": {"type": "string", "minLength": 1},
        "body_markdown": {"type": "string", "minLength": 200},
        "ending_hook": {"type": "string", "minLength": 1},
    },
    "required": ["chapter_number", "title", "recap", "body_markdown", "ending_hook"],
}

CHAPTER_DETAIL_SCHEMA: Dict[str, object] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "chapter_number": {"type": "integer", "minimum": 1},
        "title": {"type": "string", "minLength": 1},
        "opening_anchor": {"type": "string", "minLength": 1},
        "continuity_must_keep": {
            "type": "array",
            "items": {"type": "string", "minLength": 1},
            "minItems": 2,
        },
        "scene_outline": {
            "type": "array",
            "items": {"type": "string", "minLength": 1},
            "minItems": 3,
        },
        "state_targets": {
            "type": "array",
            "items": {"type": "string", "minLength": 1},
            "minItems": 2,
        },
        "ending_hook_execution": {"type": "string", "minLength": 1},
    },
    "required": [
        "chapter_number",
        "title",
        "opening_anchor",
        "continuity_must_keep",
        "scene_outline",
        "state_targets",
        "ending_hook_execution",
    ],
}


STATE_SCHEMA: Dict[str, object] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "chapter_number": {"type": "integer", "minimum": 1},
        "character_updates": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "name": {"type": "string", "minLength": 1},
                    "cultivation_level": {"type": "string"},
                    "cultivation_change": {"type": "string"},
                    "status": {"type": "array", "items": {"type": "string"}},
                    "location": {"type": "string"},
                    "relationship_updates": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "additionalProperties": False,
                            "properties": {
                                "target": {"type": "string", "minLength": 1},
                                "status": {"type": "string"},
                                "change": {
                                    "type": "string",
                                    "enum": ["closer", "worse", "allied", "hostile", "unchanged", "unknown"],
                                },
                                "note": {"type": "string"},
                            },
                            "required": ["target", "status", "change", "note"],
                        },
                    },
                    "inventory_updates": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "additionalProperties": False,
                            "properties": {
                                "owner": {"type": "string"},
                                "item_name": {"type": "string", "minLength": 1},
                                "quantity_text": {"type": "string"},
                                "quantity_value": {"type": "integer", "minimum": -1},
                                "action": {
                                    "type": "string",
                                    "enum": ["gain", "loss", "consume", "set", "unchanged", "unknown"],
                                },
                                "note": {"type": "string"},
                            },
                            "required": [
                                "owner",
                                "item_name",
                                "quantity_text",
                                "quantity_value",
                                "action",
                                "note",
                            ],
                        },
                    },
                    "notes": {"type": "array", "items": {"type": "string"}},
                },
                "required": [
                    "name",
                    "cultivation_level",
                    "cultivation_change",
                    "status",
                    "location",
                    "relationship_updates",
                    "inventory_updates",
                    "notes",
                ],
            },
        },
        "shared_item_updates": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "owner": {"type": "string"},
                    "item_name": {"type": "string", "minLength": 1},
                    "quantity_text": {"type": "string"},
                    "quantity_value": {"type": "integer", "minimum": -1},
                    "action": {
                        "type": "string",
                        "enum": ["gain", "loss", "consume", "set", "unchanged", "unknown"],
                    },
                    "note": {"type": "string"},
                },
                "required": ["owner", "item_name", "quantity_text", "quantity_value", "action", "note"],
            },
        },
        "new_facts": {"type": "array", "items": {"type": "string"}},
        "resolved_threads": {"type": "array", "items": {"type": "string"}},
        "open_threads": {"type": "array", "items": {"type": "string"}},
    },
    "required": [
        "chapter_number",
        "character_updates",
        "shared_item_updates",
        "new_facts",
        "resolved_threads",
        "open_threads",
    ],
}


class StoryGenerator(Protocol):
    def generate_outline(self, request: NovelRequest) -> Outline:
        ...

    def generate_chapter_detail(
        self,
        request: NovelRequest,
        outline: Outline,
        beat: ChapterBeat,
        previous_chapters: List[ChapterDraft],
    ) -> ChapterBeat:
        ...

    def generate_chapter(
        self,
        request: NovelRequest,
        outline: Outline,
        beat: ChapterBeat,
        previous_chapters: List[ChapterDraft],
    ) -> ChapterDraft:
        ...


class OpenAIStoryGenerator:
    STYLE_POLISH_MARKERS = (
        "仿佛",
        "似乎",
        "骤然",
        "下一秒",
        "就在这时",
        "没有时间犹豫",
        "寒意从脊背窜起",
        "寒意从脊椎窜起",
        "命运的齿轮",
        "空气仿佛凝固",
        "他知道",
        "她知道",
        "别无选择",
        "心里一沉",
        "这个念头",
    )
    STRONG_STYLE_POLISH_MARKERS = (
        "空气仿佛凝固",
        "没有时间犹豫",
        "寒意从脊背窜起",
        "寒意从脊椎窜起",
        "命运的齿轮",
        "就在这时",
    )
    REPETITIVE_STYLE_POLISH_MARKERS = (
        "他知道",
        "她知道",
        "别无选择",
        "这个念头",
        "心里一沉",
    )

    def __init__(self, client: JSONModelClient, model: str) -> None:
        self.client = client
        self.model = model
        self._story_state: Dict[str, object] = {}

    def generate_outline(self, request: NovelRequest) -> Outline:
        payload = self.client.generate_json(
            model=self.model,
            instructions=OUTLINE_SYSTEM,
            prompt=build_outline_prompt(request),
            schema_name="novel_outline",
            schema=OUTLINE_SCHEMA,
        )
        outline = Outline.from_dict(self._sanitize_outline_payload(payload, request))
        self._normalize_outline(outline, request.chapter_count)
        self._story_state = {}
        return outline

    def generate_chapter_detail(
        self,
        request: NovelRequest,
        outline: Outline,
        beat: ChapterBeat,
        previous_chapters: List[ChapterDraft],
    ) -> ChapterBeat:
        self._ensure_story_state(request, outline)
        payload = self.client.generate_json(
            model=self.model,
            instructions=DETAILED_OUTLINE_SYSTEM,
            prompt=build_chapter_detail_prompt(
                request,
                outline,
                beat,
                previous_chapters,
                story_state=self._story_state,
            ),
            schema_name=f"chapter_{beat.chapter_number}_detail",
            schema=CHAPTER_DETAIL_SCHEMA,
            max_output_tokens=7000,
        )
        return ChapterBeat.from_dict(self._sanitize_chapter_detail_payload(payload, beat, request))

    def generate_chapter(
        self,
        request: NovelRequest,
        outline: Outline,
        beat: ChapterBeat,
        previous_chapters: List[ChapterDraft],
    ) -> ChapterDraft:
        self._ensure_story_state(request, outline)
        payload = self.client.generate_json(
            model=self.model,
            instructions=CHAPTER_SYSTEM,
            prompt=build_chapter_prompt(
                request,
                outline,
                beat,
                previous_chapters,
                story_state=self._story_state,
            ),
            schema_name=f"chapter_{beat.chapter_number}",
            schema=CHAPTER_SCHEMA,
            max_output_tokens=18000,
        )
        chapter = ChapterDraft.from_dict(self._sanitize_chapter_payload(payload, beat))
        if chapter.chapter_number != beat.chapter_number:
            chapter.chapter_number = beat.chapter_number
        if not chapter.title:
            chapter.title = beat.title
        chapter = self._polish_chapter_if_needed(request, outline, beat, chapter)
        chapter = self._repair_state_conflicts_if_needed(
            request,
            outline,
            beat,
            previous_chapters,
            chapter,
        )
        return chapter

    def export_story_state(self) -> Dict[str, object]:
        return copy.deepcopy(normalize_story_state(self._story_state))

    def load_story_state(self, story_state: Dict[str, object]) -> None:
        self._story_state = normalize_story_state(story_state)

    def rebuild_story_state(
        self,
        request: NovelRequest,
        outline: Outline,
        chapters: List[ChapterDraft],
    ) -> Dict[str, object]:
        self._story_state = build_initial_story_state(request, outline)
        beat_lookup = {beat.chapter_number: beat for beat in outline.chapter_outline}
        previous_chapters: List[ChapterDraft] = []
        for chapter in chapters:
            beat = beat_lookup.get(chapter.chapter_number)
            if beat is None:
                previous_chapters.append(chapter)
                continue
            update = self._extract_story_state_update(request, outline, beat, chapter)
            self._story_state = merge_story_state(self._story_state, update)
            previous_chapters.append(chapter)
        return self.export_story_state()

    @staticmethod
    def _normalize_outline(outline: Outline, chapter_count: int) -> None:
        if len(outline.chapter_outline) < chapter_count:
            raise ValueError(
                f"模型只返回了 {len(outline.chapter_outline)} 章规划，少于要求的 {chapter_count} 章。"
            )
        outline.chapter_outline = outline.chapter_outline[:chapter_count]
        for index, beat in enumerate(outline.chapter_outline, start=1):
            beat.chapter_number = index

    @staticmethod
    def _string_list(value: object) -> List[str]:
        if isinstance(value, list):
            return [str(item).strip() for item in value if str(item).strip()]
        if isinstance(value, str):
            stripped = value.strip()
            return [stripped] if stripped else []
        return []

    @classmethod
    def _string_list_with_fallback(
        cls,
        value: object,
        fallback_items: List[str],
        min_items: int,
    ) -> List[str]:
        items = cls._string_list(value)
        for fallback in fallback_items:
            cleaned = str(fallback).strip()
            if cleaned and cleaned not in items:
                items.append(cleaned)
            if len(items) >= min_items:
                break
        return items[:max(min_items, len(items))]

    @classmethod
    def _sanitize_outline_payload(
        cls,
        payload: Dict[str, object],
        request: NovelRequest,
    ) -> Dict[str, object]:
        data = dict(payload)
        title = str(data.get("title", "")).strip() or f"《{request.genre}策划案》"
        one_liner = str(data.get("one_liner", "")).strip() or request.premise

        setting_fallback = request.setting or "世界观服务于 premise，并保证异常规则可被追踪验证。"
        hook_fallback = request.core_hook or "主角每推进一步都要付出实际代价。"
        tone_fallback = request.tone or "节奏快、强冲突、强悬念"
        style_fallback = request.writing_style or "中文连载小说"

        selling_points = cls._string_list_with_fallback(
            data.get("selling_points"),
            [
                hook_fallback,
                f"{request.genre}题材卖点明确且持续升级。",
                "每章结尾保留清晰追更钩子。",
            ],
            min_items=3,
        )
        world_bible = cls._string_list_with_fallback(
            data.get("world_bible"),
            [
                setting_fallback,
                "世界规则必须能够推动主角做出代价明确的选择。",
                "权力、情感与异常机制会相互影响，而不是平行存在。",
            ],
            min_items=3,
        )
        style_rules = cls._string_list_with_fallback(
            data.get("style_rules"),
            [
                style_fallback,
                tone_fallback,
                "信息通过事件和对话释放，不靠长段解释。",
            ],
            min_items=3,
        )

        raw_characters = data.get("main_characters")
        sanitized_characters: List[Dict[str, str]] = []
        if isinstance(raw_characters, list):
            for index, item in enumerate(raw_characters):
                raw = item if isinstance(item, dict) else {}
                role_fallback = "主角" if index == 0 else "关键人物"
                sanitized_characters.append(
                    {
                        "name": str(raw.get("name", "")).strip() or ("主角" if index == 0 else f"角色{index + 1}"),
                        "role": str(raw.get("role", "")).strip() or role_fallback,
                        "goal": str(raw.get("goal", "")).strip() or "在权力夹缝中争取主动权",
                        "flaw": str(raw.get("flaw", "")).strip() or "过度相信自己当前掌握的信息",
                        "secret": str(raw.get("secret", "")).strip() or "隐藏着不能公开的过去与筹码",
                        "arc": str(raw.get("arc", "")).strip() or "从被动求生走向主动布局",
                    }
                )

        while len(sanitized_characters) < 2:
            index = len(sanitized_characters)
            sanitized_characters.append(
                {
                    "name": "主角" if index == 0 else f"关键角色{index + 1}",
                    "role": "主角" if index == 0 else "危险盟友",
                    "goal": "在不断升级的危机中保住自己并反制敌人",
                    "flaw": "掌握的信息始终不完整，判断容易被误导",
                    "secret": "与核心异常或旧案存在直接关联",
                    "arc": "从自保转向主动制定规则",
                }
            )

        raw_chapter_outline = data.get("chapter_outline")
        sanitized_chapters: List[Dict[str, object]] = []
        if isinstance(raw_chapter_outline, list):
            for index, item in enumerate(raw_chapter_outline, start=1):
                raw = item if isinstance(item, dict) else {}
                title_fallback = f"第{index}章：局势升级"
                goal = str(raw.get("goal", "")).strip() or f"围绕“{request.premise[:24]}”推进关键目标"
                conflict = str(raw.get("conflict", "")).strip() or hook_fallback
                turning_point = str(raw.get("turning_point", "")).strip() or "局势在章末发生关键反转"
                cliffhanger = str(raw.get("cliffhanger", "")).strip() or turning_point
                summary = str(raw.get("summary", "")).strip() or turning_point or cliffhanger or goal
                sanitized_chapters.append(
                    {
                        "chapter_number": index,
                        "title": str(raw.get("title", "")).strip() or title_fallback,
                        "goal": goal,
                        "conflict": conflict,
                        "turning_point": turning_point,
                        "cliffhanger": cliffhanger,
                        "summary": summary,
                    }
                )

        while len(sanitized_chapters) < request.chapter_count:
            index = len(sanitized_chapters) + 1
            sanitized_chapters.append(
                {
                    "chapter_number": index,
                    "title": f"第{index}章：局势升级",
                    "goal": f"推进与“{request.premise[:24]}”相关的主线目标",
                    "conflict": hook_fallback,
                    "turning_point": "主角在章末得到更危险的新信息",
                    "cliffhanger": "新的选择会带来更高代价",
                    "summary": "本章让危机和悬念同步升级，为下一章埋下强钩子。",
                }
            )

        return {
            "title": title,
            "one_liner": one_liner,
            "selling_points": selling_points,
            "world_bible": world_bible,
            "style_rules": style_rules,
            "main_characters": sanitized_characters,
            "chapter_outline": sanitized_chapters,
        }

    @staticmethod
    def _sanitize_chapter_payload(
        payload: Dict[str, object],
        beat: ChapterBeat,
    ) -> Dict[str, object]:
        data = dict(payload)
        body_markdown = str(data.get("body_markdown", "")).strip()
        if not body_markdown:
            body_markdown = (
                f"{beat.summary}\n\n"
                f"本章核心冲突是：{beat.conflict}。\n\n"
                f"章节转折落在：{beat.turning_point}。"
            )

        def clean_optional_text(value: object) -> str:
            text = str(value or "").strip()
            lowered = text.lower()
            if lowered in {"none", "null", "n/a"}:
                return ""
            if text in {"无", "无。", "暂无", "暂无。", "-", "--", "（无）", "(无)"}:
                return ""
            if lowered.startswith(("无（", "无(", "暂无（", "暂无(")):
                return ""
            return text

        return {
            "chapter_number": int(data.get("chapter_number", beat.chapter_number)),
            "title": clean_optional_text(data.get("title")) or beat.title,
            "recap": clean_optional_text(data.get("recap")) or beat.summary,
            "body_markdown": body_markdown,
            "ending_hook": clean_optional_text(data.get("ending_hook")) or beat.cliffhanger,
        }

    def _sanitize_chapter_detail_payload(
        self,
        payload: Dict[str, object],
        beat: ChapterBeat,
        request: NovelRequest,
    ) -> Dict[str, object]:
        data = dict(payload)
        previous_hook = beat.cliffhanger.strip()
        opening_anchor = str(data.get("opening_anchor", "")).strip() or (
            f"开场先承接上一章留下的问题：{previous_hook or beat.summary}"
        )

        continuity_fallback = self._detail_list_with_fallback(
            data.get("continuity_must_keep"),
            self._build_detail_continuity_fallback(beat, request),
            min_items=2,
        )
        scene_outline = self._detail_list_with_fallback(
            data.get("scene_outline"),
            [
                f"开场承接：{opening_anchor}",
                f"主推进：围绕“{beat.goal}”展开，并把核心阻碍写实。",
                f"转折爆发：{beat.turning_point}",
                f"结尾落钩：{beat.cliffhanger}",
            ],
            min_items=4,
        )
        scene_outline = self._normalize_scene_outline(scene_outline, opening_anchor)
        state_targets = self._detail_list_with_fallback(
            data.get("state_targets"),
            [
                f"本章结尾必须明确：{beat.summary}",
                f"章末悬念要落到：{beat.cliffhanger}",
            ],
            min_items=2,
        )
        ending_hook_execution = str(data.get("ending_hook_execution", "")).strip() or (
            f"结尾必须把悬念落到“{beat.cliffhanger}”，并让下一章能直接承接。"
        )
        return {
            **beat.to_dict(),
            "chapter_number": int(data.get("chapter_number", beat.chapter_number) or beat.chapter_number),
            "title": str(data.get("title", "")).strip() or beat.title,
            "opening_anchor": opening_anchor,
            "continuity_must_keep": continuity_fallback,
            "scene_outline": scene_outline,
            "state_targets": state_targets,
            "ending_hook_execution": ending_hook_execution,
        }

    @classmethod
    def _style_polish_score(cls, text: str) -> int:
        score = sum(text.count(marker) for marker in cls.STYLE_POLISH_MARKERS)
        score += sum(text.count(marker) for marker in cls.STRONG_STYLE_POLISH_MARKERS)
        score += sum(
            max(0, text.count(marker) - 1) for marker in cls.REPETITIVE_STYLE_POLISH_MARKERS
        )
        return score

    @classmethod
    def _needs_style_polish(cls, *parts: str) -> bool:
        text = "\n".join(part.strip() for part in parts if part and part.strip())
        if not text:
            return False

        score = cls._style_polish_score(text)
        strong_hits = sum(text.count(marker) for marker in cls.STRONG_STYLE_POLISH_MARKERS)
        if score >= 6 or strong_hits >= 2:
            return True

        dialogue_ratio = text.count("“") + text.count('"')
        if len(text) < 200:
            return score >= 3 or (strong_hits >= 1 and score >= 2)

        if score >= 3:
            return True

        if strong_hits >= 1 and score >= 2:
            return True

        if score >= 2 and dialogue_ratio < 4:
            return True

        return False

    def _polish_chapter_if_needed(
        self,
        request: NovelRequest,
        outline: Outline,
        beat: ChapterBeat,
        chapter: ChapterDraft,
    ) -> ChapterDraft:
        if not self._needs_style_polish(
            chapter.recap,
            chapter.body_markdown,
            chapter.ending_hook,
        ):
            return chapter

        try:
            payload = self.client.generate_json(
                model=self.model,
                instructions=STYLE_POLISH_SYSTEM,
                prompt=build_style_polish_prompt(request, outline, beat, chapter),
                schema_name=f"chapter_{beat.chapter_number}_style_polish",
                schema=CHAPTER_SCHEMA,
                max_output_tokens=18000,
            )
        except Exception:
            return chapter

        polished = ChapterDraft.from_dict(self._sanitize_chapter_payload(payload, beat))
        original_length = len(chapter.body_markdown.strip())
        minimum_length = max(80, original_length // 2)
        if len(polished.body_markdown.strip()) < minimum_length:
            return chapter

        return polished

    def _ensure_story_state(self, request: NovelRequest, outline: Outline) -> None:
        normalized = normalize_story_state(self._story_state)
        if normalized.get("title") == outline.title and normalized.get("genre") == request.genre:
            self._story_state = normalized
            return
        self._story_state = build_initial_story_state(request, outline)

    def _extract_story_state_update(
        self,
        request: NovelRequest,
        outline: Outline,
        beat: ChapterBeat,
        chapter: ChapterDraft,
    ) -> Dict[str, object]:
        try:
            payload = self.client.generate_json(
                model=self.model,
                instructions=STATE_EXTRACT_SYSTEM,
                prompt=build_state_extraction_prompt(
                    request,
                    outline,
                    beat,
                    chapter,
                    self._story_state,
                ),
                schema_name=f"chapter_{beat.chapter_number}_story_state",
                schema=STATE_SCHEMA,
                max_output_tokens=8000,
            )
        except Exception:
            return empty_story_state_update(beat.chapter_number)
        return self._sanitize_story_state_payload(payload, beat.chapter_number)

    def _repair_state_conflicts_if_needed(
        self,
        request: NovelRequest,
        outline: Outline,
        beat: ChapterBeat,
        previous_chapters: List[ChapterDraft],
        chapter: ChapterDraft,
    ) -> ChapterDraft:
        previous_state = normalize_story_state(self._story_state)
        update = self._extract_story_state_update(request, outline, beat, chapter)
        conflicts = detect_story_state_conflicts(previous_state, update)
        accepted_chapter = chapter
        accepted_update = update

        if conflicts:
            conflict_lines = format_story_state_conflicts(conflicts)
            repaired = self._attempt_state_repair(
                request=request,
                outline=outline,
                beat=beat,
                previous_chapters=previous_chapters,
                chapter=chapter,
                conflict_lines=conflict_lines,
            )
            if repaired is not None:
                repaired_update = self._extract_story_state_update(request, outline, beat, repaired)
                repaired_conflicts = detect_story_state_conflicts(previous_state, repaired_update)
                if len(repaired_conflicts) <= len(conflicts):
                    accepted_chapter = repaired
                    accepted_update = repaired_update

        self._story_state = merge_story_state(previous_state, accepted_update)
        return accepted_chapter

    def _attempt_state_repair(
        self,
        *,
        request: NovelRequest,
        outline: Outline,
        beat: ChapterBeat,
        previous_chapters: List[ChapterDraft],
        chapter: ChapterDraft,
        conflict_lines: List[str],
    ) -> ChapterDraft | None:
        del previous_chapters  # Included for future expansions if we want tighter repair context.
        try:
            payload = self.client.generate_json(
                model=self.model,
                instructions=STATE_REPAIR_SYSTEM,
                prompt=build_state_repair_prompt(
                    request,
                    outline,
                    beat,
                    chapter,
                    self._story_state,
                    conflict_lines,
                ),
                schema_name=f"chapter_{beat.chapter_number}_state_repair",
                schema=CHAPTER_SCHEMA,
                max_output_tokens=18000,
            )
        except Exception:
            return None

        repaired = ChapterDraft.from_dict(self._sanitize_chapter_payload(payload, beat))
        if len(repaired.body_markdown.strip()) < max(120, len(chapter.body_markdown.strip()) // 2):
            return None
        return repaired

    @staticmethod
    def _sanitize_story_state_payload(payload: Dict[str, object], chapter_number: int) -> Dict[str, object]:
        data = dict(payload)

        def sanitize_item(raw: object) -> Dict[str, object]:
            item = raw if isinstance(raw, dict) else {}
            quantity_value = item.get("quantity_value", -1)
            try:
                numeric_value = int(quantity_value)
            except (TypeError, ValueError):
                numeric_value = -1
            action = str(item.get("action", "unknown")).strip() or "unknown"
            if action not in {"gain", "loss", "consume", "set", "unchanged", "unknown"}:
                action = "unknown"
            return {
                "owner": str(item.get("owner", "")).strip(),
                "item_name": str(item.get("item_name", "")).strip(),
                "quantity_text": str(item.get("quantity_text", "")).strip(),
                "quantity_value": numeric_value,
                "action": action,
                "note": str(item.get("note", "")).strip(),
            }

        def sanitize_relation(raw: object) -> Dict[str, str]:
            item = raw if isinstance(raw, dict) else {}
            change = str(item.get("change", "unknown")).strip() or "unknown"
            if change not in {"closer", "worse", "allied", "hostile", "unchanged", "unknown"}:
                change = "unknown"
            return {
                "target": str(item.get("target", "")).strip(),
                "status": str(item.get("status", "")).strip(),
                "change": change,
                "note": str(item.get("note", "")).strip(),
            }

        character_updates = []
        for raw_character in list(data.get("character_updates") or []):
            item = raw_character if isinstance(raw_character, dict) else {}
            character_updates.append(
                {
                    "name": str(item.get("name", "")).strip(),
                    "cultivation_level": str(item.get("cultivation_level", "")).strip(),
                    "cultivation_change": str(item.get("cultivation_change", "")).strip(),
                    "status": [str(value).strip() for value in list(item.get("status") or []) if str(value).strip()],
                    "location": str(item.get("location", "")).strip(),
                    "relationship_updates": [
                        relation
                        for relation in [sanitize_relation(value) for value in list(item.get("relationship_updates") or [])]
                        if relation["target"]
                    ],
                    "inventory_updates": [
                        inventory
                        for inventory in [sanitize_item(value) for value in list(item.get("inventory_updates") or [])]
                        if inventory["item_name"]
                    ],
                    "notes": [str(value).strip() for value in list(item.get("notes") or []) if str(value).strip()],
                }
            )

        shared_item_updates = [
            inventory
            for inventory in [sanitize_item(value) for value in list(data.get("shared_item_updates") or [])]
            if inventory["item_name"]
        ]

        return {
            "chapter_number": int(data.get("chapter_number", chapter_number) or chapter_number),
            "character_updates": character_updates,
            "shared_item_updates": shared_item_updates,
            "new_facts": [str(value).strip() for value in list(data.get("new_facts") or []) if str(value).strip()],
            "resolved_threads": [str(value).strip() for value in list(data.get("resolved_threads") or []) if str(value).strip()],
            "open_threads": [str(value).strip() for value in list(data.get("open_threads") or []) if str(value).strip()],
        }

    @classmethod
    def _detail_list_with_fallback(
        cls,
        value: object,
        fallback_items: List[str],
        min_items: int,
    ) -> List[str]:
        items = cls._string_list(value)
        for fallback in fallback_items:
            cleaned = str(fallback).strip()
            if cleaned and cleaned not in items:
                items.append(cleaned)
            if len(items) >= min_items:
                break
        return items

    def _build_detail_continuity_fallback(
        self,
        beat: ChapterBeat,
        request: NovelRequest,
    ) -> List[str]:
        fallback = [
            f"本章目标不能偏离：{beat.goal}",
            f"本章核心冲突必须兑现：{beat.conflict}",
        ]
        normalized_state = normalize_story_state(self._story_state)
        if normalized_state.get("last_chapter", 0):
            fallback.append(
                f"必须承接已确认的上文状态，当前已写到第 {normalized_state.get('last_chapter', 0)} 章。"
            )
        if request.core_hook:
            fallback.append(f"核心爆点不能丢：{request.core_hook}")
        return fallback

    @staticmethod
    def _normalize_scene_outline(items: List[str], opening_anchor: str) -> List[str]:
        seen: set[str] = set()
        normalized_anchor = opening_anchor.strip()
        normalized_items: List[str] = []
        anchor_included = False

        for raw_item in items:
            item = str(raw_item).strip()
            if not item:
                continue
            comparable = item.removeprefix("开场承接：").strip()
            key = comparable or item
            if key in seen:
                continue
            if normalized_anchor and comparable == normalized_anchor:
                if anchor_included:
                    continue
                anchor_included = True
            seen.add(key)
            normalized_items.append(item)

        return normalized_items


class DryRunStoryGenerator:
    """Offline fallback used for tests and local smoke checks."""

    def __init__(self) -> None:
        self._story_state: Dict[str, object] = {}

    def generate_outline(self, request: NovelRequest) -> Outline:
        chapter_outline = []
        for index in range(1, request.chapter_count + 1):
            chapter_outline.append(
                ChapterBeat(
                    chapter_number=index,
                    title=f"第{index}章：危险升级",
                    goal=f"让主角在第 {index} 章推进主线目标",
                    conflict=f"第 {index} 章出现新的阻碍和代价",
                    turning_point=f"第 {index} 章结尾发现更大的真相碎片",
                    cliffhanger=f"第 {index} 章最后留下必须追更的问题",
                    summary=f"主角在第 {index} 章迈出关键一步，但代价也随之扩大。",
                )
            )

        outline = Outline(
            title="《爆款叙事接管现实》",
            one_liner="一名普通人发现现实会被爆款小说逻辑篡改，只能反向利用叙事规则自救。",
            selling_points=[
                "现实与虚构互相污染的高概念设定",
                "每章末尾都保留连续追更钩子",
                "主角每次获利都要支付现实代价",
            ],
            world_bible=[
                request.setting or "现实都市中出现叙事污染现象",
                "剧情越像爆款模板，现实被改写的强度越高",
                "关键选择会让人物命运沿着既定套路滑行",
            ],
            style_rules=[
                request.writing_style,
                "用事件和对话推动信息，不堆设定",
                "每章至少出现一次新的风险升级",
            ],
            main_characters=[
                CharacterProfile(
                    name="林夏",
                    role="主角",
                    goal="查清现实为什么会被改写",
                    flaw="过度自控，习惯独自扛事",
                    secret="她小时候经历过一次被抹除的现实",
                    arc="从被动自保转向主动制定规则",
                ),
                CharacterProfile(
                    name="顾沉",
                    role="危险盟友",
                    goal="利用叙事污染重写自己的人生",
                    flaw="道德边界模糊",
                    secret="他比主角更早接触到污染源",
                    arc="从利用主角到真正承担代价",
                ),
            ],
            chapter_outline=chapter_outline,
        )
        self._story_state = {}
        return outline

    def generate_chapter_detail(
        self,
        request: NovelRequest,
        outline: Outline,
        beat: ChapterBeat,
        previous_chapters: List[ChapterDraft],
    ) -> ChapterBeat:
        del outline
        previous_hook = previous_chapters[-1].ending_hook if previous_chapters else beat.summary
        detailed = beat.to_dict()
        detailed.update(
            {
                "opening_anchor": f"开场先接住上一段悬念：{previous_hook}",
                "continuity_must_keep": [
                    f"主线目标始终围绕：{beat.goal}",
                    f"本章冲突必须落地：{beat.conflict}",
                    f"章末继续推向：{beat.cliffhanger}",
                ],
                "scene_outline": [
                    f"开场承接上一章：{previous_hook}",
                    f"主角尝试推进目标：{beat.goal}",
                    f"阻碍具体爆发：{beat.conflict}",
                    f"局势反转：{beat.turning_point}",
                    f"结尾留钩：{beat.cliffhanger}",
                ],
                "state_targets": [
                    f"本章结束时要确认：{beat.summary}",
                    f"下章起点要能直接承接：{beat.cliffhanger}",
                ],
                "ending_hook_execution": f"结尾用一个具体动作或新信息把悬念落到：{beat.cliffhanger}",
            }
        )
        return ChapterBeat.from_dict(detailed)

    def generate_chapter(
        self,
        request: NovelRequest,
        outline: Outline,
        beat: ChapterBeat,
        previous_chapters: List[ChapterDraft],
    ) -> ChapterDraft:
        if not self._story_state:
            self._story_state = build_initial_story_state(request, outline)
        previous_text = "，".join(chapter.title for chapter in previous_chapters[-2:]) or "故事刚刚开始"
        scene_lines = beat.scene_outline or [
            f"她试图完成的目标是：{beat.goal}。",
            f"真正挡在她面前的，是：{beat.conflict}。",
            f"当她终于靠近真相时，新的转折砸了下来：{beat.turning_point}。",
        ]
        body = (
            f"林夏原以为今天只是普通的一天，可在这一章里，她很快意识到事情已经失控。\n\n"
            f"{beat.opening_anchor or f'前面发生过的关键节点包括：{previous_text}。'}\n\n"
            + "\n\n".join(scene_lines)
            + "\n\n"
            + f"她看着手机屏幕上突然多出来的一行字，知道自己已经没有退路。"
        )
        chapter = ChapterDraft(
            chapter_number=beat.chapter_number,
            title=beat.title,
            recap=beat.summary,
            body_markdown=body,
            ending_hook=beat.cliffhanger,
        )
        self._story_state = merge_story_state(
            self._story_state,
            {
                "chapter_number": beat.chapter_number,
                "character_updates": [
                    {
                        "name": "林夏",
                        "cultivation_level": "",
                        "cultivation_change": "",
                        "status": ["仍在承压推进主线"],
                        "location": "",
                        "relationship_updates": [],
                        "inventory_updates": [],
                        "notes": [beat.turning_point],
                    }
                ],
                "shared_item_updates": [],
                "new_facts": [beat.turning_point],
                "resolved_threads": [],
                "open_threads": [beat.cliffhanger],
            },
        )
        return chapter

    def export_story_state(self) -> Dict[str, object]:
        return copy.deepcopy(normalize_story_state(self._story_state))

    def load_story_state(self, story_state: Dict[str, object]) -> None:
        self._story_state = normalize_story_state(story_state)

    def rebuild_story_state(
        self,
        request: NovelRequest,
        outline: Outline,
        chapters: List[ChapterDraft],
    ) -> Dict[str, object]:
        self._story_state = build_initial_story_state(request, outline)
        beat_lookup = {beat.chapter_number: beat for beat in outline.chapter_outline}
        for chapter in chapters:
            beat = beat_lookup.get(chapter.chapter_number)
            if beat is None:
                continue
            self._story_state = merge_story_state(
                self._story_state,
                {
                    "chapter_number": chapter.chapter_number,
                    "character_updates": [
                        {
                            "name": "林夏",
                            "cultivation_level": "",
                            "cultivation_change": "",
                            "status": [chapter.recap],
                            "location": "",
                            "relationship_updates": [],
                            "inventory_updates": [],
                            "notes": [beat.turning_point],
                        }
                    ],
                    "shared_item_updates": [],
                    "new_facts": [beat.turning_point],
                    "resolved_threads": [],
                    "open_threads": [chapter.ending_hook or beat.cliffhanger],
                },
            )
        return self.export_story_state()
