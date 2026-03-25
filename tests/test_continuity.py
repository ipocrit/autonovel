import unittest

from autonovel.continuity import render_continuity_report, review_story_continuity
from autonovel.models import CharacterProfile, ChapterBeat, ChapterDraft, NovelRequest, Outline


def _build_outline() -> Outline:
    return Outline(
        title="《命簿夜逃》",
        one_liner="一个小吏偷到会写死期的命簿后，被迫在一夜之间自救。",
        selling_points=["命簿预言", "夜逃追杀", "朝局秘密"],
        world_bible=["命簿会提前写下死期", "王府守卫连夜封锁", "朝局有人在改预言"],
        style_rules=["强承接", "强冲突", "章末留钩"],
        main_characters=[
            CharacterProfile(
                name="沈枝",
                role="主角",
                goal="带着命簿活过今夜",
                flaw="太相信自己掌握的信息",
                secret="她的名字也写在命簿上",
                arc="从逃命到反向布局",
            ),
            CharacterProfile(
                name="谢临",
                role="危险盟友",
                goal="借命簿改朝局",
                flaw="太擅长操控别人",
                secret="他早就见过前一任命簿持有者",
                arc="从利用主角到被迫站队",
            ),
        ],
        chapter_outline=[
            ChapterBeat(
                chapter_number=1,
                title="偷簿夜逃",
                goal="沈枝必须偷出命簿",
                conflict="王府守卫封死后门",
                turning_point="命簿最后一页写着她今夜必死",
                cliffhanger="守卫已经摸到后门，她必须带着命簿立刻逃出王府",
                summary="她偷到命簿，却被堵在王府后门。",
            ),
            ChapterBeat(
                chapter_number=2,
                title="闯雨出城",
                goal="沈枝带着命簿逃出王府并找到谢临",
                conflict="谢临未必可信，城门也要在寅时封死",
                turning_point="命簿里提前出现了谢临的名字",
                cliffhanger="她若去见谢临，天亮前就必须做一次站队选择",
                summary="她必须借命簿找到谢临，才能活到天亮。",
            ),
            ChapterBeat(
                chapter_number=3,
                title="预言换局",
                goal="沈枝确认是谁篡改了命簿",
                conflict="她手里只有半本命簿，证据随时会被灭口",
                turning_point="谢临承认自己见过前任持簿者",
                cliffhanger="真正改预言的人已经知道她还活着",
                summary="她开始追查篡改命簿的人。",
            ),
        ],
    )


class ContinuityReviewTests(unittest.TestCase):
    def test_review_detects_hook_handoff_and_outline_drift(self) -> None:
        request = NovelRequest.from_dict({"premise": "命簿预言今夜会死人。", "chapter_count": 3})
        outline = _build_outline()
        chapters = [
            ChapterDraft(
                chapter_number=1,
                title="偷簿夜逃",
                recap="沈枝偷到命簿，却被守卫堵在王府后门。",
                body_markdown="沈枝抱着命簿翻墙，后门外已经有火把亮起。",
                ending_hook="守卫已经摸到后门，她必须带着命簿立刻逃出王府。",
            ),
            ChapterDraft(
                chapter_number=2,
                title="药铺休整",
                recap="沈枝先回药铺歇脚，准备明天再慢慢查账。",
                body_markdown="她把窗户关好，烧水沏茶，只想着先睡一觉。没人提王府，也没人再碰命簿。",
                ending_hook="等她睡醒，也许还能再想办法。",
            ),
            ChapterDraft(
                chapter_number=3,
                title="预言换局",
                recap="她开始追查是谁篡改了命簿。",
                body_markdown="谢临终于承认自己见过前任持簿者。",
                ending_hook="真正改预言的人已经知道她还活着。",
            ),
        ]

        report = review_story_continuity(request, outline, chapters)
        categories = {item.category for item in report.findings}

        self.assertIn("hook_handoff", categories)
        self.assertIn("outline_alignment", categories)
        self.assertGreaterEqual(report.severity_counts["medium"], 2)
        self.assertTrue(report.chapter_notes[2]["hard_violations"])

        rendered = render_continuity_report(report)
        self.assertIn("连续性审查报告", rendered)
        self.assertIn("上一章钩子在下一章承接不足", rendered)

    def test_review_detects_progress_repeat_and_hook_debt(self) -> None:
        request = NovelRequest.from_dict({"premise": "命簿会提前写死期。", "chapter_count": 3})
        outline = _build_outline()
        chapters = [
            ChapterDraft(
                chapter_number=1,
                title="偷簿夜逃",
                recap="她拿到命簿，却发现命簿里写着太子的名字。",
                body_markdown="沈枝冒雨带着命簿翻出王府，心里只剩太子这条线索。",
                ending_hook="天亮前，她必须带着命簿去见太子。",
            ),
            ChapterDraft(
                chapter_number=2,
                title="闯雨出城",
                recap="她还是拿着命簿，不知道该不该去见太子。",
                body_markdown="整章都在重复她手里有命簿、她也许要去见太子，却没有真正推进。",
                ending_hook="天亮前，她仍旧要带着命簿去见太子。",
            ),
            ChapterDraft(
                chapter_number=3,
                title="预言换局",
                recap="她开始追查是谁篡改了命簿。",
                body_markdown="她转去查旧案，前两章关于太子的钩子完全没有被回应。",
                ending_hook="真正改预言的人已经知道她还活着。",
            ),
        ]

        report = review_story_continuity(request, outline, chapters)
        categories = {item.category for item in report.findings}

        self.assertIn("progress_repeat", categories)
        self.assertIn("hook_repetition", categories)
        self.assertIn("hook_debt", categories)
        self.assertLess(report.overall_score, 100.0)


if __name__ == "__main__":
    unittest.main()
