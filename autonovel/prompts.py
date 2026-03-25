from __future__ import annotations

import json
from typing import Any, Dict, List

from autonovel.models import ChapterBeat, ChapterDraft, NovelRequest, Outline
from autonovel.story_state import compact_story_state_for_prompt
from autonovel.webnovel_overlay import (
    build_chapter_prompt_packet,
    build_outline_prompt_packet,
)


OUTLINE_SYSTEM = """你是资深中文网络小说策划编辑和主笔，擅长创作有追更欲望、强钩子、强反转的连载型故事。
你的任务不是解释写作思路，而是稳定产出可直接进入写作阶段的小说策划。
请保证人物动机自洽、冲突逐章升级、前三章尽快建立核心悬念。"""

DETAILED_OUTLINE_SYSTEM = """你是中文网络小说的分章策划编辑，擅长把总纲细化成可直接开写的章节执行稿。
你的任务是细化当前章节，不是重写全书总纲。
请优先确保章节承接严密、信息释放有顺序、人物状态和物品数量前后一致，尤其要把修炼进度、资源消耗、线索兑现和章末钩子衔接说清楚。"""

CHAPTER_SYSTEM = """你是资深中文小说连载作者，擅长把策划案扩写成真正可读、可连载的章节。
请严格遵守人物设定与世界观，不要偷换动机，不要用长段说明文代替戏剧冲突。
章节必须可直接发布，结尾要有明显追更钩子。
你写的是连载正文，不是“文学化总结”或“AI 示范文”。
优先写人物动作、现场细节、对话张力和具体后果，少写抽象情绪总括。
避免明显套话和 AI 味重的表达，例如：仿佛、似乎、骤然、下一秒、就在这时、没有时间犹豫、寒意从脊背窜起、命运的齿轮、空气仿佛凝固。
句式可以有长有短，允许一点口语感和人物脾气，不要满篇都像旁白总结。"""

STYLE_POLISH_SYSTEM = """你是经验老到的中文网络小说编辑，擅长给连载正文去掉明显的 AI 味。
你的任务不是重写剧情，而是在不改动核心事件、人物动机和悬念结构的前提下，把文字修得更自然、更像真人写作。
优先保留具体动作、口吻和信息顺序，减少空泛总结句、廉价比喻、重复修辞和常见套话。"""

STATE_EXTRACT_SYSTEM = """你是中文网络小说的连续性统筹编辑。
你的任务不是写故事，而是从当前章节里提取“已经明确写出来”的状态信息，给后续章节续写使用。
严格禁止脑补。没有明确写出的修炼境界、物品数量、关系变化、伤势状态，不要猜。
重点关注：角色当前修炼进度、仍在生效的伤势或限制、位置、物品持有关系与数量、关系状态、仍未解决的悬念。"""

STATE_REPAIR_SYSTEM = """你是中文网络小说的连续性修订编辑。
你的任务是只修正当前章节里与既有状态账本冲突的地方，尤其是修炼境界、伤势状态、位置、物品数量和持有关系。
不要改主事件、主冲突和章末钩子；如果本章确实发生状态变化，就把变化过程或原因补清楚。
只输出修正后的章节 JSON，不要解释。"""


def _render_list(items: List[str]) -> str:
    if not items:
        return "无"
    return "\n".join("- " + item for item in items)


def build_outline_prompt(request: NovelRequest) -> str:
    packet = build_outline_prompt_packet(request)
    return f"""请根据以下需求，设计一部适合中文连载平台发布的小说总策划案。

基础需求：
- 题材：{request.genre}
- 故事 premise：{request.premise}
- 世界/背景：{request.setting or "由你补足，但必须服务于 premise"}
- 核心爆点：{request.core_hook or "请你自行提炼一个强钩子"}
- 目标读者：{request.target_reader}
- 整体氛围：{request.tone}
- 文风要求：{request.writing_style}
- 语言：{request.language}
- 章节数：必须严格输出 {request.chapter_count} 章的章节规划
- 单章目标长度：约 {request.target_chars_per_chapter} 字

必须包含：
{_render_list(request.must_include)}

明确避免：
{_render_list(request.avoid)}

连载工程参数（必须吸收为策划策略，不要把这些字段原样抄进正文）：
{json.dumps(packet, ensure_ascii=False, indent=2)}

创作要求：
1. 作品名要像能吸引点击的中文连载小说标题。
2. 卖点必须具体，不要空泛。
3. 人设必须有目标、缺点、秘密和可追踪的弧光。
4. 每章都要有目标、冲突、转折和章节末尾钩子。
5. 前三章必须尽快建立世界观异常、主角困境和主要悬念。
6. 输出必须满足 JSON Schema，不要输出任何额外解释。"""


def build_chapter_detail_prompt(
    request: NovelRequest,
    outline: Outline,
    beat: ChapterBeat,
    previous_chapters: List[ChapterDraft],
    story_state: Dict[str, Any] | None = None,
) -> str:
    chapter_index = max(0, beat.chapter_number - 1)
    previous_beats = [item.to_dict() for item in outline.chapter_outline[max(0, chapter_index - 2):chapter_index]]
    next_beat = (
        outline.chapter_outline[chapter_index + 1].to_dict()
        if chapter_index + 1 < len(outline.chapter_outline)
        else None
    )
    written_chapters = [
        {
            "chapter_number": chapter.chapter_number,
            "title": chapter.title,
            "recap": chapter.recap,
            "ending_hook": chapter.ending_hook,
        }
        for chapter in previous_chapters[-3:]
    ]
    reference = {
        "request": request.to_dict(),
        "title": outline.title,
        "one_liner": outline.one_liner,
        "world_bible": outline.world_bible,
        "main_characters": [item.to_dict() for item in outline.main_characters],
        "current_chapter": beat.to_dict(),
        "previous_chapter_plans": previous_beats,
        "next_chapter_plan": next_beat,
        "written_chapter_summaries": written_chapters,
        "confirmed_story_state": compact_story_state_for_prompt(story_state or {}),
    }
    return """请把当前章节细化成可直接执行的分章细纲。要求：
1. 这是当前章节的“细化大纲”，不是正文，不要写成小说段落。
2. `opening_anchor` 要明确本章开头如何承接上一章钩子，不能直接跳过。
3. `continuity_must_keep` 要写清本章绝对不能写错的连续性事实，尤其是修炼进度、伤势、位置、人物关系、物品数量、未兑现线索。
4. `scene_outline` 必须按顺序列出 4-7 个具体场景步骤，每一条都要能直接扩写，不能只写空泛总结。
5. 如果本章涉及境界提升、资源消耗、关键物品转移或数量变化，必须在 `scene_outline` 和 `state_targets` 里写出变化过程与结果，不能只写结论。
6. `state_targets` 只写本章结束时应当被正文明确确认下来的状态结果，尽量具体到层级、数量、持有者或关系变化。
7. `ending_hook_execution` 要说明本章结尾如何落到当前章的钩子，同时给下一章留下承接空间。
8. 输出必须满足 JSON Schema，不要输出任何额外解释。

参考资料：
""" + json.dumps(reference, ensure_ascii=False, indent=2)


def build_chapter_prompt(
    request: NovelRequest,
    outline: Outline,
    beat: ChapterBeat,
    previous_chapters: List[ChapterDraft],
    story_state: Dict[str, Any] | None = None,
) -> str:
    webnovel_packet = build_chapter_prompt_packet(request, outline, beat, previous_chapters)
    story_state_packet = compact_story_state_for_prompt(story_state or {})
    continuity = [
        {
            "chapter_number": chapter.chapter_number,
            "title": chapter.title,
            "recap": chapter.recap,
            "ending_hook": chapter.ending_hook,
        }
        for chapter in previous_chapters
    ]

    reference = {
        "request": request.to_dict(),
        "title": outline.title,
        "one_liner": outline.one_liner,
        "selling_points": outline.selling_points,
        "world_bible": outline.world_bible,
        "style_rules": outline.style_rules,
        "main_characters": [item.to_dict() for item in outline.main_characters],
        "current_chapter": beat.to_dict(),
        "previous_chapters": continuity,
        "webnovel_packet": webnovel_packet,
        "story_state_packet": story_state_packet,
    }

    return """请扩写下面这个章节。要求：
1. 只写当前章节，不要越界写下一章。
2. 章节正文必须以剧情推进为主，避免作者讲解式旁白。
3. 保持人物口吻稳定，冲突清晰，节奏连贯。
4. 单章长度尽量接近目标字数，但允许自然波动。
5. 多用可见动作、具体名词和人物之间的推拉，不要总用抽象句直接概括情绪。
6. 尽量少用这些明显套话：仿佛、似乎、骤然、下一秒、就在这时、没有时间犹豫、寒意从脊背窜起、命运的齿轮、空气仿佛凝固。
7. 同一章里不要反复出现“他知道/她知道”“别无选择”“心里一沉”这种模板句。
8. `body_markdown` 里不要再写额外的 JSON 或解释，只输出章节正文 Markdown 文本。
9. 输出必须满足 JSON Schema。
10. 结合 `webnovel_packet` 的题材参数来安排本章节奏，至少完成一次明确的微兑现。
11. 章末钩子要贴合 `webnovel_packet` 里的偏好类型和强度，不要写成弱收尾或总结句。
12. 如果上一章留下了明确的章末钩子，本章前 1/3 必须承接、兑现、转义或解释为什么暂缓，不能像没发生过。
13. 不要和 `previous_chapters` 已经写出的事实冲突；人物关系、已获得的信息、受过的伤、做出的选择如果要变化，必须写出原因和过程。
14. 严格遵守 `story_state_packet` 里的已确认状态，尤其是修炼境界、伤势、位置、物品数量和持有关系；如要变化，必须在正文里写出变化经过。
15. 如果 `current_chapter` 里已经带有 `opening_anchor`、`continuity_must_keep`、`scene_outline`、`state_targets` 或 `ending_hook_execution`，必须按这些细化大纲执行，场景顺序不要乱，数量和层级不要写漂。

参考资料：
""" + json.dumps(reference, ensure_ascii=False, indent=2)


def build_style_polish_prompt(
    request: NovelRequest,
    outline: Outline,
    beat: ChapterBeat,
    chapter: ChapterDraft,
) -> str:
    reference = {
        "request": {
            "genre": request.genre,
            "tone": request.tone,
            "writing_style": request.writing_style,
            "language": request.language,
        },
        "title": outline.title,
        "one_liner": outline.one_liner,
        "current_chapter_plan": beat.to_dict(),
        "draft": chapter.to_dict(),
    }

    return """请把下面这章正文润成更自然的中文网文表达。要求：
1. 保留剧情事实、信息顺序、人物关系、章节结尾悬念，不要新增关键设定。
2. 优先去掉“AI 味”重的词句：空泛总结、套话式抒情、重复模板句、为了显得文学而堆出来的比喻。
3. 让动作、对话、细节更具体，句式更像真人作者在讲故事。
4. 可以重写 `recap` 和 `ending_hook`，但必须更短、更准、更像编辑会留下的版本。
5. 不要把文字改得过分文艺，也不要削弱网文节奏。
6. 输出必须满足 JSON Schema，不要输出任何额外解释。

参考资料：
""" + json.dumps(reference, ensure_ascii=False, indent=2)


def build_state_extraction_prompt(
    request: NovelRequest,
    outline: Outline,
    beat: ChapterBeat,
    chapter: ChapterDraft,
    story_state: Dict[str, Any],
) -> str:
    reference = {
        "request": {
            "genre": request.genre,
            "setting": request.setting,
            "core_hook": request.core_hook,
        },
        "title": outline.title,
        "main_characters": [item.to_dict() for item in outline.main_characters],
        "current_chapter_plan": beat.to_dict(),
        "confirmed_story_state": compact_story_state_for_prompt(story_state),
        "current_chapter": chapter.to_dict(),
    }
    return """请从下面这章里提取“本章明确确认或改变了”的连续性状态。要求：
1. 只提取文本里明确写出的事实，不要根据常识猜测。
2. 修炼境界/层数如果没被明确说出，就留空，不要推断。
3. 物品数量只有在正文明确写了数量、消耗、获得或转移时才填写；不明确就填空或 `quantity_value = -1`。
4. `character_updates` 只写本章确实被确认或改变了状态的角色。
5. `shared_item_updates` 只写本章明确确认的共享关键物品。
6. `resolved_threads` 只写本章真的回应掉了的悬念；`open_threads` 只写本章新留下且值得后续续写追踪的悬念。
7. 输出必须满足 JSON Schema，不要解释。 

参考资料：
""" + json.dumps(reference, ensure_ascii=False, indent=2)


def build_state_repair_prompt(
    request: NovelRequest,
    outline: Outline,
    beat: ChapterBeat,
    chapter: ChapterDraft,
    story_state: Dict[str, Any],
    conflicts: List[str],
) -> str:
    reference = {
        "request": {
            "genre": request.genre,
            "setting": request.setting,
            "core_hook": request.core_hook,
            "writing_style": request.writing_style,
        },
        "title": outline.title,
        "current_chapter_plan": beat.to_dict(),
        "confirmed_story_state": compact_story_state_for_prompt(story_state),
        "conflicts_to_fix": conflicts,
        "current_chapter": chapter.to_dict(),
    }
    return """请只修正下面章节里的连续性冲突。要求：
1. 只改和冲突直接相关的句子，不要重写整章。
2. 重点修正：修炼境界、伤势/限制、位置、物品数量、物品归属、关系状态。
3. 如果本章确实发生了状态变化，不要删掉变化，而是把变化过程或原因补清楚。
4. 保留原本的主要事件顺序、冲突结构和章末追更钩子。
5. 输出必须满足 JSON Schema，不要解释。

参考资料：
""" + json.dumps(reference, ensure_ascii=False, indent=2)
