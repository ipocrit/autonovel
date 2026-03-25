from __future__ import annotations

import random
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Tuple

from autonovel.config import load_runtime_env
from autonovel.openai_client import build_client_from_env


DEFAULT_NOVEL_TYPE = "都市悬疑"

NOVEL_TYPE_OPTIONS: List[Dict[str, str]] = [
    {"value": "都市悬疑", "label": "都市悬疑", "description": "现实城市、异常线索、步步反转。"},
    {"value": "规则怪谈", "label": "规则怪谈", "description": "规则先于解释，代价先于胜利。"},
    {"value": "现代言情", "label": "现代言情", "description": "情感拉扯、关系成长、现实压力。"},
    {"value": "古言权谋", "label": "古言权谋", "description": "家族格局、朝堂博弈、步步为营。"},
    {"value": "玄幻升级", "label": "玄幻升级", "description": "成长跃迁、势力对撞、爽点密集。"},
    {"value": "修仙玄幻", "label": "修仙玄幻", "description": "境界提升、机缘代价、宗门争锋。"},
    {"value": "科幻末世", "label": "科幻末世", "description": "危机世界、规则重构、生存抉择。"},
    {"value": "无限流", "label": "无限流", "description": "副本推进、规则破解、团队博弈。"},
    {"value": "惊悚悬疑", "label": "惊悚悬疑", "description": "封闭空间、心理压迫、真相剥离。"},
    {"value": "职场商战", "label": "职场商战", "description": "利益博弈、组织关系、反杀翻盘。"},
    {"value": "都市爽文", "label": "都市爽文", "description": "强反馈成长、持续反杀、爽点密集。"},
]

_TYPE_BRIEFS = {item["value"]: item["description"] for item in NOVEL_TYPE_OPTIONS}

IDEA_PACK_SCHEMA: Dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "novel_type": {"type": "string", "minLength": 1},
        "genre": {"type": "string", "minLength": 1},
        "premise": {"type": "string", "minLength": 20},
        "setting": {"type": "string", "minLength": 20},
        "core_hook": {"type": "string", "minLength": 10},
        "target_reader": {"type": "string", "minLength": 5},
        "tone": {"type": "string", "minLength": 5},
        "writing_style": {"type": "string", "minLength": 5},
        "must_include": {
            "type": "array",
            "minItems": 3,
            "items": {"type": "string", "minLength": 3},
        },
        "avoid": {
            "type": "array",
            "minItems": 3,
            "items": {"type": "string", "minLength": 3},
        },
    },
    "required": [
        "novel_type",
        "genre",
        "premise",
        "setting",
        "core_hook",
        "target_reader",
        "tone",
        "writing_style",
        "must_include",
        "avoid",
    ],
}


@dataclass
class IdeaPackOptions:
    novel_type: str
    model: str | None = None
    api_key: str | None = None
    dotenv_path: Path | None = Path(".env")


def build_idea_pack_prompt(novel_type: str, nonce: str) -> str:
    type_brief = _TYPE_BRIEFS.get(novel_type, "请围绕该类型产出完整且自洽的设定。")
    return f"""请为“自动写小说 GUI”随机生成一套可以直接拿去写作的创意立项卡。

目标小说类型：{novel_type}
类型气质参考：{type_brief}
随机扰动标记：{nonce}

要求：
1. 这不是大纲，只生成“立项信息”，要求内部因果清楚、设定自洽、可直接扩写。
2. `premise` 要明确主角是谁、遇到什么异常/冲突、为什么值得追更。
3. `setting` 要交代世界背景与关键规则，不能只堆名词。
4. `core_hook` 必须具体，最好包含一个清晰代价或反噬机制。
5. `genre` 可以在类型基础上加 1-2 个细分标签，但不要偏离所选类型。
6. `target_reader`、`tone`、`writing_style` 要贴近中文网文语境，表达简练。
7. `must_include` 和 `avoid` 都要实用，能直接指导后续写作。
8. 避免使用“短视频公司内容审核员”“能听见小说角色心声”这套现成示例设定。
9. 只输出满足 JSON Schema 的结果，不要输出任何额外解释。"""


def generate_idea_pack(options: IdeaPackOptions) -> Tuple[Dict[str, Any], str]:
    runtime_env = load_runtime_env(options.dotenv_path)
    if options.api_key:
        runtime_env["OPENAI_API_KEY"] = options.api_key.strip()

    model = (options.model or runtime_env.get("AUTONOVEL_MODEL") or "mimo-v2-flash").strip()
    novel_type = options.novel_type.strip() or DEFAULT_NOVEL_TYPE
    nonce = uuid.uuid4().hex[:10]

    api_key = runtime_env.get("OPENAI_API_KEY", "").strip()
    if api_key:
        try:
            client = build_client_from_env(runtime_env)
            payload = client.generate_json(
                model=model,
                instructions="你是资深中文网文策划编辑，擅长随机产出逻辑严密、卖点清晰的小说立项卡。",
                prompt=build_idea_pack_prompt(novel_type, nonce),
                schema_name="novel_idea_pack",
                schema=IDEA_PACK_SCHEMA,
                max_output_tokens=2200,
            )
            return normalize_idea_pack(payload, novel_type), "model"
        except Exception:
            pass

    return fallback_idea_pack(novel_type), "fallback"


def normalize_idea_pack(data: Dict[str, Any], selected_type: str) -> Dict[str, Any]:
    return {
        "novel_type": str(data.get("novel_type", selected_type)).strip() or selected_type,
        "genre": str(data.get("genre", selected_type)).strip() or selected_type,
        "premise": str(data.get("premise", "")).strip(),
        "setting": str(data.get("setting", "")).strip(),
        "core_hook": str(data.get("core_hook", "")).strip(),
        "target_reader": str(data.get("target_reader", "18-35 岁网文读者")).strip() or "18-35 岁网文读者",
        "tone": str(data.get("tone", "强冲突、强节奏、强悬念")).strip() or "强冲突、强节奏、强悬念",
        "writing_style": str(data.get("writing_style", "中文网文风格，镜头感强，对话利落")).strip() or "中文网文风格，镜头感强，对话利落",
        "must_include": _normalize_lines(data.get("must_include"), min_items=3),
        "avoid": _normalize_lines(data.get("avoid"), min_items=3),
    }


def _normalize_lines(value: Any, min_items: int) -> List[str]:
    if isinstance(value, list):
        items = [str(item).strip() for item in value if str(item).strip()]
    elif isinstance(value, str):
        items = [line.strip() for line in value.splitlines() if line.strip()]
    else:
        items = []
    if len(items) >= min_items:
        return items
    return items + ["补充一个可执行的写作要求"] * (min_items - len(items))


def fallback_idea_pack(novel_type: str) -> Dict[str, Any]:
    generator = _FALLBACK_BUILDERS.get(novel_type, _build_urban_mystery_pack)
    seed = random.Random(f"{novel_type}-{time.time_ns()}")
    return generator(seed, novel_type)


def _pick(seed: random.Random, items: List[str]) -> str:
    return seed.choice(items)


def _pick_many(seed: random.Random, items: List[str], count: int) -> List[str]:
    if len(items) <= count:
        return list(items)
    return seed.sample(items, count)


def _build_urban_mystery_pack(seed: random.Random, novel_type: str) -> Dict[str, Any]:
    roles = ["旧城改造项目资料员", "夜班急诊分诊护士", "本地交通台值班编辑", "老城区物业巡楼员"]
    anomalies = [
        "每次案发前，监控截图都会先出现在主角手机相册里",
        "失踪者会在主角常用的地图软件里留下未来定位",
        "一桩桩悬案会通过匿名语音提前播报凶手的下一步",
    ]
    settings = [
        "连日暴雨的沿海小城，旧城区即将整体拆迁，地方关系盘根错节",
        "旅游旺季前夕的山海县城，表面热闹，底层利益链条却开始失控",
        "外来资本涌入的工业新城，旧案、拆迁和土地纠纷互相咬合",
    ]
    costs = [
        "主角每验证一次线索，现实里就会有一段关键记忆被改写",
        "主角每提前阻止一次案件，就会被系统性地推向新的嫌疑中心",
        "越接近真相，线索来源就越会牵连主角身边最信任的人",
    ]
    role = _pick(seed, roles)
    anomaly = _pick(seed, anomalies)
    setting = _pick(seed, settings)
    cost = _pick(seed, costs)
    return {
        "novel_type": novel_type,
        "genre": "都市悬疑 / 社会派 / 高概念",
        "premise": f"一名{role}意外发现，{anomaly}，他原本只想自保，却被迫卷进一串越查越危险的连环案件里。",
        "setting": f"{setting}。城市每一个人都彼此认识、彼此遮掩，主角得到的异常线索看似能提前破局，实则不断把他推向更深的地方网络与旧案核心。{cost}。",
        "core_hook": f"{anomaly}，而且主角每次依赖这份“提前剧透”自救，都必须支付现实代价：{cost}",
        "target_reader": "18-35 岁喜欢高概念悬疑、社会派案件和连续反转的读者",
        "tone": "现实压迫感强、悬念密集、冷峻克制",
        "writing_style": "中文网文节奏，场景推进快，对话利落，章节尾钩子强",
        "must_include": _pick_many(seed, [
            "前三章内必须出现一次线索兑现并反咬主角的强反转",
            "主角和一个立场复杂的调查搭档形成危险同盟",
            "案件真相必须和城市利益结构挂钩，而不只是单纯变态作案",
            "每章结尾都要留下新的时间压力或嫌疑转移",
        ], 3),
        "avoid": _pick_many(seed, [
            "只靠旁白解释设定",
            "为了反转强行降智",
            "凶手动机空泛只有“心理扭曲”",
            "主角一路开挂没有代价",
        ], 3),
    }


def _build_romance_pack(seed: random.Random, novel_type: str) -> Dict[str, Any]:
    roles = ["品牌公关总监", "婚礼纪录片导演", "独立珠宝设计师", "城市更新项目建筑师"]
    counterpart = ["冷静克制的并购律师", "嘴硬心软的急诊医生", "有旧债缠身的投资人", "外表强势的科技公司创始人"]
    conflict = [
        "两人必须绑定完成一项时间极紧、失败就会双双失去核心资源的项目",
        "一段被故意掩埋的旧关系突然被媒体翻出来，逼得他们不得不联手应对",
        "双方家庭和事业站在对立面，任何靠近都会直接影响现实利益",
    ]
    settings = [
        "高压快节奏的一线城市，情感选择会立刻反映到工作和名声上",
        "表面体面的都市中产圈层，私下每一步都在交换资源与筹码",
        "创意行业和资本市场交叉的环境里，亲密与利用往往只差一步",
    ]
    role = _pick(seed, roles)
    other = _pick(seed, counterpart)
    return {
        "novel_type": novel_type,
        "genre": "现代言情 / 都市成长 / 强强拉扯",
        "premise": f"一名{role}在事业最关键的窗口期，被迫和一位{other}深度绑定合作。两人最开始只是互相利用，却在共同拆解危机的过程中，把彼此最不愿暴露的软肋也一起撕开。",
        "setting": f"{_pick(seed, settings)}。主角与对方都并非恋爱脑，而是在现实压力、旧创伤和事业赌注中逐渐确认关系，因此每一步靠近都伴随着现实代价。{_pick(seed, conflict)}。",
        "core_hook": f"这不是简单甜宠，而是“关系推进 = 风险升级”：{_pick(seed, conflict)}。",
        "target_reader": "20-35 岁喜欢成人感情拉扯、强强博弈和现实成长线的读者",
        "tone": "暧昧张力足、现实压力强、情感推进克制但上头",
        "writing_style": "都市言情网文风格，情绪张力明确，细节有电影感，对话带刺",
        "must_include": _pick_many(seed, [
            "男女主必须在合作中完成一次真正的互救",
            "中段要出现一次“看似决裂、实则保护”的情感反转",
            "双方各自的事业线都必须成立，不能只给恋爱让路",
            "亲密关系推进必须伴随新的现实代价",
        ], 3),
        "avoid": _pick_many(seed, [
            "无意义误会拖剧情",
            "男主全能解决一切",
            "女主只靠被爱成长",
            "配角全员工具人",
        ], 3),
    }


def _build_power_pack(seed: random.Random, novel_type: str) -> Dict[str, Any]:
    identities = ["被流放边城的罪臣之女", "藏锋多年的宗室旁支", "被迫入京和亲的异族公主", "手握密档的中宫女官"]
    conflicts = [
        "她必须借一桩震动朝野的冤案重新进入权力中心",
        "一场储位之争把她推到几个阵营都不敢完全信任的位置",
        "她掌握的秘密足以救下一族，也足以毁掉整个朝局平衡",
    ]
    return {
        "novel_type": novel_type,
        "genre": "古言权谋 / 朝堂博弈 / 强女主",
        "premise": f"一名{_pick(seed, identities)}原本只想在夹缝里活下去，却因{_pick(seed, conflicts)}，被迫亲手参与一盘牵动朝堂与家族生死的大局。",
        "setting": "架空王朝处在新旧权力交替的临界点，朝堂、边军、世家和后宫势力彼此牵制。主角想赢，不只是靠聪明，更要懂得何时示弱、何时借刀、何时舍弃局部利益换整盘生机。",
        "core_hook": "主角每向前一步，都必须先决定“救谁、弃谁、骗谁”，而她所有的布局最终都会回到一笔无法绕开的血亲旧账上。",
        "target_reader": "喜欢强女主、朝堂智斗和层层反制的古言读者",
        "tone": "冷峻、克制、压迫感强，反制节奏清晰",
        "writing_style": "古言连载风格，局势推进明确，伏笔回收密集，情感线服务于权谋线",
        "must_include": _pick_many(seed, [
            "前三章内必须出现一次真正改变主角处境的朝堂交锋",
            "主角至少要有一位亦敌亦友的危险同盟",
            "反派不能只靠恶，必须有现实立场和自洽逻辑",
            "中后段要出现一次牺牲局部利益换取全盘翻身的关键决断",
        ], 3),
        "avoid": _pick_many(seed, [
            "靠降智推动权谋",
            "所有人都围着主角转",
            "情节只靠毒药陷害重复循环",
            "朝堂规则空心化没有代价",
        ], 3),
    }


def _build_upgrade_pack(seed: random.Random, novel_type: str) -> Dict[str, Any]:
    identities = ["外门吊车尾弟子", "被逐出家族的废脉少主", "看守禁地的无名杂役", "边陲小宗门里最不起眼的炼器学徒"]
    systems = [
        "每次越阶胜利都要拿寿元和记忆做交换",
        "主角能复制敌人的杀招，但副作用会逐渐污染自身道基",
        "主角体内封着一份远古传承，可每解开一层就会被更多势力追杀",
    ]
    return {
        "novel_type": novel_type,
        "genre": "玄幻升级 / 宗门争锋 / 高压成长",
        "premise": f"一个{_pick(seed, identities)}偶然拿到能改命的机会，却发现真正让他脱胎换骨的并不是外挂本身，而是{_pick(seed, systems)}。",
        "setting": "宗门、王朝、禁地和上古遗迹并存的玄幻世界里，实力跃迁意味着资源、身份和仇家同步升级。主角的成长路线必须建立在规则、代价与势力碰撞之上，而不是单纯签到捡宝。",
        "core_hook": "主角越强，付出的代价越不能逆。每一次升级都像在提前透支自己的人生，所以“爽点”必须和“危机感”绑在一起。",
        "target_reader": "喜欢升级爽感、宗门对撞和资源争夺逻辑的玄幻读者",
        "tone": "热血、压迫、反杀感强，危机和爽点并行",
        "writing_style": "网文升级流风格，升级节点明确，战斗与资源线并进",
        "must_include": _pick_many(seed, [
            "第一卷就要建立清晰的升级代价",
            "主角必须在一次失败后完成真正的策略反杀",
            "宗门与外部势力都要有明确资源逻辑",
            "关键外挂必须既是机会也是祸根",
        ], 3),
        "avoid": _pick_many(seed, [
            "无成本连续升级",
            "反派只会送经验",
            "战力体系随意崩坏",
            "资源争夺没有前因后果",
        ], 3),
    }


def _build_scifi_pack(seed: random.Random, novel_type: str) -> Dict[str, Any]:
    threats = ["城市级供氧系统开始被未知算法劫持", "避难区外的无人矿场突然恢复广播", "所有幸存者的记忆档案在一夜之间被改写了一部分"]
    identities = ["底层维修工程师", "边境补给队领航员", "记忆修复师", "失业军工程序员"]
    return {
        "novel_type": novel_type,
        "genre": "科幻末世 / 生存博弈 / 高概念",
        "premise": f"在资源极端稀缺的近未来废土里，一名{_pick(seed, identities)}发现{_pick(seed, threats)}，而这场危机的源头竟然精准指向主角曾经参与过的一项旧工程。",
        "setting": "人类社会收缩成多个彼此封锁的生存节点，能源、记忆和数据比食物更稀缺。看起来最理性的制度其实在不断牺牲边缘人口，主角每次拯救局部，都可能让更大的系统失衡。",
        "core_hook": "主角不仅要解决外部生存危机，还要面对一个更残酷的问题：如果真相会摧毁现存秩序，他究竟该不该把它公之于众？",
        "target_reader": "喜欢末世危机、系统设定和高概念反转的读者",
        "tone": "冷硬、压迫、危机持续升级",
        "writing_style": "科幻网文表达，设定清晰但不堆术语，用任务和选择推动信息释放",
        "must_include": _pick_many(seed, [
            "核心世界规则必须可验证而非纯概念化",
            "主角的专业能力要真正参与破局",
            "中段必须出现一次“救一个群体就会害另一个群体”的抉择",
            "敌对系统要有看似合理的生存逻辑",
        ], 3),
        "avoid": _pick_many(seed, [
            "只靠术语堆砌科技感",
            "危机无边界地持续放大",
            "主角随手黑进一切",
            "末世里人人都像背景板",
        ], 3),
    }


def _build_infinite_pack(seed: random.Random, novel_type: str) -> Dict[str, Any]:
    identities = ["原本只想辞职回老家的游戏文案", "背着家里债务的夜班保安", "准备退役的刑警顾问", "精神状态濒临失控的翻译员"]
    worlds = ["一座会吞掉通关者名字的海上旅馆", "只有完成角色扮演才能活下来的旧时代戏院", "所有规则都写在儿童绘本里的疗养院副本"]
    return {
        "novel_type": novel_type,
        "genre": "无限流 / 规则怪谈 / 团队博弈",
        "premise": f"一名{_pick(seed, identities)}被拉入无限副本后发现，真正可怕的不只是副本死亡率，而是每通关一次，现实身份都会被系统篡改一部分。第一站，就是{_pick(seed, worlds)}。",
        "setting": "副本并非单纯恐怖片拼盘，而是一套会持续篡改玩家现实锚点的系统。玩家之间既需要合作通关，又必须争夺有限的“身份稳定值”，这让团队关系天然紧绷。",
        "core_hook": "主角最强的不是金手指，而是他能从被篡改的细节里反推出规则漏洞；但每次利用漏洞，都可能让自己先一步从现实世界里“被删除”。",
        "target_reader": "喜欢规则怪谈、烧脑副本和团队关系张力的读者",
        "tone": "紧绷、诡异、推理感强",
        "writing_style": "副本推进明确，线索投放精准，规则和情绪双线驱动",
        "must_include": _pick_many(seed, [
            "第一副本必须在前两章建立清晰规则和第一次违规代价",
            "团队成员不能脸谱化，至少一人既是助力也是潜在威胁",
            "通关方式要靠推理和决断，不靠系统直接提示",
            "现实线必须和副本线互相影响",
        ], 3),
        "avoid": _pick_many(seed, [
            "规则说了等于没说",
            "靠巧合解副本",
            "队友只是等主角带飞",
            "副本和现实完全割裂",
        ], 3),
    }


def _build_horror_pack(seed: random.Random, novel_type: str) -> Dict[str, Any]:
    places = ["山间停运疗养院", "封闭式国际学校旧校区", "暴雪封路的高速服务区", "只能进不能出的直播基地"]
    identities = ["被迫回乡处理遗产的纪录片剪辑师", "专门写灵异谣言的自媒体编辑", "心理评估机构的实习咨询师", "因为失眠而主动参加封闭实验的普通白领"]
    return {
        "novel_type": novel_type,
        "genre": "惊悚悬疑 / 心理惊悚 / 封闭空间",
        "premise": f"一名{_pick(seed, identities)}进入{_pick(seed, places)}后发现，这里最可怕的不是鬼怪，而是所有人都像提前拿到了一份关于他会崩溃的剧本，并在按步骤推动它发生。",
        "setting": "故事发生在封闭空间内，离开的方法不是单纯逃跑，而是必须先辨认真相与幻觉的边界。空间本身携带旧事件残留，每一个异常都与主角过去压住不谈的一段经历互相勾连。",
        "core_hook": "外部恐怖不断逼近，但真正的倒计时是主角的判断能力：每错认一次现实，整个空间就会把错误变成新的规则。",
        "target_reader": "喜欢高压氛围、心理惊悚和封闭空间推理的读者",
        "tone": "阴冷、压迫、不断失真的不安感",
        "writing_style": "镜头感强，感官细节密集，悬念靠误差和回收推动",
        "must_include": _pick_many(seed, [
            "前三章内必须建立一个可被反复验证的恐怖规则",
            "至少一次“你以为逃出去了其实还在局内”的反转",
            "恐怖来源必须和主角过去的选择挂钩",
            "最终真相要兼顾心理逻辑和现实逻辑",
        ], 3),
        "avoid": _pick_many(seed, [
            "纯 jump scare 代替叙事",
            "一切都是梦",
            "只用疯癫解释一切",
            "结局回收不了前文规则",
        ], 3),
    }


def _build_shuangwen_pack(seed: random.Random, novel_type: str) -> Dict[str, Any]:
    identities = ["被裁项目经理", "背债返乡的便利店店长", "在直播行业底层打杂的场控", "长期被打压的地产渠道经理"]
    systems = [
        "主角每天能结算一次“命运反馈”，把现实挫败兑换成人脉、资源或体质强化",
        "主角能够看到所有人对自己的“轻视值”和“依赖值”，并借此精准反杀",
        "主角每次帮别人翻盘，都会抽取对方一项最强优势暂时为己所用",
    ]
    costs = [
        "每次跃迁都会同步招来更高层级的敌意和围堵",
        "主角越高调，过去最想摆脱的家庭与旧账就越会被重新拉回来",
        "系统给出的捷径都带隐藏代价，走得越快，反噬越狠",
    ]
    return {
        "novel_type": novel_type,
        "genre": "都市爽文 / 系统成长 / 反杀翻盘",
        "premise": f"一个{_pick(seed, identities)}在被现实彻底压到谷底时，突然获得一种能把失意局面反向结算成收益的能力，而真正改变他命运的，不只是能力本身，更是{_pick(seed, systems)}。",
        "setting": f"故事发生在阶层流动明显、资源高度集中化的一线城市。主角从最底层的受气位开始，一步步打穿行业规则、人情债和旧关系网。爽点必须建立在现实反馈之上，而不是单纯天降好运。{_pick(seed, costs)}。",
        "core_hook": f"主角每赢一次，都会立刻踩进更高一层的局里；能力带来反杀机会，也会同步放大代价：{_pick(seed, costs)}。",
        "target_reader": "喜欢现实翻盘、系统反馈、打脸反杀和持续追更爽感的读者",
        "tone": "高反馈、强压迫、翻盘感直接，爽点和危机并行",
        "writing_style": "中文爽文节奏，章节推进快，反馈明确，结尾保留更大的升级欲望",
        "must_include": _pick_many(seed, [
            "前三章内必须出现一次强反馈的现实反杀",
            "主角每次获利都要带来新的更高层级压力",
            "至少有一个曾经轻视主角的人后续被迫依赖主角",
            "资源、身份、关系三条收益线里至少两条要持续增长",
        ], 3),
        "avoid": _pick_many(seed, [
            "无成本持续碾压",
            "所有反派都脸谱化只会送经验",
            "爽点只有嘴炮没有现实收益",
            "系统规则模糊，想怎么赢就怎么赢",
        ], 3),
    }


def _build_business_pack(seed: random.Random, novel_type: str) -> Dict[str, Any]:
    identities = ["刚被降职的区域负责人", "从甲方离职去创业的产品经理", "被挤出核心部门的数据策略师", "接手家族烂摊子的二代继承人"]
    crises = ["一项足以改写市场格局的收购案突然出现致命漏洞", "公司内部数据泄露把几条利益线全部暴露到台面上", "主角负责的关键项目被设计成背锅局，所有证据都在逼他出局"]
    return {
        "novel_type": novel_type,
        "genre": "职场商战 / 组织博弈 / 反杀成长",
        "premise": f"一名{_pick(seed, identities)}原本只想保住自己最后的筹码，却因为{_pick(seed, crises)}，被迫卷进一场牵动公司、资本和个人前途的多线博弈。",
        "setting": "故事发生在强绩效、高流动的商业环境里，真正决定胜负的不是一句热血宣言，而是谁掌握数据、谁能读懂组织关系、谁敢在正确的时机让渡局部利益。每一次翻盘都必须付出现实成本。",
        "core_hook": "主角越接近真相，越会发现自己过去赖以自保的那套规则，本身就是别人给他布好的笼子；想赢，必须先亲手拆掉自己的舒适区。",
        "target_reader": "喜欢职场压力、商业博弈和现实翻盘感的读者",
        "tone": "克制、锋利、节奏快，利益冲突始终在线",
        "writing_style": "现实向网文写法，场景短促，信息密度高，冲突靠选择和后果推动",
        "must_include": _pick_many(seed, [
            "前期就要建立清晰的组织关系图和利益链",
            "主角至少输一次，且失败必须有真实代价",
            "盟友关系必须可变，不能铁板一块",
            "翻盘要靠信息差、执行力和时机，而不是天降贵人",
        ], 3),
        "avoid": _pick_many(seed, [
            "办公室斗嘴代替商战",
            "对手全员愚蠢",
            "只靠主角嘴炮翻盘",
            "商业动作没有现金流和权力逻辑",
        ], 3),
    }


_FALLBACK_BUILDERS = {
    "都市悬疑": _build_urban_mystery_pack,
    "规则怪谈": _build_horror_pack,
    "现代言情": _build_romance_pack,
    "古言权谋": _build_power_pack,
    "玄幻升级": _build_upgrade_pack,
    "修仙玄幻": _build_upgrade_pack,
    "科幻末世": _build_scifi_pack,
    "无限流": _build_infinite_pack,
    "惊悚悬疑": _build_horror_pack,
    "职场商战": _build_business_pack,
    "都市爽文": _build_shuangwen_pack,
}
