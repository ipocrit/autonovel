from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Sequence, Tuple

from autonovel.models import ChapterBeat, ChapterDraft, NovelRequest, Outline


LOW_SIGNAL_TERMS = {
    "主角",
    "章节",
    "本章",
    "故事",
    "局势",
    "推进",
    "关键",
    "危机",
    "升级",
    "危险",
    "问题",
    "代价",
    "线索",
    "真相",
    "事件",
    "计划",
    "准备",
    "调查",
    "布局",
    "试探",
    "局面",
    "选择",
    "转折",
    "目标",
    "阻碍",
    "必须",
    "继续",
    "下一章",
    "主线目标",
    "新的阻碍",
    "更大的真相碎片",
    "必须追更的问题",
    "危险升级",
    "局势升级",
    "关键一步",
}

SEVERITY_ORDER = {"high": 0, "medium": 1, "low": 2}
SEVERITY_PENALTIES = {"high": 12.0, "medium": 4.0, "low": 1.5}


@dataclass(frozen=True)
class ContinuityFinding:
    severity: str
    category: str
    title: str
    detail: str
    chapters: Tuple[int, ...]
    suggestion: str = ""
    evidence: Tuple[str, ...] = ()
    source: str = "rule-based"

    def to_dict(self) -> Dict[str, Any]:
        return {
            "severity": self.severity,
            "category": self.category,
            "title": self.title,
            "detail": self.detail,
            "chapters": list(self.chapters),
            "suggestion": self.suggestion,
            "evidence": list(self.evidence),
            "source": self.source,
        }


@dataclass
class ContinuityReport:
    findings: List[ContinuityFinding] = field(default_factory=list)
    chapter_notes: Dict[int, Dict[str, List[str]]] = field(default_factory=dict)
    severity_counts: Dict[str, int] = field(default_factory=lambda: {"high": 0, "medium": 0, "low": 0})
    overall_score: float = 100.0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "overall_score": round(self.overall_score, 1),
            "severity_counts": dict(self.severity_counts),
            "finding_count": len(self.findings),
            "findings": [item.to_dict() for item in self.findings],
            "chapter_notes": {
                f"{chapter:04d}": {
                    "hard_violations": list(notes["hard_violations"]),
                    "soft_suggestions": list(notes["soft_suggestions"]),
                }
                for chapter, notes in sorted(self.chapter_notes.items())
            },
        }

    def top_findings(self, limit: int = 6) -> List[Dict[str, Any]]:
        return [item.to_dict() for item in self.findings[:limit]]


def review_story_continuity(
    request: NovelRequest,
    outline: Outline,
    chapters: Sequence[ChapterDraft],
) -> ContinuityReport:
    del request  # Reserved for future profile-specific rules.

    beat_lookup = {beat.chapter_number: beat for beat in outline.chapter_outline}
    names = [item.name.strip() for item in outline.main_characters if item.name.strip()]
    findings: List[ContinuityFinding] = []

    for chapter in chapters:
        beat = beat_lookup.get(chapter.chapter_number)
        if beat is None:
            continue
        findings.extend(_check_outline_alignment(beat, chapter, names))

    for previous, current in zip(chapters, chapters[1:]):
        previous_beat = beat_lookup.get(previous.chapter_number)
        current_beat = beat_lookup.get(current.chapter_number)
        if previous_beat is None or current_beat is None:
            continue
        findings.extend(_check_hook_handoff(previous_beat, previous, current_beat, current, names))
        findings.extend(_check_progression_repeat(previous, current, names))
        findings.extend(_check_hook_repetition(previous, current, names))

    findings.extend(_check_unresolved_hook_debt(outline, chapters, names))

    deduped = _dedupe_findings(findings)
    deduped.sort(
        key=lambda item: (
            SEVERITY_ORDER.get(item.severity, 99),
            item.chapters[0] if item.chapters else 0,
            item.category,
            item.title,
        )
    )

    chapter_notes = _build_chapter_notes(deduped)
    severity_counts = {
        "high": sum(1 for item in deduped if item.severity == "high"),
        "medium": sum(1 for item in deduped if item.severity == "medium"),
        "low": sum(1 for item in deduped if item.severity == "low"),
    }
    overall_score = max(
        0.0,
        100.0
        - sum(SEVERITY_PENALTIES.get(item.severity, 0.0) for item in deduped),
    )

    return ContinuityReport(
        findings=deduped,
        chapter_notes=chapter_notes,
        severity_counts=severity_counts,
        overall_score=overall_score,
    )


def render_continuity_report(report: ContinuityReport) -> str:
    lines = [
        "# 连续性审查报告",
        "",
        "## 总览",
        f"- 综合得分：{round(report.overall_score, 1)} / 100",
        f"- 高风险问题：{report.severity_counts['high']}",
        f"- 中风险问题：{report.severity_counts['medium']}",
        f"- 低风险提醒：{report.severity_counts['low']}",
        f"- 总发现数：{len(report.findings)}",
        "",
    ]
    if not report.findings:
        lines.extend(
            [
                "## 结论",
                "- 当前未检出明显的跨章节连续性冲突。",
            ]
        )
        return "\n".join(lines).strip()

    lines.extend(["## 发现列表", ""])
    for index, finding in enumerate(report.findings, start=1):
        chapter_label = "、".join(f"第{chapter}章" for chapter in finding.chapters) or "未定位章节"
        severity_label = {"high": "高", "medium": "中", "low": "低"}.get(finding.severity, finding.severity)
        lines.extend(
            [
                f"### {index}. [{severity_label}] {finding.title}",
                f"- 涉及章节：{chapter_label}",
                f"- 类型：{finding.category}",
                f"- 说明：{finding.detail}",
            ]
        )
        if finding.suggestion:
            lines.append(f"- 建议：{finding.suggestion}")
        if finding.evidence:
            lines.append(f"- 证据：{'; '.join(finding.evidence)}")
        lines.append("")
    return "\n".join(lines).strip()


def build_review_checkpoints(report: ContinuityReport, limit: int = 6) -> List[Dict[str, Any]]:
    checkpoints: List[Dict[str, Any]] = [
        {
            "kind": "continuity_summary",
            "score": round(report.overall_score, 1),
            "severity_counts": dict(report.severity_counts),
            "finding_count": len(report.findings),
        }
    ]
    for finding in report.findings[:limit]:
        checkpoints.append(
            {
                "kind": "continuity_finding",
                "severity": finding.severity,
                "chapters": list(finding.chapters),
                "title": finding.title,
                "detail": finding.detail,
                "suggestion": finding.suggestion,
            }
        )
    return checkpoints


def _check_outline_alignment(
    beat: ChapterBeat,
    chapter: ChapterDraft,
    names: Sequence[str],
) -> List[ContinuityFinding]:
    plan_text = " ".join(
        [
            beat.title,
            beat.goal,
            beat.conflict,
            beat.turning_point,
            beat.cliffhanger,
            beat.summary,
        ]
    )
    actual_text = " ".join(
        [
            chapter.title,
            chapter.recap,
            _body_excerpt(chapter.body_markdown),
            chapter.ending_hook,
        ]
    )
    shared = _shared_terms(plan_text, actual_text, names)
    name_terms = {name.strip().lower() for name in names if name.strip()}
    meaningful_shared = {term for term in shared if term not in name_terms}
    similarity = _text_similarity(plan_text, actual_text)
    if meaningful_shared or similarity >= 0.08:
        return []
    return [
        ContinuityFinding(
            severity="medium",
            category="outline_alignment",
            title="章纲与成稿承接偏弱",
            detail=(
                f"第 {chapter.chapter_number} 章的成稿内容和章纲目标/冲突/转折的共享锚点过少，"
                "后续容易出现人物动机和事件推进脱节。"
            ),
            chapters=(chapter.chapter_number,),
            suggestion="重写本章 recap 与前半段，让它明确兑现本章章纲中的目标、阻力和转折。",
            evidence=(
                _summarize_for_evidence(beat.summary or beat.turning_point),
                _summarize_for_evidence(chapter.recap or chapter.ending_hook),
            ),
        )
    ]


def _check_hook_handoff(
    previous_beat: ChapterBeat,
    previous: ChapterDraft,
    current_beat: ChapterBeat,
    current: ChapterDraft,
    names: Sequence[str],
) -> List[ContinuityFinding]:
    previous_hook = previous.ending_hook.strip() or previous_beat.cliffhanger.strip()
    hook_terms = _anchor_terms(previous_hook, names)
    if not hook_terms:
        return []

    current_context = " ".join(
        [
            current.title,
            current.recap,
            current_beat.goal,
            current_beat.conflict,
            _body_excerpt(current.body_markdown),
        ]
    )
    current_terms = _anchor_terms(current_context, names)
    if hook_terms & current_terms:
        return []
    if _text_similarity(previous_hook, current_context) >= 0.08:
        return []

    return [
        ContinuityFinding(
            severity="medium",
            category="hook_handoff",
            title="上一章钩子在下一章承接不足",
            detail=(
                f"第 {previous.chapter_number} 章抛出的章末钩子在第 {current.chapter_number} 章开头几乎没有被接住，"
                "会让读者感觉章节之间像被硬切。"
            ),
            chapters=(previous.chapter_number, current.chapter_number),
            suggestion="让下一章前 1/3 明确回应上一章的悬念、危机或选择，再展开新冲突。",
            evidence=(
                _summarize_for_evidence(previous_hook),
                _summarize_for_evidence(current.recap or current_beat.goal),
            ),
        )
    ]


def _check_progression_repeat(
    previous: ChapterDraft,
    current: ChapterDraft,
    names: Sequence[str],
) -> List[ContinuityFinding]:
    stall_markers = ("还是", "仍旧", "依旧", "继续", "再次", "照旧")
    previous_context = " ".join([previous.title, previous.recap, previous.ending_hook])
    current_context = " ".join([current.title, current.recap, current.ending_hook])
    shared = _shared_terms(previous_context, current_context, names)
    if len(shared) < 2:
        return []

    recap_similarity = _text_similarity(previous.recap, current.recap)
    hook_similarity = _text_similarity(previous.ending_hook, current.ending_hook)
    stalled_repeat = hook_similarity >= 0.55 and any(marker in current_context for marker in stall_markers)
    if not ((recap_similarity >= 0.5 and hook_similarity >= 0.32) or stalled_repeat):
        return []

    return [
        ContinuityFinding(
            severity="medium",
            category="progress_repeat",
            title="相邻章节推进信息重复",
            detail=(
                f"第 {previous.chapter_number} 章和第 {current.chapter_number} 章的 recap / 钩子高度相似，"
                "像是在重复强调同一层进展，没有形成新的局势变化。"
            ),
            chapters=(previous.chapter_number, current.chapter_number),
            suggestion="把后一章的新增损失、收益或新选择写得更具体，不要只换说法重复上一章结果。",
            evidence=(
                _summarize_for_evidence(previous.recap),
                _summarize_for_evidence(current.recap),
            ),
        )
    ]


def _check_hook_repetition(
    previous: ChapterDraft,
    current: ChapterDraft,
    names: Sequence[str],
) -> List[ContinuityFinding]:
    previous_hook = previous.ending_hook.strip()
    current_hook = current.ending_hook.strip()
    if not previous_hook or not current_hook:
        return []
    shared = _shared_terms(previous_hook, current_hook, names)
    if not shared:
        return []
    if _text_similarity(previous_hook, current_hook) < 0.55:
        return []
    return [
        ContinuityFinding(
            severity="low",
            category="hook_repetition",
            title="连续章末钩子过于相似",
            detail=(
                f"第 {previous.chapter_number} 章和第 {current.chapter_number} 章的章末钩子押在几乎同一件事上，"
                "会削弱追更张力。"
            ),
            chapters=(previous.chapter_number, current.chapter_number),
            suggestion="让后一章钩子从“结果未定”升级成“新代价/新倒计时/新身份暴露”。",
            evidence=(
                _summarize_for_evidence(previous_hook),
                _summarize_for_evidence(current_hook),
            ),
        )
    ]


def _check_unresolved_hook_debt(
    outline: Outline,
    chapters: Sequence[ChapterDraft],
    names: Sequence[str],
) -> List[ContinuityFinding]:
    beat_lookup = {beat.chapter_number: beat for beat in outline.chapter_outline}
    findings: List[ContinuityFinding] = []
    for index, chapter in enumerate(chapters[:-1]):
        beat = beat_lookup.get(chapter.chapter_number)
        hook_text = chapter.ending_hook.strip() or (beat.cliffhanger.strip() if beat else "")
        hook_terms = _anchor_terms(hook_text, names)
        if not hook_terms:
            continue

        resolved = False
        for future in chapters[index + 1 : index + 3]:
            future_beat = beat_lookup.get(future.chapter_number)
            future_context = " ".join(
                [
                    future.title,
                    future.recap,
                    future_beat.goal if future_beat else "",
                    future_beat.conflict if future_beat else "",
                    _body_excerpt(future.body_markdown),
                ]
            )
            if hook_terms & _anchor_terms(future_context, names):
                resolved = True
                break
            if _text_similarity(hook_text, future_context) >= 0.08:
                resolved = True
                break

        if resolved:
            continue

        findings.append(
            ContinuityFinding(
                severity="low",
                category="hook_debt",
                title="章末钩子迟迟没有兑现",
                detail=(
                    f"第 {chapter.chapter_number} 章抛出的钩子在后续两章里都没有明显回应，"
                    "长期累积会让读者感到主线债务越积越多。"
                ),
                chapters=(chapter.chapter_number,),
                suggestion="给该钩子安排一次明确回应：兑现、转义、升级或解释为何暂缓。",
                evidence=(_summarize_for_evidence(hook_text),),
            )
        )
    return findings


def _build_chapter_notes(findings: Sequence[ContinuityFinding]) -> Dict[int, Dict[str, List[str]]]:
    notes: Dict[int, Dict[str, List[str]]] = {}
    for finding in findings:
        entry = f"{finding.title}：{finding.detail}"
        target_key = "hard_violations" if finding.severity in {"high", "medium"} else "soft_suggestions"
        for chapter in finding.chapters:
            bucket = notes.setdefault(chapter, {"hard_violations": [], "soft_suggestions": []})
            if entry not in bucket[target_key]:
                bucket[target_key].append(entry)
    return notes


def _dedupe_findings(findings: Iterable[ContinuityFinding]) -> List[ContinuityFinding]:
    deduped: List[ContinuityFinding] = []
    seen: set[Tuple[str, Tuple[int, ...], str, str]] = set()
    for finding in findings:
        key = (finding.category, finding.chapters, finding.title, finding.detail)
        if key in seen:
            continue
        seen.add(key)
        deduped.append(finding)
    return deduped


def _shared_terms(text_a: str, text_b: str, names: Sequence[str]) -> set[str]:
    return _anchor_terms(text_a, names) & _anchor_terms(text_b, names)


def _anchor_terms(text: str, names: Sequence[str]) -> set[str]:
    raw_text = str(text or "")
    terms: set[str] = set()
    for name in names:
        cleaned_name = name.strip()
        if len(cleaned_name) >= 2 and cleaned_name in raw_text:
            terms.add(cleaned_name)

    for token in re.findall(r"[0-9A-Za-z\u4e00-\u9fff]{2,12}", raw_text):
        cleaned = re.sub(r"^第\d+章[:：]?", "", token).strip().lower()
        cleaned = re.sub(r"\d+", "", cleaned)
        if len(cleaned) < 2:
            continue
        if cleaned in LOW_SIGNAL_TERMS:
            continue
        if cleaned.startswith("第") and cleaned.endswith("章"):
            continue
        terms.add(cleaned)
        if len(cleaned) > 6:
            terms.add(cleaned[:4])
            terms.add(cleaned[-4:])
    return terms


def _text_similarity(text_a: str, text_b: str) -> float:
    grams_a = _char_bigrams(text_a)
    grams_b = _char_bigrams(text_b)
    if not grams_a or not grams_b:
        return 0.0
    union = grams_a | grams_b
    if not union:
        return 0.0
    return len(grams_a & grams_b) / len(union)


def _char_bigrams(text: str) -> set[str]:
    normalized = re.sub(r"[^0-9A-Za-z\u4e00-\u9fff]+", "", str(text or "").lower())
    if not normalized:
        return set()
    if len(normalized) == 1:
        return {normalized}
    return {normalized[index : index + 2] for index in range(len(normalized) - 1)}


def _body_excerpt(text: str, limit: int = 260) -> str:
    cleaned = re.sub(r"\s+", " ", str(text or "")).strip()
    if len(cleaned) <= limit:
        return cleaned
    head = cleaned[: limit // 2].rstrip()
    tail = cleaned[-limit // 3 :].lstrip()
    return f"{head} ... {tail}"


def _summarize_for_evidence(text: str, limit: int = 80) -> str:
    cleaned = re.sub(r"\s+", " ", str(text or "")).strip()
    if len(cleaned) <= limit:
        return cleaned
    return cleaned[: limit - 1].rstrip() + "…"
