import unittest

from autonovel.generator import OpenAIStoryGenerator
from autonovel.models import ChapterBeat, CharacterProfile, NovelRequest, Outline
from autonovel.story_state import build_initial_story_state


class _StubOutlineClient:
    def __init__(self, payload):
        self.payload = payload

    def generate_json(self, **kwargs):
        return self.payload


class _SequentialClient:
    def __init__(self, payloads):
        self.payloads = list(payloads)
        self.calls = 0

    def generate_json(self, **kwargs):
        payload = self.payloads[self.calls]
        self.calls += 1
        return payload


class GeneratorSanitizationTests(unittest.TestCase):
    @staticmethod
    def _build_outline(beat: ChapterBeat) -> Outline:
        return Outline(
            title="测试",
            one_liner="测试",
            selling_points=["a", "b", "c"],
            world_bible=["a", "b", "c"],
            style_rules=["a", "b", "c"],
            main_characters=[
                CharacterProfile(
                    name="沈墨",
                    role="主角",
                    goal="活下来",
                    flaw="容易相信旧线索",
                    secret="身上藏着旧案证据",
                    arc="从自保到反制",
                ),
                CharacterProfile(
                    name="裴照",
                    role="危险盟友",
                    goal="借账册翻盘",
                    flaw="控制欲过强",
                    secret="和账册来源有关",
                    arc="从利用到共担",
                ),
            ],
            chapter_outline=[beat],
        )

    def test_generate_outline_fills_missing_summary_and_required_fields(self) -> None:
        request = NovelRequest.from_dict(
            {
                "premise": "庶女拿到古卷后发现预言会吞噬记忆。",
                "genre": "古言权谋",
                "chapter_count": 2,
            }
        )
        generator = OpenAIStoryGenerator(
            client=_StubOutlineClient(
                {
                    "title": "《窥天》",
                    "one_liner": "庶女以遗忘换预言。",
                    "selling_points": ["代价系预言", "朝堂博弈", "强反转"],
                    "world_bible": ["架空王朝", "古卷可预知未来", "预言可能被篡改"],
                    "style_rules": ["节奏快", "反转强", "人物动机自洽"],
                    "main_characters": [
                        {
                            "name": "沈知微",
                            "role": "主角",
                            "goal": "活下来",
                            "flaw": "过度相信直觉",
                            "secret": "与古卷来源有关",
                            "arc": "从求生到布局",
                        }
                    ],
                    "chapter_outline": [
                        {
                            "chapter_number": 1,
                            "title": "入宫",
                            "goal": "进入局中",
                            "conflict": "贵妃试探",
                            "turning_point": "预言首次成真",
                            "cliffhanger": "她发现预言反咬自己",
                        }
                    ],
                }
            ),
            model="stub",
        )

        outline = generator.generate_outline(request)

        self.assertIsInstance(outline, Outline)
        self.assertEqual(len(outline.chapter_outline), 2)
        self.assertTrue(outline.chapter_outline[0].summary)
        self.assertGreaterEqual(len(outline.main_characters), 2)

    def test_generate_chapter_fills_missing_fields(self) -> None:
        beat = ChapterBeat(
            chapter_number=1,
            title="入局",
            goal="推进主线",
            conflict="冲突升级",
            turning_point="局势反转",
            cliffhanger="新的危机出现",
            summary="本章完成一次关键试探。",
        )
        generator = OpenAIStoryGenerator(
            client=_StubOutlineClient(
                {
                    "chapter_number": 1,
                    "recap": "无（首章）",
                    "body_markdown": "",
                    "ending_hook": "暂无（待续）",
                }
            ),
            model="stub",
        )

        chapter = generator.generate_chapter(
            request=NovelRequest.from_dict({"premise": "测试章节"}),
            outline=self._build_outline(beat),
            beat=beat,
            previous_chapters=[],
        )

        self.assertEqual(chapter.title, "入局")
        self.assertEqual(chapter.recap, beat.summary)
        self.assertEqual(chapter.ending_hook, beat.cliffhanger)
        self.assertTrue(chapter.body_markdown)

    def test_generate_chapter_detail_fills_missing_fields(self) -> None:
        beat = ChapterBeat(
            chapter_number=1,
            title="入局",
            goal="推进主线",
            conflict="冲突升级",
            turning_point="局势反转",
            cliffhanger="新的危机出现",
            summary="本章完成一次关键试探。",
        )
        generator = OpenAIStoryGenerator(
            client=_StubOutlineClient(
                {
                    "chapter_number": 1,
                    "scene_outline": ["主角先试探局面"],
                }
            ),
            model="stub",
        )

        detailed = generator.generate_chapter_detail(
            request=NovelRequest.from_dict({"premise": "测试章节", "core_hook": "账册会改写现实"}),
            outline=self._build_outline(beat),
            beat=beat,
            previous_chapters=[],
        )

        self.assertEqual(detailed.chapter_number, 1)
        self.assertTrue(detailed.opening_anchor)
        self.assertGreaterEqual(len(detailed.continuity_must_keep), 2)
        self.assertGreaterEqual(len(detailed.scene_outline), 4)
        self.assertGreaterEqual(len(detailed.state_targets), 2)
        self.assertTrue(detailed.ending_hook_execution)

    def test_generate_chapter_polishes_aiish_output_when_flagged(self) -> None:
        beat = ChapterBeat(
            chapter_number=1,
            title="入局",
            goal="推进主线",
            conflict="冲突升级",
            turning_point="局势反转",
            cliffhanger="新的危机出现",
            summary="本章完成一次关键试探。",
        )
        client = _SequentialClient(
            [
                {
                    "chapter_number": 1,
                    "title": "入局",
                    "recap": "她知道危险越来越近。",
                    "body_markdown": (
                        "她知道事情不对。就在这时，空气仿佛凝固了。"
                        "没有时间犹豫了，寒意从脊背窜起。别无选择的她只能往前走。"
                        "她知道自己已经没有退路，只能继续赌下去。"
                    ),
                    "ending_hook": "她知道更大的危险要来了。",
                },
                {
                    "chapter_number": 1,
                    "title": "入局",
                    "recap": "她先稳住局面，但真正的试探才刚开始。",
                    "body_markdown": (
                        "门还没关严，院里已经有人踩上石阶。她把袖口往里一收，先把桌上的账册扣住，"
                        "再偏头听了一下脚步声。来人没敲门，说明不是报信，是来拿她一个措手不及。"
                        "\n\n"
                        "她没有急着起身，只把茶盏往桌边推了半寸。瓷底摩过木面的轻响不大，却足够提醒门外的人："
                        "屋里有人，而且正等着。"
                    ),
                    "ending_hook": "门外的人终于伸手推门，她先听见的却不是脚步，而是一声压得很低的笑。",
                },
            ]
        )
        generator = OpenAIStoryGenerator(client=client, model="stub")

        chapter = generator.generate_chapter(
            request=NovelRequest.from_dict({"premise": "测试章节"}),
            outline=self._build_outline(beat),
            beat=beat,
            previous_chapters=[],
        )

        self.assertEqual(client.calls, 2)
        self.assertNotIn("空气仿佛凝固", chapter.body_markdown)
        self.assertIn("石阶", chapter.body_markdown)
        self.assertIn("真正的试探", chapter.recap)

    def test_generate_chapter_skips_polish_for_clean_output(self) -> None:
        beat = ChapterBeat(
            chapter_number=1,
            title="入局",
            goal="推进主线",
            conflict="冲突升级",
            turning_point="局势反转",
            cliffhanger="新的危机出现",
            summary="本章完成一次关键试探。",
        )
        client = _SequentialClient(
            [
                {
                    "chapter_number": 1,
                    "title": "入局",
                    "recap": "她先稳住局面。",
                    "body_markdown": (
                        "门外的脚步停在第三块砖上，她听出来了，是熟人。"
                        "她没有立刻出声，只把灯芯拨亮一点，让窗纸上的影子更清楚。"
                        "\n\n"
                        "来人果然先沉不住气，在外面咳了一声。她这才抬眼，慢慢把账册翻到夹着红签的那页。"
                    ),
                    "ending_hook": "她刚把那页翻开，门外的人就报出了一个不该在这里出现的名字。",
                }
            ]
        )
        generator = OpenAIStoryGenerator(client=client, model="stub")

        chapter = generator.generate_chapter(
            request=NovelRequest.from_dict({"premise": "测试章节"}),
            outline=self._build_outline(beat),
            beat=beat,
            previous_chapters=[],
        )

        self.assertEqual(client.calls, 1)
        self.assertIn("第三块砖", chapter.body_markdown)

    def test_generate_chapter_polishes_long_output_with_soft_markers(self) -> None:
        beat = ChapterBeat(
            chapter_number=1,
            title="入局",
            goal="推进主线",
            conflict="冲突升级",
            turning_point="局势反转",
            cliffhanger="新的危机出现",
            summary="本章完成一次关键试探。",
        )
        client = _SequentialClient(
            [
                {
                    "chapter_number": 1,
                    "title": "入局",
                    "recap": "无",
                    "body_markdown": (
                        "沈墨回到住处，把湿透的外袍搭在门后。屋里只点了一盏豆灯，光线昏黄，连账册边角的毛刺都照得发亮。"
                        "他坐下后没有马上翻开封皮，只把掌心按在封面上，像是在确认这东西还在不在。"
                        "\n\n"
                        "字迹似乎比白天更深一些，纸面也仿佛比先前更冷。他盯着那行名字看了半晌，心里把西市、盐栈、府衙三处人脉全过了一遍，"
                        "却仍想不出谁会先一步知道明天要死的人是谁。"
                        "\n\n"
                        "窗外有人牵马经过，铜铃响了两下。他抬头看了一眼，又把视线压回纸上。名字还在，墨痕没有散，像是在等他开口。"
                        "\n\n"
                        "他索性把桌边摊开的旧票据拖到手边，一张张比对日期和印记，想看这本账册会不会跟盐栈那批旧账有牵连。"
                        "可翻了三五页，纸上除了年份和仓号，什么都没多出来，反倒衬得那行新字越发刺眼。"
                    ),
                    "ending_hook": "无",
                },
                {
                    "chapter_number": 1,
                    "title": "入局",
                    "recap": "沈墨先稳住心神，开始按人和地查这行名字的来路。",
                    "body_markdown": (
                        "沈墨回到住处，先把湿外袍挂到门后，再把账册平平摆在桌上。豆灯不亮，他索性把灯芯挑高半寸，"
                        "让纸页上的纤维都显出来。\n\n"
                        "那行名字压在纸面上，黑得发沉。他没有急着去碰，只先把白天跑过的三处地方在心里排开：西市、盐栈、府衙。"
                        "若真有人提前知道明日死讯，消息总得从人嘴里漏出来，不会凭空落到纸上。\n\n"
                        "窗外恰好有匹马经过，铜铃一晃。他偏头听了一耳朵，又把目光收回账册。这东西不催他，可也没给他退路。"
                    ),
                    "ending_hook": "门外蹄声刚远，院墙那头忽然有人低低叫了一声他的名字。",
                },
            ]
        )
        generator = OpenAIStoryGenerator(client=client, model="stub")

        chapter = generator.generate_chapter(
            request=NovelRequest.from_dict({"premise": "测试章节"}),
            outline=self._build_outline(beat),
            beat=beat,
            previous_chapters=[],
        )

        self.assertEqual(client.calls, 2)
        self.assertNotIn("似乎", chapter.body_markdown)
        self.assertNotIn("仿佛", chapter.body_markdown)
        self.assertEqual(
            chapter.recap,
            "沈墨先稳住心神，开始按人和地查这行名字的来路。",
        )

    def test_generate_chapter_repairs_conflicting_story_state(self) -> None:
        beat = ChapterBeat(
            chapter_number=2,
            title="夜渡河港",
            goal="带着玉瓶逃出河港",
            conflict="追兵逼近，药力也快耗尽",
            turning_point="沈墨被迫临阵突破到炼气五层",
            cliffhanger="玉瓶只剩两滴药液，天亮前必须找到新的落脚点",
            summary="沈墨硬着头皮渡河，状态和资源都被逼到极限。",
        )
        client = _SequentialClient(
            [
                {
                    "chapter_number": 2,
                    "title": "夜渡河港",
                    "recap": "沈墨带着玉瓶冲出河港。",
                    "body_markdown": "沈墨一路冲到河港，手里还是那只玉瓶，嘴上却说玉瓶里还剩五滴药液。",
                    "ending_hook": "天亮前，他必须带着玉瓶继续逃。",
                },
                {
                    "chapter_number": 2,
                    "character_updates": [
                        {
                            "name": "沈墨",
                            "cultivation_level": "炼气五层",
                            "cultivation_change": "",
                            "status": ["灵力紊乱"],
                            "location": "河港",
                            "relationship_updates": [],
                            "inventory_updates": [
                                {
                                    "owner": "沈墨",
                                    "item_name": "玉瓶",
                                    "quantity_text": "五滴药液",
                                    "quantity_value": 5,
                                    "action": "unchanged",
                                    "note": "",
                                }
                            ],
                            "notes": [],
                        }
                    ],
                    "shared_item_updates": [],
                    "new_facts": [],
                    "resolved_threads": [],
                    "open_threads": ["天亮前继续逃亡"],
                },
                {
                    "chapter_number": 2,
                    "title": "夜渡河港",
                    "recap": "沈墨在河港临阵破境，靠着仅剩两滴药液硬撑过追兵。",
                    "body_markdown": (
                        "追兵逼到码头时，沈墨被逼得退到系缆桩边，掌心那只玉瓶已经被捏得发滑。"
                        "他先咬碎一滴药液压住翻涌的气血，又在对方逼近时硬把余下药力导入经脉，"
                        "任由灵力在骨节间生生冲开一道关隘。那股灼痛几乎把他整条手臂都烧麻了，"
                        "可也正是这一瞬，让他从炼气三层硬生生撞进了炼气五层。"
                        "\n\n"
                        "等他翻过栈桥回头再看，玉瓶里的药液已经只剩两滴，在月光下晃出极细的一线冷光。"
                        "他知道这点余量顶多够再救一次命，若在天亮前找不到新的落脚点，这次破境换来的就不是生机，而是下一轮追杀。"
                    ),
                    "ending_hook": "玉瓶只剩两滴药液，天亮前必须找到新的落脚点。",
                },
                {
                    "chapter_number": 2,
                    "character_updates": [
                        {
                            "name": "沈墨",
                            "cultivation_level": "炼气五层",
                            "cultivation_change": "临阵突破到炼气五层",
                            "status": ["灵力紊乱"],
                            "location": "河港",
                            "relationship_updates": [],
                            "inventory_updates": [
                                {
                                    "owner": "沈墨",
                                    "item_name": "玉瓶",
                                    "quantity_text": "两滴药液",
                                    "quantity_value": 2,
                                    "action": "consume",
                                    "note": "逃亡中连用三滴药液，只剩两滴。",
                                }
                            ],
                            "notes": ["临阵突破后经脉尚未稳定"],
                        }
                    ],
                    "shared_item_updates": [],
                    "new_facts": ["沈墨已突破到炼气五层"],
                    "resolved_threads": [],
                    "open_threads": ["玉瓶只剩两滴药液"],
                },
            ]
        )
        generator = OpenAIStoryGenerator(client=client, model="stub")
        outline = self._build_outline(beat)
        request = NovelRequest.from_dict({"premise": "测试章节", "genre": "玄幻升级"})
        story_state = build_initial_story_state(request, outline)
        story_state["characters"]["沈墨"]["cultivation_level"] = "炼气三层"
        story_state["characters"]["沈墨"]["inventory"]["玉瓶"] = {
            "item_name": "玉瓶",
            "owner": "沈墨",
            "quantity_text": "五滴药液",
            "quantity_value": 5,
            "action": "set",
            "note": "上一章确认",
            "updated_at": 1,
        }
        story_state["shared_items"]["玉瓶"] = dict(story_state["characters"]["沈墨"]["inventory"]["玉瓶"])
        generator.load_story_state(story_state)

        chapter = generator.generate_chapter(
            request=request,
            outline=outline,
            beat=beat,
            previous_chapters=[],
        )

        self.assertEqual(client.calls, 4)
        self.assertIn("只剩两滴", chapter.body_markdown)
        exported_state = generator.export_story_state()
        self.assertEqual(exported_state["characters"]["沈墨"]["cultivation_level"], "炼气五层")
        self.assertEqual(
            exported_state["characters"]["沈墨"]["inventory"]["玉瓶"]["quantity_value"],
            2,
        )
        self.assertEqual(
            exported_state["shared_items"]["玉瓶"]["quantity_value"],
            2,
        )


if __name__ == "__main__":
    unittest.main()
