from __future__ import annotations

import copy
import json
import math
import sqlite3
from pathlib import Path
from typing import Any, Dict, List

from autonovel.continuity import (
    ContinuityReport,
    build_review_checkpoints,
    render_continuity_report,
    review_story_continuity,
)
from autonovel.models import ChapterBeat, ChapterDraft, NovelRequest, Outline
from autonovel.utils import chapter_heading, ensure_dir, write_json, write_text


GENRE_ALIASES: Dict[str, str] = {
    "都市悬疑": "mystery",
    "规则怪谈": "rules-mystery",
    "惊悚悬疑": "rules-mystery",
    "现代言情": "romance",
    "古言权谋": "history-intrigue",
    "玄幻升级": "xianxia",
    "修仙玄幻": "xianxia",
    "科幻末世": "apocalypse",
    "无限流": "infinite",
    "职场商战": "business",
    "都市爽文": "shuangwen",
}


GENRE_KEYWORD_ALIASES: List[tuple[str, str]] = [
    ("规则怪谈", "rules-mystery"),
    ("怪谈", "rules-mystery"),
    ("悬疑", "mystery"),
    ("言情", "romance"),
    ("权谋", "history-intrigue"),
    ("古言", "history-intrigue"),
    ("修仙", "xianxia"),
    ("玄幻", "xianxia"),
    ("末世", "apocalypse"),
    ("科幻", "apocalypse"),
    ("无限", "infinite"),
    ("副本", "infinite"),
    ("商战", "business"),
    ("职场", "business"),
    ("爽文", "shuangwen"),
    ("系统", "shuangwen"),
]


GENRE_PROFILES: Dict[str, Dict[str, Any]] = {
    "general": {
        "id": "general",
        "name": "通用连载",
        "description": "强调持续冲突、清晰钩子和稳定更新体验。",
        "hook_config": {
            "preferred_types": ["危机钩", "悬念钩", "渴望钩"],
            "strength_baseline": "medium",
            "chapter_end_required": True,
            "transition_allowance": 2,
        },
        "coolpoint_config": {
            "preferred_patterns": ["反派翻车", "身份掉马"],
            "density_per_chapter": "medium",
            "combo_interval": 6,
            "milestone_interval": 12,
        },
        "micropayoff_config": {
            "preferred_types": ["信息兑现", "情绪兑现"],
            "min_per_chapter": 1,
            "transition_min": 1,
        },
        "pacing_config": {
            "stagnation_threshold": 4,
            "strand_quest_max": 5,
            "strand_fire_gap_max": 8,
            "transition_max_consecutive": 2,
        },
        "strand_ratio": {"quest": 0.6, "fire": 0.2, "constellation": 0.2},
        "creative_constraints": [
            "每章必须有清晰目标、阻力和代价。",
            "章末保留一个可复述的追更动机句。",
            "新信息必须转化为下一步行动压力，而不是只做背景说明。",
        ],
        "world_rules": [
            "世界规则必须能解释主角为什么现在不能轻松解决问题。",
            "每次推进都要带来实际后果或新的债。",
        ],
        "golden_finger_mode": "auto",
    },
    "shuangwen": {
        "id": "shuangwen",
        "name": "爽文/系统流",
        "description": "高密度爽点、清晰反馈、连续追更驱动。",
        "hook_config": {
            "preferred_types": ["渴望钩", "危机钩", "情绪钩"],
            "strength_baseline": "medium",
            "chapter_end_required": True,
            "transition_allowance": 2,
        },
        "coolpoint_config": {
            "preferred_patterns": ["装逼打脸", "扮猪吃虎", "越级反杀", "迪化误解"],
            "density_per_chapter": "high",
            "combo_interval": 5,
            "milestone_interval": 10,
        },
        "micropayoff_config": {
            "preferred_types": ["能力兑现", "资源兑现", "认可兑现"],
            "min_per_chapter": 2,
            "transition_min": 1,
        },
        "pacing_config": {
            "stagnation_threshold": 3,
            "strand_quest_max": 5,
            "strand_fire_gap_max": 15,
            "transition_max_consecutive": 2,
        },
        "strand_ratio": {"quest": 0.65, "fire": 0.15, "constellation": 0.2},
        "creative_constraints": [
            "主角获利必须可见化，最好带数值、地位或资源反馈。",
            "过渡章不能连续拖沓超过 2 章。",
            "主角每次占优都要换来更大的敌意或更高门槛。",
        ],
        "world_rules": [
            "强者规则明确，越级胜利必须有代价或机制解释。",
            "金手指必须有冷却、消耗或反制点。",
        ],
        "golden_finger_mode": "recommended",
    },
    "xianxia": {
        "id": "xianxia",
        "name": "修仙/玄幻",
        "description": "升级跃迁、资源争夺、势力碰撞。",
        "hook_config": {
            "preferred_types": ["危机钩", "渴望钩", "选择钩"],
            "strength_baseline": "medium",
            "chapter_end_required": True,
            "transition_allowance": 3,
        },
        "coolpoint_config": {
            "preferred_patterns": ["越级反杀", "扮猪吃虎", "身份掉马", "反派翻车"],
            "density_per_chapter": "high",
            "combo_interval": 5,
            "milestone_interval": 15,
        },
        "micropayoff_config": {
            "preferred_types": ["能力兑现", "资源兑现", "信息兑现"],
            "min_per_chapter": 1,
            "transition_min": 1,
        },
        "pacing_config": {
            "stagnation_threshold": 4,
            "strand_quest_max": 6,
            "strand_fire_gap_max": 12,
            "transition_max_consecutive": 3,
        },
        "strand_ratio": {"quest": 0.65, "fire": 0.1, "constellation": 0.25},
        "creative_constraints": [
            "境界突破必须带来肉眼可见的新能力或新资源。",
            "世界观扩展不能只是名词堆砌，要能压到主角选择上。",
            "同级碾压和越级反杀都要讲清原因。",
        ],
        "world_rules": [
            "资源、功法、宗门秩序要形成闭环。",
            "每次大机缘都要付出风险、仇恨或代价。",
        ],
        "golden_finger_mode": "recommended",
    },
    "romance": {
        "id": "romance",
        "name": "现代言情",
        "description": "关系位移、现实代价、强情绪拉扯。",
        "hook_config": {
            "preferred_types": ["情绪钩", "渴望钩", "选择钩"],
            "strength_baseline": "medium",
            "chapter_end_required": True,
            "transition_allowance": 2,
        },
        "coolpoint_config": {
            "preferred_patterns": ["甜蜜超预期", "身份掉马", "迪化误解"],
            "density_per_chapter": "medium",
            "combo_interval": 6,
            "milestone_interval": 12,
        },
        "micropayoff_config": {
            "preferred_types": ["关系兑现", "情绪兑现", "认可兑现"],
            "min_per_chapter": 1,
            "transition_min": 1,
        },
        "pacing_config": {
            "stagnation_threshold": 4,
            "strand_quest_max": 4,
            "strand_fire_gap_max": 5,
            "transition_max_consecutive": 2,
        },
        "strand_ratio": {"quest": 0.45, "fire": 0.4, "constellation": 0.15},
        "creative_constraints": [
            "关系推进必须带出现实代价，不做无效误会拖戏。",
            "每章至少让双方关系发生一点点位置变化。",
            "人物选择要同时成立于情感和现实层面。",
        ],
        "world_rules": [
            "事业、家庭和舆论必须真实影响关系决策。",
            "甜与虐都不能脱离人物过往和现实压力。",
        ],
        "golden_finger_mode": "disabled",
    },
    "mystery": {
        "id": "mystery",
        "name": "都市悬疑",
        "description": "线索驱动、真相递进、持续时间压力。",
        "hook_config": {
            "preferred_types": ["悬念钩", "危机钩", "选择钩"],
            "strength_baseline": "medium",
            "chapter_end_required": True,
            "transition_allowance": 2,
        },
        "coolpoint_config": {
            "preferred_patterns": ["真相揭示", "反派翻车", "身份掉马"],
            "density_per_chapter": "medium",
            "combo_interval": 8,
            "milestone_interval": 16,
        },
        "micropayoff_config": {
            "preferred_types": ["信息兑现", "线索兑现"],
            "min_per_chapter": 1,
            "transition_min": 1,
        },
        "pacing_config": {
            "stagnation_threshold": 3,
            "strand_quest_max": 7,
            "strand_fire_gap_max": 20,
            "transition_max_consecutive": 2,
        },
        "strand_ratio": {"quest": 0.6, "fire": 0.1, "constellation": 0.3},
        "creative_constraints": [
            "每章至少推进一个线索状态：发现、证伪、转义或升级。",
            "真相必须可回看，不能靠突兀新设定解决问题。",
            "章末悬念最好带时间压力或风险转移。",
        ],
        "world_rules": [
            "异常规则或社会关系必须能解释案件结构。",
            "调查收益要伴随暴露风险。",
        ],
        "golden_finger_mode": "optional",
    },
    "rules-mystery": {
        "id": "rules-mystery",
        "name": "规则怪谈",
        "description": "规则先于解释，代价先于胜利。",
        "hook_config": {
            "preferred_types": ["危机钩", "悬念钩", "选择钩"],
            "strength_baseline": "strong",
            "chapter_end_required": True,
            "transition_allowance": 1,
        },
        "coolpoint_config": {
            "preferred_patterns": ["规则破解", "反杀怪谈", "真相揭示"],
            "density_per_chapter": "medium",
            "combo_interval": 6,
            "milestone_interval": 12,
        },
        "micropayoff_config": {
            "preferred_types": ["线索兑现", "信息兑现"],
            "min_per_chapter": 1,
            "transition_min": 1,
        },
        "pacing_config": {
            "stagnation_threshold": 3,
            "strand_quest_max": 6,
            "strand_fire_gap_max": 20,
            "transition_max_consecutive": 1,
        },
        "strand_ratio": {"quest": 0.55, "fire": 0.05, "constellation": 0.4},
        "creative_constraints": [
            "规则必须自洽、可验证、可利用。",
            "任何逃生都必须付代价，不允许纯光环解题。",
            "每章至少确认一条规则边界或新漏洞。",
        ],
        "world_rules": [
            "超自然只能用于制造限制，不能偷渡最终答案。",
            "角色违反规则必须产生明确后果。",
        ],
        "golden_finger_mode": "optional",
    },
    "history-intrigue": {
        "id": "history-intrigue",
        "name": "古言权谋",
        "description": "家族、朝局、身份和情感相互牵制。",
        "hook_config": {
            "preferred_types": ["选择钩", "情绪钩", "悬念钩"],
            "strength_baseline": "medium",
            "chapter_end_required": True,
            "transition_allowance": 2,
        },
        "coolpoint_config": {
            "preferred_patterns": ["打脸权威", "身份掉马", "反派翻车"],
            "density_per_chapter": "medium",
            "combo_interval": 6,
            "milestone_interval": 14,
        },
        "micropayoff_config": {
            "preferred_types": ["认可兑现", "信息兑现", "关系兑现"],
            "min_per_chapter": 1,
            "transition_min": 1,
        },
        "pacing_config": {
            "stagnation_threshold": 4,
            "strand_quest_max": 5,
            "strand_fire_gap_max": 7,
            "transition_max_consecutive": 2,
        },
        "strand_ratio": {"quest": 0.5, "fire": 0.2, "constellation": 0.3},
        "creative_constraints": [
            "每次博弈必须落到具体筹码：身份、资源、名声或婚约。",
            "反派要和主角形成镜像欲望，不做纯功能工具人。",
            "家族与朝局规则要持续施压，不要只当背景板。",
        ],
        "world_rules": [
            "礼法和权力结构要影响每次选择。",
            "秘密曝光必须改变人物关系链。",
        ],
        "golden_finger_mode": "disabled",
    },
    "apocalypse": {
        "id": "apocalypse",
        "name": "科幻末世",
        "description": "资源紧缺、秩序崩解、规则重建。",
        "hook_config": {
            "preferred_types": ["危机钩", "渴望钩", "选择钩"],
            "strength_baseline": "strong",
            "chapter_end_required": True,
            "transition_allowance": 1,
        },
        "coolpoint_config": {
            "preferred_patterns": ["资源反杀", "团队破局", "规则重建"],
            "density_per_chapter": "high",
            "combo_interval": 5,
            "milestone_interval": 10,
        },
        "micropayoff_config": {
            "preferred_types": ["资源兑现", "能力兑现", "线索兑现"],
            "min_per_chapter": 1,
            "transition_min": 1,
        },
        "pacing_config": {
            "stagnation_threshold": 3,
            "strand_quest_max": 6,
            "strand_fire_gap_max": 12,
            "transition_max_consecutive": 1,
        },
        "strand_ratio": {"quest": 0.7, "fire": 0.1, "constellation": 0.2},
        "creative_constraints": [
            "每次活下来都必须付出资源或关系成本。",
            "秩序重建要靠具体规则，不要只靠口号。",
            "危机必须持续升级，不能轻松清空。",
        ],
        "world_rules": [
            "物资、区域、阵营三者要形成博弈闭环。",
            "能力升级不能脱离末世规则和代价。",
        ],
        "golden_finger_mode": "optional",
    },
    "infinite": {
        "id": "infinite",
        "name": "无限流",
        "description": "副本推进、规则博弈、团队试错。",
        "hook_config": {
            "preferred_types": ["危机钩", "选择钩", "悬念钩"],
            "strength_baseline": "strong",
            "chapter_end_required": True,
            "transition_allowance": 1,
        },
        "coolpoint_config": {
            "preferred_patterns": ["规则破解", "团队破局", "反杀副本"],
            "density_per_chapter": "high",
            "combo_interval": 4,
            "milestone_interval": 8,
        },
        "micropayoff_config": {
            "preferred_types": ["线索兑现", "能力兑现", "资源兑现"],
            "min_per_chapter": 1,
            "transition_min": 1,
        },
        "pacing_config": {
            "stagnation_threshold": 3,
            "strand_quest_max": 5,
            "strand_fire_gap_max": 14,
            "transition_max_consecutive": 1,
        },
        "strand_ratio": {"quest": 0.65, "fire": 0.1, "constellation": 0.25},
        "creative_constraints": [
            "副本规则必须尽早清晰亮相，后续靠利用与反转推进。",
            "团队分工必须真实影响过关路径。",
            "每轮胜利都要暴露更高层系统压力。",
        ],
        "world_rules": [
            "规则漏洞要有代价和风险。",
            "人物成长要和副本机制绑定。",
        ],
        "golden_finger_mode": "optional",
    },
    "business": {
        "id": "business",
        "name": "职场商战",
        "description": "组织博弈、资源卡位、利益反杀。",
        "hook_config": {
            "preferred_types": ["渴望钩", "选择钩", "危机钩"],
            "strength_baseline": "medium",
            "chapter_end_required": True,
            "transition_allowance": 2,
        },
        "coolpoint_config": {
            "preferred_patterns": ["打脸权威", "反派翻车", "资源反杀"],
            "density_per_chapter": "medium",
            "combo_interval": 6,
            "milestone_interval": 12,
        },
        "micropayoff_config": {
            "preferred_types": ["认可兑现", "资源兑现", "信息兑现"],
            "min_per_chapter": 1,
            "transition_min": 1,
        },
        "pacing_config": {
            "stagnation_threshold": 4,
            "strand_quest_max": 5,
            "strand_fire_gap_max": 10,
            "transition_max_consecutive": 2,
        },
        "strand_ratio": {"quest": 0.55, "fire": 0.15, "constellation": 0.3},
        "creative_constraints": [
            "每次推进都要落实到职位、项目、资金或名声。",
            "对手必须有真实组织资源，而不是只会放狠话。",
            "商业胜利要伴随新风险和更大博弈盘面。",
        ],
        "world_rules": [
            "组织层级和利益链必须说得清楚。",
            "所有反转都要能追溯到已出现的资源与信息差。",
        ],
        "golden_finger_mode": "disabled",
    },
}


HOOK_KEYWORDS = {
    "危机钩": ["危险", "追杀", "爆炸", "失控", "倒计时", "马上", "杀", "围堵", "暴露"],
    "悬念钩": ["真相", "是谁", "为什么", "秘密", "谜", "线索", "档案", "身份", "原来"],
    "选择钩": ["要不要", "是否", "选择", "二选一", "站队", "留下", "离开"],
    "情绪钩": ["心动", "背叛", "眼泪", "崩溃", "愤怒", "疼", "误会", "告白"],
    "渴望钩": ["突破", "机会", "奖励", "得到", "即将", "终于", "明天", "承诺"],
}


def resolve_genre_profile(genre: str) -> Dict[str, Any]:
    raw = (genre or "").strip()
    profile_key = _match_genre_profile_key(raw)
    profile = copy.deepcopy(GENRE_PROFILES[profile_key])
    profile["matched_genre"] = raw or profile["name"]
    return profile


def _match_genre_profile_key(raw: str) -> str:
    if not raw:
        return "general"

    normalized = raw.lower()
    if raw in GENRE_ALIASES:
        return GENRE_ALIASES[raw]
    if raw in GENRE_PROFILES:
        return raw
    if normalized in GENRE_PROFILES:
        return normalized
    for keyword, profile_key in GENRE_KEYWORD_ALIASES:
        if keyword in raw:
            return profile_key
    return "general"


def build_outline_prompt_packet(request: NovelRequest) -> Dict[str, Any]:
    profile = resolve_genre_profile(request.genre)
    return {
        "genre_profile": {
            "id": profile["id"],
            "name": profile["name"],
            "description": profile["description"],
            "preferred_hook_types": profile["hook_config"]["preferred_types"],
            "preferred_coolpoint_patterns": profile["coolpoint_config"]["preferred_patterns"],
            "preferred_micropayoffs": profile["micropayoff_config"]["preferred_types"],
            "pacing_redlines": profile["pacing_config"],
            "strand_ratio": profile["strand_ratio"],
        },
        "creative_constraints": profile["creative_constraints"],
        "world_rules": profile["world_rules"],
        "request_constraints": {
            "must_include": list(request.must_include),
            "avoid": list(request.avoid),
            "target_reader": request.target_reader,
            "tone": request.tone,
        },
    }


def build_chapter_prompt_packet(
    request: NovelRequest,
    outline: Outline,
    beat: ChapterBeat,
    previous_chapters: List[ChapterDraft],
) -> Dict[str, Any]:
    profile = resolve_genre_profile(request.genre)
    protagonist = outline.main_characters[0] if outline.main_characters else None
    recent_hooks = [chapter.ending_hook for chapter in previous_chapters[-2:] if chapter.ending_hook.strip()]
    return {
        "genre_profile": {
            "id": profile["id"],
            "preferred_hook_types": profile["hook_config"]["preferred_types"],
            "preferred_coolpoint_patterns": profile["coolpoint_config"]["preferred_patterns"],
            "preferred_micropayoffs": profile["micropayoff_config"]["preferred_types"],
            "transition_allowance": profile["hook_config"]["transition_allowance"],
            "strand_ratio": profile["strand_ratio"],
        },
        "creative_constraints": profile["creative_constraints"],
        "world_rules": profile["world_rules"],
        "protagonist_anchor": (
            {
                "name": protagonist.name,
                "goal": protagonist.goal,
                "flaw": protagonist.flaw,
                "secret": protagonist.secret,
                "arc": protagonist.arc,
            }
            if protagonist
            else {}
        ),
        "continuity_focus": {
            "recent_hooks": recent_hooks,
            "must_include": list(request.must_include),
            "avoid": list(request.avoid),
        },
        "chapter_execution": {
            "goal": beat.goal,
            "conflict": beat.conflict,
            "turning_point": beat.turning_point,
            "cliffhanger": beat.cliffhanger,
        },
    }


def export_webnovel_assets(
    run_dir: Path,
    request: NovelRequest,
    outline: Outline,
    chapters: List[ChapterDraft],
) -> Dict[str, str]:
    profile = resolve_genre_profile(request.genre)
    settings_dir = ensure_dir(run_dir / "设定集")
    outline_dir = ensure_dir(run_dir / "大纲")
    webnovel_dir = ensure_dir(run_dir / ".webnovel")
    continuity_report = review_story_continuity(request, outline, chapters)

    protagonist = outline.main_characters[0] if outline.main_characters else None
    secondary = outline.main_characters[1] if len(outline.main_characters) > 1 else None
    volume_plan = _build_volume_plan(request, outline)
    chapter_meta, strand_tracker, chapter_rows, reading_rows = _build_runtime_metadata(
        outline,
        chapters,
        profile,
        continuity_report,
    )

    write_text(settings_dir / "创意约束.md", _render_creative_constraints(request, profile))
    write_text(settings_dir / "世界观.md", _render_world_setting(request, outline, profile))
    write_text(settings_dir / "主角卡.md", _render_protagonist_card(protagonist, request, profile))
    write_text(settings_dir / "反派设计.md", _render_antagonist_design(request, outline, profile))
    write_text(settings_dir / "金手指设计.md", _render_golden_finger_design(request, outline, profile))
    write_text(settings_dir / "复合题材-融合逻辑.md", _render_genre_fusion(request, profile))

    write_text(outline_dir / "总纲.md", _render_master_outline(request, outline, volume_plan))
    write_text(outline_dir / "卷节拍表.md", _render_volume_beat_sheet(volume_plan))
    write_text(outline_dir / "爽点规划.md", _render_coolpoint_plan(request, outline, profile))

    preferences = _build_preferences_payload(request, profile)
    project_memory = _build_project_memory_payload(profile)
    state = _build_state_payload(
        request,
        outline,
        chapters,
        protagonist,
        secondary,
        volume_plan,
        chapter_meta,
        strand_tracker,
        continuity_report,
    )
    write_json(webnovel_dir / "preferences.json", preferences)
    write_json(webnovel_dir / "project_memory.json", project_memory)
    write_json(webnovel_dir / "state.json", state)
    write_json(run_dir / "连续性审查.json", continuity_report.to_dict())
    write_text(run_dir / "连续性审查.md", render_continuity_report(continuity_report))

    db_path = webnovel_dir / "index.db"
    _write_index_db(db_path, chapter_rows, reading_rows, continuity_report)

    return {
        "webnovel_state": ".webnovel/state.json",
        "webnovel_index": ".webnovel/index.db",
        "continuity_report_json": "连续性审查.json",
        "continuity_report_markdown": "连续性审查.md",
        "creative_constraints": "设定集/创意约束.md",
        "world_setting": "设定集/世界观.md",
        "protagonist_card": "设定集/主角卡.md",
        "antagonist_design": "设定集/反派设计.md",
        "golden_finger": "设定集/金手指设计.md",
        "fusion_logic": "设定集/复合题材-融合逻辑.md",
        "master_outline": "大纲/总纲.md",
        "volume_sheet": "大纲/卷节拍表.md",
        "coolpoint_plan": "大纲/爽点规划.md",
    }


def _build_volume_plan(request: NovelRequest, outline: Outline) -> List[Dict[str, Any]]:
    beats = outline.chapter_outline
    if not beats:
        return []

    volume_size = max(4, min(30, math.ceil(len(beats) / max(1, min(4, len(beats))))))
    plan: List[Dict[str, Any]] = []
    for start_index in range(0, len(beats), volume_size):
        chunk = beats[start_index : start_index + volume_size]
        start_chapter = chunk[0].chapter_number
        end_chapter = chunk[-1].chapter_number
        promise = chunk[0].goal
        catalyst = chunk[0].conflict
        climax = chunk[-1].turning_point
        plan.append(
            {
                "volume_id": len(plan) + 1,
                "name": f"{outline.title}·第{len(plan) + 1}卷",
                "start": start_chapter,
                "end": end_chapter,
                "promise": promise,
                "catalyst": catalyst,
                "conflict": _join_unique([beat.conflict for beat in chunk[:3]]),
                "midpoint": chunk[len(chunk) // 2].turning_point,
                "all_is_lost": chunk[-1].conflict,
                "climax": climax,
                "payoff": chunk[-1].cliffhanger,
                "chapter_titles": [beat.title for beat in chunk],
            }
        )
    return plan


def _build_preferences_payload(request: NovelRequest, profile: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "tone": request.tone,
        "pacing": {
            "chapter_chars": request.target_chars_per_chapter,
            "cliffhanger": profile["hook_config"]["chapter_end_required"],
            "transition_allowance": profile["hook_config"]["transition_allowance"],
        },
        "style": {
            "writing_style": request.writing_style,
            "dialogue_ratio_hint": 0.4 if profile["id"] in {"romance", "business"} else 0.3,
            "narration_ratio_hint": 0.6 if profile["id"] in {"romance", "business"} else 0.7,
        },
        "avoid": list(request.avoid),
        "focus": list(request.must_include) or list(profile["creative_constraints"][:2]),
    }


def _build_project_memory_payload(profile: Dict[str, Any]) -> Dict[str, Any]:
    patterns = []
    for pattern in profile["coolpoint_config"]["preferred_patterns"][:3]:
        patterns.append(
            {
                "pattern_type": "coolpoint",
                "description": f"优先使用爽点模式：{pattern}",
                "source_chapter": 0,
                "learned_at": "seed",
            }
        )
    return {"patterns": patterns}


def _build_state_payload(
    request: NovelRequest,
    outline: Outline,
    chapters: List[ChapterDraft],
    protagonist: Any,
    secondary: Any,
    volume_plan: List[Dict[str, Any]],
    chapter_meta: Dict[str, Any],
    strand_tracker: Dict[str, Any],
    continuity_report: ContinuityReport,
) -> Dict[str, Any]:
    current_chapter = chapters[-1].chapter_number if chapters else 0
    total_words = sum(_estimate_word_count(chapter.body_markdown) for chapter in chapters)
    completed_volumes = [item["volume_id"] for item in volume_plan if item["end"] <= current_chapter]
    current_volume = 1
    if volume_plan:
        current_volume = next(
            (item["volume_id"] for item in volume_plan if current_chapter <= item["end"]),
            volume_plan[-1]["volume_id"],
        )
    state = {
        "project_info": {
            "title": outline.title,
            "genre": request.genre,
            "target_words": request.chapter_count * request.target_chars_per_chapter,
            "target_chapters": request.chapter_count,
        },
        "progress": {
            "current_chapter": current_chapter,
            "total_words": total_words,
            "last_updated": "generated",
            "volumes_completed": completed_volumes,
            "current_volume": current_volume,
            "volumes_planned": [
                {
                    "volume": item["volume_id"],
                    "chapters_range": f"{item['start']}-{item['end']}",
                    "planned_at": "seed",
                }
                for item in volume_plan
            ],
        },
        "protagonist_state": {
            "name": protagonist.name if protagonist else "",
            "power": {
                "realm": "待成长",
                "layer": 1,
                "bottleneck": protagonist.flaw if protagonist else "",
            },
            "location": {"current": request.setting or "待揭示", "last_chapter": 0},
            "golden_finger": _build_golden_finger_state(request),
            "attributes": {},
        },
        "relationships": (
            {secondary.name: {"default": secondary.role}} if secondary else {}
        ),
        "world_settings": {
            "power_system": _default_world_points(request.genre, "power"),
            "factions": _default_world_points(request.genre, "faction"),
            "locations": _default_world_points(request.genre, "location"),
        },
        "review_checkpoints": build_review_checkpoints(continuity_report),
        "strand_tracker": strand_tracker,
        "plot_threads": {
            "active_threads": [outline.one_liner],
            "foreshadowing": [
                {
                    "content": beat.cliffhanger,
                    "status": "未回收",
                    "source_chapter": beat.chapter_number,
                }
                for beat in outline.chapter_outline[: min(3, len(outline.chapter_outline))]
            ],
        },
        "disambiguation_warnings": [],
        "disambiguation_pending": [],
        "continuity_review": {
            "overall_score": round(continuity_report.overall_score, 1),
            "severity_counts": dict(continuity_report.severity_counts),
            "finding_count": len(continuity_report.findings),
        },
        "chapter_meta": chapter_meta,
    }
    return state


def _build_runtime_metadata(
    outline: Outline,
    chapters: List[ChapterDraft],
    profile: Dict[str, Any],
    continuity_report: ContinuityReport,
) -> tuple[Dict[str, Any], Dict[str, Any], List[Dict[str, Any]], List[Dict[str, Any]]]:
    chapter_meta: Dict[str, Any] = {}
    history: List[Dict[str, Any]] = []
    chapter_rows: List[Dict[str, Any]] = []
    reading_rows: List[Dict[str, Any]] = []
    draft_lookup = {chapter.chapter_number: chapter for chapter in chapters}

    last_chapter_by_strand = {"quest": 0, "fire": 0, "constellation": 0}
    previous_dominant = ""
    consecutive = 0

    for index, beat in enumerate(outline.chapter_outline, start=1):
        draft = draft_lookup.get(beat.chapter_number)
        review_notes = continuity_report.chapter_notes.get(
            beat.chapter_number,
            {"hard_violations": [], "soft_suggestions": []},
        )
        dominant = _infer_strand(beat, index, profile)
        if dominant == previous_dominant:
            consecutive += 1
        else:
            consecutive = 1
        previous_dominant = dominant
        last_chapter_by_strand[dominant] = beat.chapter_number
        history.append({"chapter": beat.chapter_number, "dominant": dominant})

        hook_source = draft.ending_hook if draft and draft.ending_hook.strip() else beat.cliffhanger
        hook_type = _infer_hook_type(hook_source, profile)
        is_transition = _is_transition_chapter(beat)
        hook_strength = _infer_hook_strength(hook_source, is_transition, profile)
        micropayoffs = _infer_micropayoffs(beat, profile)
        coolpoints = _infer_coolpoints(beat, profile, dominant)

        chapter_meta[f"{beat.chapter_number:04d}"] = {
            "hook": {
                "type": hook_type,
                "content": hook_source,
                "strength": hook_strength,
            },
            "pattern": {
                "opening": "冲突开场" if index <= 3 else "承压推进",
                "hook": hook_type,
                "emotion_rhythm": "低→高" if dominant == "quest" else "绷→松→绷",
                "info_density": "high" if dominant == "constellation" else "medium",
                "dominant_strand": dominant,
            },
            "ending": {
                "time": "待填",
                "location": "待填",
                "emotion": beat.turning_point,
            },
            "coolpoint_patterns": coolpoints,
            "micropayoffs": micropayoffs,
            "review": {
                "hard_violations": list(review_notes["hard_violations"]),
                "soft_suggestions": list(review_notes["soft_suggestions"]),
            },
        }
        chapter_rows.append(
            {
                "chapter": beat.chapter_number,
                "title": draft.title if draft and draft.title.strip() else beat.title,
                "location": "",
                "word_count": _estimate_word_count(draft.body_markdown) if draft else 0,
                "characters": "",
                "summary": draft.recap if draft and draft.recap.strip() else beat.summary,
            }
        )
        reading_rows.append(
            {
                "chapter": beat.chapter_number,
                "hook_type": hook_type,
                "hook_strength": hook_strength,
                "coolpoint_patterns": coolpoints,
                "micropayoffs": micropayoffs,
                "hard_violations": list(review_notes["hard_violations"]),
                "soft_suggestions": list(review_notes["soft_suggestions"]),
                "is_transition": 1 if is_transition else 0,
                "override_count": 0,
                "debt_balance": 0.0,
            }
        )

    strand_tracker = {
        "last_quest_chapter": last_chapter_by_strand["quest"],
        "last_fire_chapter": last_chapter_by_strand["fire"],
        "last_constellation_chapter": last_chapter_by_strand["constellation"],
        "current_dominant": previous_dominant or "quest",
        "chapters_since_switch": consecutive,
        "history": history,
    }
    return chapter_meta, strand_tracker, chapter_rows, reading_rows


def _estimate_word_count(text: str) -> int:
    return len("".join((text or "").split()))


def _write_index_db(
    db_path: Path,
    chapter_rows: List[Dict[str, Any]],
    reading_rows: List[Dict[str, Any]],
    continuity_report: ContinuityReport,
) -> None:
    with sqlite3.connect(db_path) as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS chapters (
                chapter INTEGER PRIMARY KEY,
                title TEXT,
                location TEXT,
                word_count INTEGER,
                characters TEXT,
                summary TEXT,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS chapter_reading_power (
                chapter INTEGER PRIMARY KEY,
                hook_type TEXT,
                hook_strength TEXT DEFAULT 'medium',
                coolpoint_patterns TEXT,
                micropayoffs TEXT,
                hard_violations TEXT,
                soft_suggestions TEXT,
                is_transition INTEGER DEFAULT 0,
                override_count INTEGER DEFAULT 0,
                debt_balance REAL DEFAULT 0.0,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS review_metrics (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                start_chapter INTEGER,
                end_chapter INTEGER,
                overall_score REAL DEFAULT 0.0,
                dimension_scores TEXT,
                severity_counts TEXT,
                critical_issues TEXT,
                report_file TEXT,
                notes TEXT,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS writing_checklist_scores (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                chapter INTEGER,
                template TEXT,
                total_items INTEGER DEFAULT 0,
                required_items INTEGER DEFAULT 0,
                completed_items INTEGER DEFAULT 0,
                completed_required INTEGER DEFAULT 0,
                total_weight REAL DEFAULT 0.0,
                completed_weight REAL DEFAULT 0.0,
                completion_rate REAL DEFAULT 0.0,
                score REAL DEFAULT 0.0,
                score_breakdown TEXT,
                pending_items TEXT,
                source TEXT,
                notes TEXT,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
            """
        )

        cursor.execute("DELETE FROM chapters")
        cursor.execute("DELETE FROM chapter_reading_power")
        cursor.execute("DELETE FROM review_metrics")
        for row in chapter_rows:
            cursor.execute(
                """
                INSERT INTO chapters (chapter, title, location, word_count, characters, summary)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    row["chapter"],
                    row["title"],
                    row["location"],
                    row["word_count"],
                    row["characters"],
                    row["summary"],
                ),
            )
        for row in reading_rows:
            cursor.execute(
                """
                INSERT INTO chapter_reading_power
                (chapter, hook_type, hook_strength, coolpoint_patterns, micropayoffs,
                 hard_violations, soft_suggestions, is_transition, override_count, debt_balance)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    row["chapter"],
                    row["hook_type"],
                    row["hook_strength"],
                    json.dumps(row["coolpoint_patterns"], ensure_ascii=False),
                    json.dumps(row["micropayoffs"], ensure_ascii=False),
                    json.dumps(row["hard_violations"], ensure_ascii=False),
                    json.dumps(row["soft_suggestions"], ensure_ascii=False),
                    row["is_transition"],
                    row["override_count"],
                    row["debt_balance"],
                ),
            )
        cursor.execute(
            """
            INSERT INTO review_metrics
            (start_chapter, end_chapter, overall_score, dimension_scores, severity_counts,
             critical_issues, report_file, notes)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                chapter_rows[0]["chapter"] if chapter_rows else 0,
                chapter_rows[-1]["chapter"] if chapter_rows else 0,
                round(continuity_report.overall_score, 1),
                json.dumps({"continuity": round(continuity_report.overall_score, 1)}, ensure_ascii=False),
                json.dumps(continuity_report.severity_counts, ensure_ascii=False),
                json.dumps(
                    [
                        {
                            "chapters": list(item.chapters),
                            "title": item.title,
                            "detail": item.detail,
                        }
                        for item in continuity_report.findings
                        if item.severity in {"high", "medium"}
                    ],
                    ensure_ascii=False,
                ),
                "连续性审查.md",
                f"共检测到 {len(continuity_report.findings)} 条连续性问题/提醒。",
            ),
        )
        conn.commit()


def _render_creative_constraints(request: NovelRequest, profile: Dict[str, Any]) -> str:
    lines = [
        "# 创意约束",
        "",
        f"## 题材画像",
        f"- 匹配题材：{profile['matched_genre']}",
        f"- 工程 profile：{profile['name']}（{profile['id']}）",
        f"- 核心描述：{profile['description']}",
        "",
        "## 结构硬约束",
    ]
    lines.extend(f"- {item}" for item in profile["creative_constraints"])
    lines.extend(["", "## 用户明确要求"])
    lines.extend(f"- {item}" for item in (request.must_include or ["保持强钩子和持续推进"]))
    lines.extend(["", "## 明确避免"])
    lines.extend(f"- {item}" for item in (request.avoid or ["灌水式旁白", "设定失控"]))
    return "\n".join(lines)


def _render_world_setting(request: NovelRequest, outline: Outline, profile: Dict[str, Any]) -> str:
    lines = [
        "# 世界观设定",
        "",
        "## 世界一句话",
        outline.one_liner,
        "",
        "## 背景场域",
        f"- 设定：{request.setting or '由大纲推进中补完'}",
        f"- 题材：{request.genre}",
        f"- 目标读者：{request.target_reader}",
        "",
        "## 核心规则",
    ]
    lines.extend(f"- {item}" for item in profile["world_rules"])
    lines.extend(["", "## 世界运转支点"])
    lines.extend(f"- {item}" for item in (outline.world_bible or ["待补充世界规则"]))
    return "\n".join(lines)


def _render_protagonist_card(protagonist: Any, request: NovelRequest, profile: Dict[str, Any]) -> str:
    name = protagonist.name if protagonist else "待命名主角"
    lines = [
        "# 主角卡",
        "",
        "## 基本信息",
        f"- 姓名：{name}",
        f"- 身份：{protagonist.role if protagonist else '主角'}",
        f"- 起点状态：{request.premise}",
        "",
        "## 动机与目标",
        f"- 短期目标：{protagonist.goal if protagonist else '先活下来'}",
        f"- 真正渴望：{request.core_hook or '想搞清自己为何被卷入'}",
        "",
        "## 缺陷与代价",
        f"- 性格缺陷：{protagonist.flaw if protagonist else '冲动'}",
        f"- 隐藏秘密：{protagonist.secret if protagonist else '待补充'}",
        "",
        "## 成长弧线",
        f"- 角色弧线：{protagonist.arc if protagonist else '从被动应对走向主动布局'}",
        "",
        "## OOC 警戒",
    ]
    lines.extend(f"- {item}" for item in profile["creative_constraints"][:2])
    return "\n".join(lines)


def _render_antagonist_design(request: NovelRequest, outline: Outline, profile: Dict[str, Any]) -> str:
    protagonist = outline.main_characters[0] if outline.main_characters else None
    rival = outline.main_characters[1] if len(outline.main_characters) > 1 else None
    lines = [
        "# 反派设计",
        "",
        "## 基本信息",
        f"- 名称：{rival.name if rival else '待命名对手'}",
        f"- 身份/势力：{rival.role if rival else '与主角目标冲突的阵营核心'}",
        "- 出场时机：前 1/3 章节必须有存在感",
        "",
        "## 反派分层",
        "| 层级 | 名称 | 阶段 | 目标 | 与主角关系 |",
        "|------|------|------|------|------------|",
        f"| 小反派 | {rival.name if rival else '眼前阻力'} | 前期 | 阻断主角试探 | 正面对撞 |",
        "| 中反派 | 背后操盘者 | 中期 | 扩大利益盘 | 镜像压制 |",
        "| 大反派 | 终局权力源 | 后期 | 守住旧秩序 | 根本价值冲突 |",
        "",
        "## 镜像对抗",
        f"- 与主角共享欲望/缺陷：{protagonist.flaw if protagonist else '控制欲'}",
        f"- 反派道路：把“{request.core_hook or '核心规则'}”当成剥削工具",
        "- 价值观冲突点：主角要活出选择权，反派要把所有人推回既定轨道。",
    ]
    return "\n".join(lines)


def _render_golden_finger_design(request: NovelRequest, outline: Outline, profile: Dict[str, Any]) -> str:
    state = _build_golden_finger_state(request)
    protagonist = outline.main_characters[0] if outline.main_characters else None
    lines = [
        "# 金手指设计",
        "",
        "## 设定定位",
        f"- 题材适配点：{profile['name']}",
        f"- 读者可见度：{'暗牌' if state['name'] == '无金手指' else '半明牌'}",
        "",
        f"## 类型",
        state["name"],
        "",
        "## 核心功能",
        f"- 功能描述：{_describe_golden_finger(profile, request)}",
        f"- 触发条件：主角在遭遇“{request.core_hook or request.premise}”时才可启动",
        f"- 代价/限制：{_golden_finger_cost(profile)}",
        "",
        "## 升级路线",
        f"- 初始形态：辅助主角处理 {protagonist.goal if protagonist else '眼前危机'}",
        "- 中期提升：把一次局部收益放大成结构性优势",
        "- 最终形态：让主角能主动制定规则，而不是只被规则追着跑",
    ]
    return "\n".join(lines)


def _render_genre_fusion(request: NovelRequest, profile: Dict[str, Any]) -> str:
    lines = [
        "# 复合题材-融合逻辑",
        "",
        "## 题材组成",
        f"- 主题材：{request.genre}",
        "- 副题材：如需叠加，可在此继续填写",
        "- 占比建议：7:3",
        "",
        "## 融合目标",
        f"- 共同核心冲突：{request.core_hook or request.premise}",
        f"- 共同爽点目标：{profile['coolpoint_config']['preferred_patterns'][0]}",
        "- 读者承诺：每章都有推进，关键节点给出明确兑现。",
        "",
        "## 风险清单",
        "- 风格割裂点：副题材不能压过主题材的追更动机。",
        "- 设定冲突点：所有新规则都要回到主线代价上。",
        "- 规避办法：章纲里明确“本章主导线 + 副线底色”。",
    ]
    return "\n".join(lines)


def _render_master_outline(request: NovelRequest, outline: Outline, volume_plan: List[Dict[str, Any]]) -> str:
    lines = [
        "# 总纲",
        "",
        "## 故事一句话",
        outline.one_liner,
        "",
        "## 创意约束",
        f"- 反套路规则：{_join_unique(request.avoid) or '避免模板化推进'}",
        f"- 硬约束：{_join_unique(request.must_include) or '每章都要留钩子'}",
        f"- 主角缺陷：{outline.main_characters[0].flaw if outline.main_characters else '待补充'}",
        f"- 反派镜像：{outline.main_characters[1].arc if len(outline.main_characters) > 1 else '待补充'}",
        "",
        "## 卷划分",
        "| 卷号 | 卷名 | 章节范围 | 核心冲突 | 卷末高潮 |",
        "|------|------|----------|----------|----------|",
    ]
    for item in volume_plan:
        lines.append(
            f"| {item['volume_id']} | {item['name']} | 第{item['start']}-{item['end']}章 | {item['conflict']} | {item['climax']} |"
        )
    lines.extend(["", "## 关键爽点里程碑"])
    for item in volume_plan:
        lines.append(f"- 第{item['end']}章：{item['climax']}")
    lines.extend(["", "## 伏笔表", "| 伏笔内容 | 埋设章 | 回收章 | 层级 |", "|----------|--------|--------|------|"])
    for beat in outline.chapter_outline[: min(3, len(outline.chapter_outline))]:
        lines.append(f"| {beat.cliffhanger} | {beat.chapter_number} | 待回收 | 支线 |")
    return "\n".join(lines)


def _render_volume_beat_sheet(volume_plan: List[Dict[str, Any]]) -> str:
    lines = ["# 卷节拍表", ""]
    for item in volume_plan:
        lines.extend(
            [
                f"## 第 {item['volume_id']} 卷：{item['name']}",
                "",
                f"> 章节范围: 第 {item['start']} - {item['end']} 章",
                f"> 核心冲突: {item['conflict']}",
                f"> 卷末高潮: {item['climax']}",
                "",
                "### 开卷承诺",
                f"- 本卷读者承诺：{item['promise']}",
                "### 催化事件",
                f"- 事件：{item['catalyst']}",
                "### 中段反转",
                f"- 反转事件：{item['midpoint']}",
                "### 卷末最低谷",
                f"- 最低谷事件：{item['all_is_lost']}",
                "### 卷末兑现",
                f"- 本卷兑现：{item['climax']}",
                f"- 新钩子：{item['payoff']}",
                "",
            ]
        )
    return "\n".join(lines).rstrip()


def _render_coolpoint_plan(request: NovelRequest, outline: Outline, profile: Dict[str, Any]) -> str:
    lines = [
        "# 爽点规划",
        "",
        "## 核心卖点",
    ]
    lines.extend(f"- {item}" for item in outline.selling_points[:5])
    lines.extend(
        [
            "",
            "## 题材偏好爽点模式",
        ]
    )
    lines.extend(f"- {item}" for item in profile["coolpoint_config"]["preferred_patterns"])
    lines.extend(
        [
            "",
            "## 章节分布建议",
            "| 章节范围 | 主导爽点类型 | 备注 |",
            "|----------|--------------|------|",
        ]
    )
    volume_plan = _build_volume_plan(request, outline)
    for item in volume_plan:
        lines.append(
            f"| {item['start']}-{item['end']} | {profile['coolpoint_config']['preferred_patterns'][0]} / {profile['coolpoint_config']['preferred_patterns'][1] if len(profile['coolpoint_config']['preferred_patterns']) > 1 else profile['coolpoint_config']['preferred_patterns'][0]} | 围绕本卷承诺做组合爽点 |"
        )
    return "\n".join(lines)


def _infer_strand(beat: ChapterBeat, index: int, profile: Dict[str, Any]) -> str:
    text = " ".join([beat.title, beat.goal, beat.conflict, beat.turning_point, beat.summary])
    fire_words = ["感情", "关系", "恋", "心动", "搭档", "亲密", "误会", "告白", "婚", "救她", "救他"]
    constellation_words = ["规则", "势力", "世界", "真相", "档案", "历史", "组织", "阵营", "设定", "秘密"]
    if any(word in text for word in fire_words):
        return "fire"
    if any(word in text for word in constellation_words):
        return "constellation"
    fire_gap_max = profile["pacing_config"]["strand_fire_gap_max"]
    if index > 1 and index % max(3, min(fire_gap_max, 6)) == 0:
        return "fire"
    if index % 4 == 0:
        return "constellation"
    return "quest"


def _infer_hook_type(cliffhanger: str, profile: Dict[str, Any]) -> str:
    text = cliffhanger or ""
    for hook_type, keywords in HOOK_KEYWORDS.items():
        if any(word in text for word in keywords):
            return hook_type
    return profile["hook_config"]["preferred_types"][0]


def _infer_hook_strength(cliffhanger: str, is_transition: bool, profile: Dict[str, Any]) -> str:
    if not (cliffhanger or "").strip():
        return "weak"
    if is_transition:
        return "weak"
    strong_words = ["生死", "马上", "真相", "暴露", "倒计时", "必须", "今晚", "下一刻"]
    if any(word in cliffhanger for word in strong_words):
        return "strong"
    return profile["hook_config"]["strength_baseline"]


def _infer_micropayoffs(beat: ChapterBeat, profile: Dict[str, Any]) -> List[str]:
    preferred = list(profile["micropayoff_config"]["preferred_types"])
    text = " ".join([beat.goal, beat.turning_point, beat.summary])
    found: List[str] = []
    if any(word in text for word in ["得到", "拿到", "收获", "升级", "突破"]):
        found.append("资源兑现")
    if any(word in text for word in ["真相", "线索", "发现", "揭开"]):
        found.append("信息兑现")
    if any(word in text for word in ["关系", "信任", "和解", "靠近"]):
        found.append("关系兑现")
    for item in preferred:
        if item not in found:
            found.append(item)
        if len(found) >= max(1, profile["micropayoff_config"]["transition_min"]):
            break
    return found[:2]


def _infer_coolpoints(beat: ChapterBeat, profile: Dict[str, Any], dominant: str) -> List[str]:
    preferred = list(profile["coolpoint_config"]["preferred_patterns"])
    text = " ".join([beat.conflict, beat.turning_point, beat.summary])
    patterns: List[str] = []
    if any(word in text for word in ["打脸", "碾压", "翻盘", "反杀"]):
        patterns.append("反派翻车")
    if any(word in text for word in ["身份", "暴露", "揭露"]):
        patterns.append("身份掉马")
    if dominant == "fire" and "甜蜜超预期" in preferred:
        patterns.append("甜蜜超预期")
    for item in preferred:
        if item not in patterns:
            patterns.append(item)
        if len(patterns) >= 2:
            break
    return patterns[:2]


def _is_transition_chapter(beat: ChapterBeat) -> bool:
    text = " ".join([beat.goal, beat.summary, beat.conflict])
    return any(word in text for word in ["铺垫", "准备", "试探", "调查", "休整", "布局"])


def _build_golden_finger_state(request: NovelRequest) -> Dict[str, Any]:
    genre = request.genre
    if any(tag in genre for tag in ["言情", "权谋", "商战"]):
        return {"name": "无金手指", "level": 0, "cooldown": 0, "skills": []}
    if any(tag in genre for tag in ["玄幻", "升级", "无限", "末世"]):
        return {"name": "成长型规则外挂", "level": 1, "cooldown": 1, "skills": ["代价换增益"]}
    return {"name": "信息差感知", "level": 1, "cooldown": 1, "skills": ["提前感知异常"]}


def _describe_golden_finger(profile: Dict[str, Any], request: NovelRequest) -> str:
    mode = profile.get("golden_finger_mode", "auto")
    if mode == "disabled":
        return "默认不设置外挂型金手指，主要依靠角色选择和结构性信息差。"
    if mode == "optional":
        return "只提供有限规则提示，不直接替主角解题。"
    return "提供可视化反馈或规则提示，但必须付出明确代价。"


def _golden_finger_cost(profile: Dict[str, Any]) -> str:
    if profile.get("golden_finger_mode") == "disabled":
        return "不适用，主线依赖人物和局势推动。"
    return "每次使用都会消耗资源、暴露秘密或触发更高阶风险。"


def _default_world_points(genre: str, point_type: str) -> List[str]:
    presets = {
        "power": {
            "玄幻升级": ["境界体系", "资源阶梯", "势力压制"],
            "无限流": ["副本规则", "团队分工", "奖励结算"],
        },
        "faction": {
            "都市悬疑": ["地方利益集团", "警方/媒体/民间线人"],
            "古言权谋": ["家族", "朝堂", "内廷"],
        },
        "location": {
            "都市悬疑": ["案发地", "核心城区", "隐藏档案点"],
            "科幻末世": ["安全区", "污染区", "资源集散地"],
        },
    }
    return presets.get(point_type, {}).get(genre, [])


def _join_unique(items: List[str]) -> str:
    seen = set()
    result: List[str] = []
    for item in items:
        cleaned = str(item).strip()
        if not cleaned or cleaned in seen:
            continue
        seen.add(cleaned)
        result.append(cleaned)
    return "；".join(result)
