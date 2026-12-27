# Novel Generator · 长篇小说生成器

一个把**大纲、正文、人物状态和历史记忆都保存在项目文件里**的小说生成工具。

它解决的问题是：直接在聊天里让 AI 写长篇，写到后面容易忘人物、忘伏笔、忘已经发生的事；上下文一压缩，前后就对不上。这个项目把记忆落到磁盘上，每次生成新章节前，先从文件里检索相关内容，再把本章大纲、人物状态、世界设定、最近摘要、相关历史记忆和上一章结尾一起喂给模型。

## 核心流程

1. **先生成大纲**：按卷和章生成结构化大纲，每章包含目标、冲突、节拍、出场人物和伏笔。
2. **按大纲生成正文**：可以自由指定任意一章，也可以自动生成下一章；生成时可追加本次要求。
3. **自动记录主要内容**：每章生成后自动提取摘要、关键事件、人物状态变化、世界事实、关系变化、重要物品、未解决线索和时间线，写入 `memory.jsonl`。
4. **长期续写**：后续章节会检索相关记忆，不依赖单次对话上下文；大纲写完后可以基于已有记忆继续扩展后续章节。
5. **导出成稿**：把已生成章节合并成一份 Markdown 书稿。

## 快速开始

不需要安装第三方依赖，Python 3.10+ 即可。默认使用内置 `mock` 模型，先验证完整流程：

```bash
cd novel-generator

# 1. 初始化一本小说
python3 -m novelgen --project ./my-novel init --title "雾港来信" --genre "都市悬疑"

# 2. 生成大纲：1 卷，每卷 20 章
python3 -m novelgen --project ./my-novel outline \
  "一名失忆的调酒师收到十年前自己寄出的信，信里预告了今晚将发生的命案" \
  --volumes 1 --chapters-per-volume 20

# 3. 查看大纲（可直接编辑 outline.json，再重新生成章节）
cat ./my-novel/outline.md

# 4. 生成下一章正文，并自动记录本章记忆
python3 -m novelgen --project ./my-novel chapter

# 5. 指定章节生成，并追加本次要求
python3 -m novelgen --project ./my-novel chapter 2 \
  --instruction "节奏放慢，多写雨夜街道和人物试探，结尾停在电话响起"

# 6. 查看状态 / 导出书稿
python3 -m novelgen --project ./my-novel status
python3 -m novelgen --project ./my-novel export
```

## 质量控制

默认开启质量流水线，不是把大纲丢给模型生成一次就完事：

1. **场景规划**：先把本章拆成因果相连的场景，明确每个场景的目的、行动、转折和出口，并检查人物位置、时间、物品、伤势、已知信息。
2. **正文生成**：按大纲 + 场景计划 + 长期记忆写正文，要求转折有前因、选择和代价，人物不降智，少套话、少模板桥段。
3. **严格审稿**：生成后由审稿提示词逐项打分：情节逻辑、人物一致性、连续性、节奏、对白、文笔、原创性，并列出逻辑硬伤。
4. **自动修订**：平均分低于 `quality.min_score`（默认 8.0）或存在硬伤时，自动按审稿意见重写，最多修订 `quality.max_revisions`（默认 2）轮。
5. **质量报告**：场景计划和每轮审稿结果保存在 `summaries/chapter-XXXX.quality.json`，可以复查为什么改、改了几轮。

大纲生成同样有质量约束：每章必须改变局面，冲突逐步升级，伏笔有埋有收，禁止无理由巧合、降智反派、重复打脸、流水账升级和靠误会拖剧情。

可在 `config.json` 调整：

```json
"quality": {
  "enabled": true,
  "scene_plan": true,
  "min_score": 8.0,
  "max_revisions": 2,
  "save_report": true
}
```

质量流水线会增加模型调用次数（规划 + 正文 + 审稿 + 可能的修订），换来的是逻辑和连续性更稳。想快速草稿时可把 `enabled` 改为 `false`。

## 连接真实模型

支持任何 **OpenAI-compatible** 的 Chat Completions 接口。API Key 只从环境变量读取，不写进项目文件：

```bash
python3 -m novelgen --project ./my-novel config-model \
  --base-url "https://api.openai.com/v1" \
  --model "gpt-4o-mini" \
  --api-key-env "NOVEL_API_KEY"

export NOVEL_API_KEY="你的 API Key"
python3 -m novelgen --project ./my-novel chapter
```

也可以把 `--base-url` 换成本地模型服务（例如 LM Studio、Ollama 的 OpenAI 兼容接口）或其他云端模型的兼容接口。模型本身的内容政策由模型/服务商决定；本项目不额外审查正文，只按项目配置的分级组织提示词。

## 内容分级

初始化时可设置 `--rating`：

- `general`：通用向，避免露骨成人描写。
- `mature`：成熟向，可处理复杂情感、暴力后果和成人主题，避免露骨描写。
- `adult`：成人向，可按大纲描写成年角色之间自愿的亲密关系和成人主题；参与者必须明确为成年人且自愿，不涉及未成年人。

示例：

```bash
python3 -m novelgen --project ./adult-novel init \
  --title "夜色之下" --genre "都市情感" --rating adult
```

## 项目文件结构

```text
my-novel/
├── config.json          # 书名、类型、风格、视角、分级、字数、模型配置
├── outline.json         # 结构化大纲（机器读取的真源，可手动编辑）
├── outline.md           # 人类可读大纲（由 outline.json 生成）
├── story_bible.md       # 核心前提、世界规则、风格与禁忌（长期设定）
├── characters.json      # 人物卡与当前状态（生成后自动合并更新）
├── world.json           # 地点、势力、规则、重要物品
├── memory.jsonl         # 每章一条结构化记忆记录
├── chapters/            # 正文：chapter-0001.md ...
├── summaries/           # 每章摘要：chapter-0001.md ...
└── exports/             # 导出的完整书稿
```

## 常用命令

```bash
# 大纲写完后，基于已有记忆继续规划后续章节
python3 -m novelgen --project ./my-novel extend-outline "第二卷进入港口势力冲突" --chapters 20

# 重新提取某一章的摘要和记忆（手动改过正文后用）
python3 -m novelgen --project ./my-novel record 3

# 预览生成第 5 章时会检索到哪些长期记忆
python3 -m novelgen --project ./my-novel context 5

# 重新生成某一章（覆盖旧正文并更新该章记忆）
python3 -m novelgen --project ./my-novel chapter 3 --overwrite
```

## 记忆机制说明

- `memory.jsonl` 是长期记忆真源：一章一行 JSON，包含摘要、事件、人物变化、世界事实、关系变化、物品、未解决线索和时间线。
- 生成新章时，程序用本章大纲关键词对历史记忆做相关性排序，并强制带上最近几章摘要，避免只记得远处、忘了眼前。
- `characters.json` 会自动合并每章的人物状态变化；`story_bible.md` 和 `world.json` 适合放永远不能忘的硬设定。
- 所有文件都是纯文本/JSON，可以用 Git 版本管理、手动编辑，也可以换模型继续写，不被某个聊天窗口或某家模型绑死。

## 测试

```bash
python3 -m unittest discover -s tests -v
```

## 路线图

- [ ] 向量检索记忆（embedding）与关键词检索混合
- [ ] 人物关系图与伏笔回收检查
- [ ] 章节一致性自检（时间线、人物位置、物品归属）
- [ ] Web 界面：大纲编辑、章节阅读、记忆浏览
- [ ] 导出 EPUB / DOCX
