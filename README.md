# 自动写小说

这是一个可直接本地运行的最小可用版本，用来把一个小说 idea 自动扩展成：

- 可执行的大纲 `outline.json` / `outline.md`
- 每章细化大纲 `chapter-01-outline.json` / `chapter-01-outline.md`
- 分章节草稿 `chapter-01.md` ...
- 合并后的整稿 `novel.md`
- 带章节目录的 Word 文档 `word/novel.docx`
- 可视化本地 GUI，用浏览器直接填写参数、查看日志和预览结果

当前版本先解决“自动写小说”这一段，暂时不绑定漫画分镜、配音和视频生产链路。

## 适合现在这台机器的部署方式

当前目录里没有现成应用，也没有 Docker / Node / n8n 运行时，所以这里采用了低依赖方案：

- `Python 3.9+`
- `OpenAI Responses API`
- `python-docx`

这样能最快把链路搭起来，而且更容易后续接到 n8n、定时任务或 Web API。

## 目录结构

- `autonovel/` 核心代码
- `examples/spec.example.json` 示例输入
- `outputs/` 运行后自动生成

## 1. 准备环境变量

复制一份环境变量并填入 API Key：

```bash
cp .env.example .env
```

说明：

- 默认模型是 `mimo-v2-flash`，更适合你当前这套小米 MiMo 接入。
- 如果你想追求质量，可以改成 `gpt-5.4`。
- CLI 和 GUI 都会自动读取项目根目录下的 `.env`。
- 如果你接的是 OpenAI 兼容供应商，可以额外设置 `OPENAI_BASE_URL` 和 `OPENAI_WIRE_API`。
- `OPENAI_WIRE_API=responses` 适合 OpenAI 官方 Responses API；`OPENAI_WIRE_API=chat` 适合兼容 `chat/completions` 的提供方。
- OpenAI 官方文档目前推荐新项目优先使用 Responses API；结构化输出在 Responses 里通过 `text.format` 配置 `json_schema`。

参考：

- [Responses API](https://platform.openai.com/docs/api-reference/responses/create?api-mode=responses)
- [迁移到 Responses API](https://developers.openai.com/api/docs/guides/migrate-to-responses)
- [模型总览](https://developers.openai.com/api/docs/models)

## 2. 启动 GUI

推荐直接用本地 Web GUI：

```bash
python3 -m autonovel.webapp
```

或：

```bash
autonovel-web
```

默认会启动在 [http://127.0.0.1:8765](http://127.0.0.1:8765)。

如果你想要一键启动：

```bash
./start_autonovel.sh
```

在 macOS 里也可以直接双击：

- [start_autonovel.command](/Users/shurunsheng/work/2.codex/8.全自动小说/start_autonovel.command)

如果你只想在本地起服务、不自动打开浏览器：

```bash
python3 -m autonovel.webapp --no-browser
```

GUI 里支持：

- 先选小说类型，再随机生成一套合理、自洽的立项灵感包
- 模型、API Key、项目接管和运行模式集中放在单独的“系统设置”模块
- 模型支持下拉切换，也可以手动输入任意自定义模型名
- 每次随机灵感都会自动保存到默认 `outputs/idea-packs/`
- 可直接选择之前生成到一半的项目文件夹，自动识别已完成章节并在原目录里续写
- 项目目录支持直接弹出文件夹选择器；导入后可选“续写现有项目”或“先备份旧稿再从第 1 章重写”
- 章节生成会自动压低明显的 AI 套话和空泛表达，必要时按需做一轮润色
- 每次运行都会额外导出 `webnovel-writer` 风格的设定集、卷节拍表、追读力状态与轻量索引库
- 直接编辑 premise、题材、风格、章节规模
- 载入示例 JSON
- 导入你自己的 spec JSON
- `dry-run` 离线检查
- 文本框会按内容长度自动扩展，长文本不再被截断
- 实时看生成日志、总纲概览、细纲进度和正文流预览
- 大纲区会按章节列出可点击目录；点某一章就能看对应细分大纲
- 运行中一旦总纲、章节细纲或章节正文落盘，就会立刻刷新到结果区

## 3. 命令行运行

最简单的方式：

```bash
python3 -m autonovel write --spec-file examples/spec.example.json
```

也可以直接命令行传参：

```bash
python3 -m autonovel write \
  --premise "一个小城刑警发现凶案现场会提前出现在网文评论区。" \
  --genre "都市悬疑" \
  --setting "当代沿海小城" \
  --hook "评论区像在提前剧透现实命案" \
  --chapters 6 \
  --chars-per-chapter 1800 \
  --must-include "前三章内出现一次强反转" \
  --must-include "每章结尾保留悬念"
```

首次离线自检可以先跑：

```bash
python3 -m autonovel write --spec-file examples/spec.example.json --dry-run
```

如果你要在原项目目录里断点续写：

```bash
python3 -m autonovel write --resume-dir outputs/之前的项目目录 --chapters 20
```

只要把 `--chapters` 改成目标总章节数即可。程序会自动读取该目录下的 `request.json`、`outline.json` 和已有章节文件，识别当前已经写到哪一章，再从下一章继续写。

## 4. 输出结果

运行成功后会在 `outputs/时间戳-题材/` 下生成：

- `request.json` 原始需求
- `outline.json` / `outline.md` 大纲
- `设定集/` 目录，包含创意约束、世界观、主角卡、反派设计、金手指设计、复合题材逻辑
- `大纲/` 目录，包含总纲、卷节拍表、爽点规划
- `.webnovel/` 目录，包含 `state.json`、`preferences.json`、`project_memory.json` 和 `index.db`
- `chapter-01.json` / `chapter-01.md` 分章草稿
- `chapter-01-outline.json` / `chapter-01-outline.md` 每章细化大纲
- `novel.md` 合并稿
- `word/novel.docx` Word 整稿，单独放在 `word/` 子文件夹，正文只保留标题、目录和正文
- `manifest.json` 运行摘要

首次打开 `word/novel.docx` 时，如果 Word 还没自动刷新目录，可以右键目录后选择“更新域”。

## 5. 验证

运行单元测试：

```bash
python3 -m unittest discover -s tests -v
```

启动 GUI 服务：

```bash
python3 -m autonovel.webapp --no-browser
```

## 6. 下一步怎么扩展

这个版本已经适合继续往下接：

- 接 `n8n` 定时批量跑题材
- 接 Web API / 管理后台
- 增加角色卡、分镜脚本、AI 漫剧 prompt 产出
- 增加多版本标题、简介、封面文案 A/B 测试

如果要继续做“自动转 AI 漫剧”，建议下一阶段直接在这个基础上加：

1. 小说转场景拆分
2. 角色一致性提示词生成
3. 镜头脚本和配音台词导出
4. 对接图生视频 / 文生视频平台
