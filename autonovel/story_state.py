from __future__ import annotations

import copy
from typing import Any, Dict, Iterable, List, Sequence

from autonovel.models import NovelRequest, Outline


STATE_ACTIONS = {"gain", "loss", "consume", "set", "unchanged", "unknown"}
RELATION_ACTIONS = {"closer", "worse", "allied", "hostile", "unchanged", "unknown"}
CHANGE_EXPLANATION_TERMS = ("突破", "晋升", "晋级", "跌落", "受损", "恢复", "回落", "耗尽", "消耗", "丢失", "换掉", "转交", "暴露", "伪装", "隐藏")
DEFAULT_CULTIVATION_VALUE = ""


def build_initial_story_state(request: NovelRequest, outline: Outline) -> Dict[str, Any]:
    characters: Dict[str, Dict[str, Any]] = {}
    all_characters = [item for item in outline.main_characters if item.name.strip()]
    for character in all_characters:
        relationships: Dict[str, Dict[str, Any]] = {}
        for other in all_characters:
            if other.name == character.name:
                continue
            relationships[other.name] = {
                "status": other.role if len(all_characters) == 2 else "",
                "updated_at": 0,
                "note": "",
            }
        characters[character.name] = {
            "name": character.name,
            "role": character.role,
            "goal": character.goal,
            "arc": character.arc,
            "cultivation_level": DEFAULT_CULTIVATION_VALUE,
            "cultivation_updated_at": 0,
            "cultivation_note": "",
            "statuses": [],
            "status_updated_at": 0,
            "location": "",
            "location_updated_at": 0,
            "relationships": relationships,
            "inventory": {},
            "notes": [character.secret] if character.secret else [],
        }

    open_threads = [
        beat.cliffhanger.strip()
        for beat in outline.chapter_outline[: min(4, len(outline.chapter_outline))]
        if beat.cliffhanger.strip()
    ]
    facts = [item.strip() for item in outline.world_bible[:6] if item.strip()]

    return {
        "title": outline.title,
        "genre": request.genre,
        "last_chapter": 0,
        "characters": characters,
        "shared_items": {},
        "facts": facts,
        "open_threads": _dedupe_keep_order(open_threads),
        "resolved_threads": [],
        "history": [],
    }


def normalize_story_state(state: Dict[str, Any] | None) -> Dict[str, Any]:
    if not isinstance(state, dict):
        return {}

    normalized = copy.deepcopy(state)
    normalized["title"] = str(normalized.get("title", "")).strip()
    normalized["genre"] = str(normalized.get("genre", "")).strip()
    normalized["last_chapter"] = int(normalized.get("last_chapter", 0) or 0)
    normalized["facts"] = _string_list(normalized.get("facts"))
    normalized["open_threads"] = _string_list(normalized.get("open_threads"))
    normalized["resolved_threads"] = _string_list(normalized.get("resolved_threads"))
    normalized["history"] = list(normalized.get("history") or [])

    characters = normalized.get("characters")
    if not isinstance(characters, dict):
        normalized["characters"] = {}
    else:
        cleaned_characters: Dict[str, Dict[str, Any]] = {}
        for name, payload in characters.items():
            character_name = str(name or payload.get("name", "")).strip()
            if not character_name:
                continue
            data = payload if isinstance(payload, dict) else {}
            cleaned_characters[character_name] = {
                "name": character_name,
                "role": str(data.get("role", "")).strip(),
                "goal": str(data.get("goal", "")).strip(),
                "arc": str(data.get("arc", "")).strip(),
                "cultivation_level": str(data.get("cultivation_level", "")).strip(),
                "cultivation_updated_at": int(data.get("cultivation_updated_at", 0) or 0),
                "cultivation_note": str(data.get("cultivation_note", "")).strip(),
                "statuses": _string_list(data.get("statuses")),
                "status_updated_at": int(data.get("status_updated_at", 0) or 0),
                "location": str(data.get("location", "")).strip(),
                "location_updated_at": int(data.get("location_updated_at", 0) or 0),
                "relationships": _normalize_relationships(data.get("relationships")),
                "inventory": _normalize_inventory(data.get("inventory")),
                "notes": _string_list(data.get("notes")),
            }
        normalized["characters"] = cleaned_characters

    normalized["shared_items"] = _normalize_inventory(normalized.get("shared_items"))
    return normalized


def empty_story_state_update(chapter_number: int) -> Dict[str, Any]:
    return {
        "chapter_number": chapter_number,
        "character_updates": [],
        "shared_item_updates": [],
        "new_facts": [],
        "resolved_threads": [],
        "open_threads": [],
    }


def compact_story_state_for_prompt(state: Dict[str, Any], max_characters: int = 8) -> Dict[str, Any]:
    normalized = normalize_story_state(state)
    characters = []
    for payload in list(normalized.get("characters", {}).values())[:max_characters]:
        inventory = []
        for item in payload.get("inventory", {}).values():
            inventory.append(
                {
                    "item_name": item["item_name"],
                    "quantity_text": item["quantity_text"],
                    "quantity_value": item["quantity_value"],
                    "updated_at": item["updated_at"],
                    "note": item["note"],
                }
            )
        relationships = []
        for target, relation in payload.get("relationships", {}).items():
            relationships.append(
                {
                    "target": target,
                    "status": relation.get("status", ""),
                    "updated_at": int(relation.get("updated_at", 0) or 0),
                    "note": relation.get("note", ""),
                }
            )
        characters.append(
            {
                "name": payload.get("name", ""),
                "role": payload.get("role", ""),
                "cultivation_level": payload.get("cultivation_level", ""),
                "cultivation_updated_at": payload.get("cultivation_updated_at", 0),
                "cultivation_note": payload.get("cultivation_note", ""),
                "statuses": list(payload.get("statuses", [])),
                "location": payload.get("location", ""),
                "inventory": inventory[:8],
                "relationships": relationships[:8],
                "notes": list(payload.get("notes", []))[:6],
            }
        )

    shared_items = []
    for item in list(normalized.get("shared_items", {}).values())[:12]:
        shared_items.append(
            {
                "item_name": item["item_name"],
                "owner": item["owner"],
                "quantity_text": item["quantity_text"],
                "quantity_value": item["quantity_value"],
                "updated_at": item["updated_at"],
                "note": item["note"],
            }
        )

    return {
        "last_confirmed_chapter": normalized.get("last_chapter", 0),
        "characters": characters,
        "shared_items": shared_items,
        "facts": list(normalized.get("facts", []))[:10],
        "open_threads": list(normalized.get("open_threads", []))[:10],
        "resolved_threads": list(normalized.get("resolved_threads", []))[:10],
    }


def merge_story_state(previous_state: Dict[str, Any], update: Dict[str, Any]) -> Dict[str, Any]:
    state = normalize_story_state(previous_state)
    chapter_number = int(update.get("chapter_number", state.get("last_chapter", 0)) or 0)
    state["last_chapter"] = max(state.get("last_chapter", 0), chapter_number)

    for raw_update in list(update.get("character_updates") or []):
        entry = _normalize_character_update(raw_update)
        if not entry["name"]:
            continue
        character = state["characters"].setdefault(
            entry["name"],
            {
                "name": entry["name"],
                "role": "",
                "goal": "",
                "arc": "",
                "cultivation_level": DEFAULT_CULTIVATION_VALUE,
                "cultivation_updated_at": 0,
                "cultivation_note": "",
                "statuses": [],
                "status_updated_at": 0,
                "location": "",
                "location_updated_at": 0,
                "relationships": {},
                "inventory": {},
                "notes": [],
            },
        )
        if entry["cultivation_level"]:
            character["cultivation_level"] = entry["cultivation_level"]
            character["cultivation_updated_at"] = chapter_number
            character["cultivation_note"] = entry["cultivation_change"]
        if entry["status"]:
            character["statuses"] = _dedupe_keep_order(entry["status"])
            character["status_updated_at"] = chapter_number
        if entry["location"]:
            character["location"] = entry["location"]
            character["location_updated_at"] = chapter_number
        if entry["notes"]:
            character["notes"] = _dedupe_keep_order(list(character["notes"]) + entry["notes"])

        for relation in entry["relationship_updates"]:
            target = relation["target"]
            if not target:
                continue
            character["relationships"][target] = {
                "status": relation["status"],
                "updated_at": chapter_number,
                "note": relation["note"],
            }

        for item_update in entry["inventory_updates"]:
            merged_item = _apply_inventory_update(
                character["inventory"].get(_normalize_key(item_update["item_name"])),
                item_update,
                chapter_number,
                default_owner=entry["name"],
            )
            character["inventory"][_normalize_key(item_update["item_name"])] = merged_item
            shared_item = state["shared_items"].get(_normalize_key(item_update["item_name"]))
            if merged_item.get("owner"):
                state["shared_items"][_normalize_key(item_update["item_name"])] = {
                    **merged_item,
                    "owner": merged_item["owner"],
                }
            elif shared_item is not None:
                state["shared_items"][_normalize_key(item_update["item_name"])] = shared_item

    for raw_item in list(update.get("shared_item_updates") or []):
        item_update = _normalize_item_update(raw_item, raw_item.get("owner"))
        if not item_update["item_name"]:
            continue
        merged = _apply_inventory_update(
            state["shared_items"].get(_normalize_key(item_update["item_name"])),
            item_update,
            chapter_number,
            default_owner=item_update["owner"],
        )
        state["shared_items"][_normalize_key(item_update["item_name"])] = merged
        owner = merged.get("owner", "")
        if owner:
            character = state["characters"].setdefault(
                owner,
                {
                    "name": owner,
                    "role": "",
                    "goal": "",
                    "arc": "",
                    "cultivation_level": DEFAULT_CULTIVATION_VALUE,
                    "cultivation_updated_at": 0,
                    "cultivation_note": "",
                    "statuses": [],
                    "status_updated_at": 0,
                    "location": "",
                    "location_updated_at": 0,
                    "relationships": {},
                    "inventory": {},
                    "notes": [],
                },
            )
            character["inventory"][_normalize_key(merged["item_name"])] = dict(merged)

    state["facts"] = _dedupe_keep_order(list(state.get("facts", [])) + _string_list(update.get("new_facts")))
    state["resolved_threads"] = _dedupe_keep_order(
        list(state.get("resolved_threads", [])) + _string_list(update.get("resolved_threads"))
    )
    open_threads = [
        item for item in state.get("open_threads", [])
        if item not in set(state["resolved_threads"])
    ]
    open_threads.extend(_string_list(update.get("open_threads")))
    state["open_threads"] = [item for item in _dedupe_keep_order(open_threads) if item not in set(state["resolved_threads"])]
    state["history"] = list(state.get("history", [])) + [
        {
            "chapter_number": chapter_number,
            "character_updates": len(update.get("character_updates") or []),
            "shared_item_updates": len(update.get("shared_item_updates") or []),
        }
    ]
    return state


def detect_story_state_conflicts(previous_state: Dict[str, Any], update: Dict[str, Any]) -> List[Dict[str, Any]]:
    state = normalize_story_state(previous_state)
    conflicts: List[Dict[str, Any]] = []

    for raw_character in list(update.get("character_updates") or []):
        character_update = _normalize_character_update(raw_character)
        if not character_update["name"]:
            continue
        previous_character = state.get("characters", {}).get(character_update["name"], {})
        conflicts.extend(_detect_cultivation_conflicts(previous_character, character_update))
        conflicts.extend(_detect_inventory_conflicts(previous_character.get("inventory", {}), character_update, owner=character_update["name"]))

    conflicts.extend(_detect_shared_item_conflicts(state.get("shared_items", {}), update))
    return conflicts


def format_story_state_conflicts(conflicts: Sequence[Dict[str, Any]]) -> List[str]:
    lines: List[str] = []
    for item in conflicts:
        label = item.get("field", "状态")
        subject = item.get("subject", "当前章节")
        detail = item.get("detail", "")
        lines.append(f"{subject} 的 {label} 与已确认状态不一致：{detail}".strip())
    return lines


def _detect_cultivation_conflicts(previous_character: Dict[str, Any], update: Dict[str, Any]) -> List[Dict[str, Any]]:
    previous_level = str(previous_character.get("cultivation_level", "")).strip()
    current_level = update["cultivation_level"]
    if not previous_level or not current_level or previous_level == current_level:
        return []
    if _cultivation_values_compatible(previous_level, current_level):
        return []
    explanation = " ".join([update["cultivation_change"]] + update["notes"])
    if _has_change_explanation(explanation):
        return []
    return [
        {
            "type": "cultivation_mismatch",
            "subject": update["name"],
            "field": "修炼进度",
            "detail": f"上一章确认是“{previous_level}”，本章变成“{current_level}”，但文本里没有交代突破、跌落或伪装原因。",
        }
    ]


def _detect_inventory_conflicts(
    previous_inventory: Dict[str, Any],
    update: Dict[str, Any],
    owner: str,
) -> List[Dict[str, Any]]:
    conflicts: List[Dict[str, Any]] = []
    for item_update in update["inventory_updates"]:
        key = _normalize_key(item_update["item_name"])
        previous_item = previous_inventory.get(key, {})
        conflicts.extend(_compare_item_values(previous_item, item_update, owner))
    return conflicts


def _detect_shared_item_conflicts(shared_items: Dict[str, Any], update: Dict[str, Any]) -> List[Dict[str, Any]]:
    conflicts: List[Dict[str, Any]] = []
    for raw_item in list(update.get("shared_item_updates") or []):
        item_update = _normalize_item_update(raw_item, raw_item.get("owner"))
        previous_item = shared_items.get(_normalize_key(item_update["item_name"]), {})
        owner = item_update.get("owner") or previous_item.get("owner") or "共享物品"
        conflicts.extend(_compare_item_values(previous_item, item_update, owner))
    return conflicts


def _compare_item_values(previous_item: Dict[str, Any], item_update: Dict[str, Any], owner: str) -> List[Dict[str, Any]]:
    previous_value = int(previous_item.get("quantity_value", -1) or -1)
    current_value = int(item_update.get("quantity_value", -1) or -1)
    action = item_update.get("action", "unknown")
    note = item_update.get("note", "")
    if not previous_item or current_value < 0 or previous_value < 0:
        return []
    if action not in STATE_ACTIONS:
        action = "unknown"
    detail = ""
    if action in {"unknown", "set"} and current_value != previous_value and not _has_change_explanation(note):
        detail = f"已确认数量是 {previous_value}，本章写成了 {current_value}，但没有说明获得、消耗或转移过程。"
    elif action == "unchanged" and current_value != previous_value:
        detail = f"标记为未变化，但已确认数量是 {previous_value}，本章却写成了 {current_value}。"
    elif action in {"loss", "consume"} and current_value > previous_value:
        detail = f"标记为减少/消耗，但数量从 {previous_value} 变成了 {current_value}。"
    elif action == "gain" and current_value < previous_value:
        detail = f"标记为获得，但数量从 {previous_value} 变成了 {current_value}。"
    if not detail:
        return []
    return [
        {
            "type": "item_quantity_mismatch",
            "subject": owner,
            "field": item_update["item_name"],
            "detail": detail,
        }
    ]


def _apply_inventory_update(
    previous_item: Dict[str, Any] | None,
    raw_update: Dict[str, Any],
    chapter_number: int,
    default_owner: str,
) -> Dict[str, Any]:
    update = _normalize_item_update(raw_update, default_owner)
    merged = {
        "item_name": update["item_name"],
        "owner": update["owner"] or (previous_item or {}).get("owner", default_owner),
        "quantity_text": update["quantity_text"] or (previous_item or {}).get("quantity_text", ""),
        "quantity_value": update["quantity_value"] if update["quantity_value"] >= 0 else int((previous_item or {}).get("quantity_value", -1) or -1),
        "action": update["action"],
        "note": update["note"] or (previous_item or {}).get("note", ""),
        "updated_at": chapter_number,
    }
    return merged


def _normalize_character_update(data: Dict[str, Any]) -> Dict[str, Any]:
    payload = data if isinstance(data, dict) else {}
    return {
        "name": str(payload.get("name", "")).strip(),
        "cultivation_level": str(payload.get("cultivation_level", "")).strip(),
        "cultivation_change": str(payload.get("cultivation_change", "")).strip(),
        "status": _string_list(payload.get("status")),
        "location": str(payload.get("location", "")).strip(),
        "relationship_updates": [
            _normalize_relationship_update(item)
            for item in list(payload.get("relationship_updates") or [])
            if _normalize_relationship_update(item)["target"]
        ],
        "inventory_updates": [
            _normalize_item_update(item, str(payload.get("name", "")).strip())
            for item in list(payload.get("inventory_updates") or [])
            if _normalize_item_update(item, str(payload.get("name", "")).strip())["item_name"]
        ],
        "notes": _string_list(payload.get("notes")),
    }


def _normalize_relationship_update(data: Dict[str, Any]) -> Dict[str, Any]:
    payload = data if isinstance(data, dict) else {}
    action = str(payload.get("change", "unknown")).strip() or "unknown"
    if action not in RELATION_ACTIONS:
        action = "unknown"
    return {
        "target": str(payload.get("target", "")).strip(),
        "status": str(payload.get("status", "")).strip(),
        "change": action,
        "note": str(payload.get("note", "")).strip(),
    }


def _normalize_item_update(data: Dict[str, Any], default_owner: str | None) -> Dict[str, Any]:
    payload = data if isinstance(data, dict) else {}
    action = str(payload.get("action", "unknown")).strip() or "unknown"
    if action not in STATE_ACTIONS:
        action = "unknown"
    quantity_value = payload.get("quantity_value", -1)
    try:
        numeric_quantity = int(quantity_value)
    except (TypeError, ValueError):
        numeric_quantity = -1
    return {
        "owner": str(payload.get("owner", default_owner or "")).strip(),
        "item_name": str(payload.get("item_name", "")).strip(),
        "quantity_text": str(payload.get("quantity_text", "")).strip(),
        "quantity_value": numeric_quantity,
        "action": action,
        "note": str(payload.get("note", "")).strip(),
    }


def _normalize_relationships(data: Any) -> Dict[str, Dict[str, Any]]:
    if not isinstance(data, dict):
        return {}
    normalized: Dict[str, Dict[str, Any]] = {}
    for target, payload in data.items():
        target_name = str(target or "").strip()
        if not target_name:
            continue
        item = payload if isinstance(payload, dict) else {}
        normalized[target_name] = {
            "status": str(item.get("status", "")).strip(),
            "updated_at": int(item.get("updated_at", 0) or 0),
            "note": str(item.get("note", "")).strip(),
        }
    return normalized


def _normalize_inventory(data: Any) -> Dict[str, Dict[str, Any]]:
    if not isinstance(data, dict):
        return {}
    normalized: Dict[str, Dict[str, Any]] = {}
    for key, payload in data.items():
        raw = payload if isinstance(payload, dict) else {}
        item_name = str(raw.get("item_name", key)).strip()
        if not item_name:
            continue
        normalized[_normalize_key(item_name)] = {
            "item_name": item_name,
            "owner": str(raw.get("owner", "")).strip(),
            "quantity_text": str(raw.get("quantity_text", "")).strip(),
            "quantity_value": _safe_int(raw.get("quantity_value", -1), default=-1),
            "action": str(raw.get("action", "unknown")).strip() or "unknown",
            "note": str(raw.get("note", "")).strip(),
            "updated_at": int(raw.get("updated_at", 0) or 0),
        }
    return normalized


def _normalize_key(value: str) -> str:
    return str(value or "").strip().lower()


def _safe_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _cultivation_values_compatible(previous_level: str, current_level: str) -> bool:
    left = previous_level.strip()
    right = current_level.strip()
    if not left or not right:
        return True
    if left == right:
        return True
    return left in right or right in left


def _has_change_explanation(text: str) -> bool:
    cleaned = str(text or "").strip()
    return any(term in cleaned for term in CHANGE_EXPLANATION_TERMS)


def _string_list(value: Any) -> List[str]:
    if isinstance(value, list):
        return [str(item).strip() for item in value if str(item).strip()]
    if isinstance(value, str):
        stripped = value.strip()
        return [stripped] if stripped else []
    return []


def _dedupe_keep_order(items: Iterable[str]) -> List[str]:
    seen: set[str] = set()
    result: List[str] = []
    for item in items:
        cleaned = str(item or "").strip()
        if not cleaned or cleaned in seen:
            continue
        seen.add(cleaned)
        result.append(cleaned)
    return result
