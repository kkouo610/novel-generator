from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .llm import LLMClient, LLMConfig

DEFAULT_CONFIG: dict[str, Any] = {
    "title": "未命名小说",
    "language": "zh-CN",
    "genre": "",
    "style": "自然、具体、少套话；用行动和细节表现人物。",
    "point_of_view": "第三人称限知",
    # general | mature | adult. This is a project-level creative setting;
    # the connected model/provider may still enforce its own policies.
    "content_rating": "general",
    "chapter_target_chars": 3000,
    "context_budget_chars": 24000,
    "recent_summaries": 5,
    "relevant_memories": 12,
    "quality": {
        "enabled": True,
        "scene_plan": True,
        "min_score": 8.0,
        "max_revisions": 2,
        "save_report": True,
    },
    "llm": {
        "provider": "mock",
        "base_url": "https://api.openai.com/v1",
        "model": "gpt-4o-mini",
        "api_key_env": "NOVEL_API_KEY",
        "temperature": 0.8,
        "timeout": 180,
    },
}

MEMORY_FIELDS = [
    "summary",
    "events",
    "character_updates",
    "world_facts",
    "relationship_changes",
    "items",
    "unresolved_threads",
    "timeline",
]


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def read_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def extract_json(text: str) -> dict[str, Any]:
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        start, end = text.find("{"), text.rfind("}")
        if start < 0 or end <= start:
            raise
        data = json.loads(text[start : end + 1])
    if not isinstance(data, dict):
        raise ValueError("Expected a JSON object from the model")
    return data


def tokens(text: str) -> set[str]:
    text = text.lower()
    words = set(re.findall(r"[a-z0-9_]{2,}", text))
    chinese = re.findall(r"[\u4e00-\u9fff]", text)
    words.update("".join(pair) for pair in zip(chinese, chinese[1:]))
    return words


class NovelProject:
    """A novel stored as plain files so memory survives any chat/model context.

    Layout:
      config.json          creative + model settings
      outline.json         structured volume/chapter outline (source of truth)
      outline.md           human-readable outline regenerated from JSON
      story_bible.md       long-lived premise, rules, style notes
      characters.json      character cards and current states
      world.json           locations, factions, rules, items
      memory.jsonl         one structured record per generated chapter
      chapters/            chapter Markdown files
      summaries/           chapter summary Markdown files
      exports/             merged manuscript exports
    """

    def __init__(self, root: str | Path):
        self.root = Path(root).expanduser().resolve()

    @property
    def config_path(self) -> Path:
        return self.root / "config.json"

    @property
    def outline_path(self) -> Path:
        return self.root / "outline.json"

    @property
    def memory_path(self) -> Path:
        return self.root / "memory.jsonl"

    def exists(self) -> bool:
        return self.config_path.exists()

    def init(self, title: str, *, genre: str = "", content_rating: str = "general") -> None:
        if content_rating not in {"general", "mature", "adult"}:
            raise ValueError("content_rating must be general, mature, or adult")
        self.root.mkdir(parents=True, exist_ok=True)
        for name in ("chapters", "summaries", "exports"):
            (self.root / name).mkdir(exist_ok=True)
        config = json.loads(json.dumps(DEFAULT_CONFIG))
        config.update({"title": title, "genre": genre, "content_rating": content_rating})
        if not self.config_path.exists():
            write_json(self.config_path, config)
        if not self.outline_path.exists():
            write_json(self.outline_path, {"title": title, "premise": "", "themes": [], "volumes": []})
        if not (self.root / "characters.json").exists():
            write_json(self.root / "characters.json", {})
        if not (self.root / "world.json").exists():
            write_json(self.root / "world.json", {"locations": {}, "factions": {}, "rules": [], "items": {}})
        if not (self.root / "story_bible.md").exists():
            (self.root / "story_bible.md").write_text(
                f"# {title} · 故事圣经\n\n## 核心前提\n\n待补充。\n\n## 世界规则\n\n待补充。\n\n## 风格与禁忌\n\n待补充。\n",
                encoding="utf-8",
            )
        if not self.memory_path.exists():
            self.memory_path.write_text("", encoding="utf-8")
        self.render_outline()

    def config(self) -> dict[str, Any]:
        if not self.exists():
            raise FileNotFoundError(f"Novel project not initialized: {self.root}")
        config = json.loads(json.dumps(DEFAULT_CONFIG))
        loaded = read_json(self.config_path, {})
        config.update({k: v for k, v in loaded.items() if k not in {"llm", "quality"}})
        config["llm"] = {**DEFAULT_CONFIG["llm"], **loaded.get("llm", {})}
        config["quality"] = {**DEFAULT_CONFIG["quality"], **loaded.get("quality", {})}
        return config

    def save_config(self, config: dict[str, Any]) -> None:
        write_json(self.config_path, config)

    def llm(self) -> LLMClient:
        return LLMClient(LLMConfig.from_dict(self.config().get("llm")))

    def outline(self) -> dict[str, Any]:
        return read_json(self.outline_path, {"title": "", "premise": "", "themes": [], "volumes": []})

    def save_outline(self, outline: dict[str, Any]) -> None:
        self._normalize_outline(outline)
        write_json(self.outline_path, outline)
        self.render_outline(outline)

    @staticmethod
    def _normalize_outline(outline: dict[str, Any]) -> None:
        number = 1
        for volume in outline.get("volumes", []):
            for chapter in volume.get("chapters", []):
                chapter["number"] = int(chapter.get("number") or number)
                number = chapter["number"] + 1
                chapter.setdefault("title", f"第{chapter['number']}章")
                chapter.setdefault("goal", "")
                chapter.setdefault("conflict", "")
                chapter.setdefault("beats", [])
                chapter.setdefault("characters", [])
                chapter.setdefault("foreshadowing", [])

    def render_outline(self, outline: dict[str, Any] | None = None) -> Path:
        outline = outline or self.outline()
        lines = [f"# {outline.get('title') or self.config().get('title', '未命名小说')} · 大纲", ""]
        if outline.get("premise"):
            lines += ["## 核心前提", "", outline["premise"], ""]
        if outline.get("themes"):
            lines += ["## 主题", "", "、".join(map(str, outline["themes"])), ""]
        for volume in outline.get("volumes", []):
            lines += [f"## {volume.get('title', '未命名卷')}", ""]
            if volume.get("goal"):
                lines += [f"卷目标：{volume['goal']}", ""]
            for chapter in volume.get("chapters", []):
                lines.append(f"### 第{chapter.get('number')}章 {chapter.get('title', '')}")
                if chapter.get("goal"):
                    lines.append(f"- 目标：{chapter['goal']}")
                if chapter.get("conflict"):
                    lines.append(f"- 冲突：{chapter['conflict']}")
                for beat in chapter.get("beats", []):
                    lines.append(f"- 节拍：{beat}")
                if chapter.get("characters"):
                    lines.append(f"- 人物：{'、'.join(map(str, chapter['characters']))}")
                if chapter.get("foreshadowing"):
                    lines.append(f"- 伏笔：{'、'.join(map(str, chapter['foreshadowing']))}")
                lines.append("")
        path = self.root / "outline.md"
        path.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")
        return path

    def chapters(self) -> list[dict[str, Any]]:
        result = []
        for volume in self.outline().get("volumes", []):
            for chapter in volume.get("chapters", []):
                item = dict(chapter)
                item["volume_title"] = volume.get("title", "")
                item["volume_goal"] = volume.get("goal", "")
                result.append(item)
        return sorted(result, key=lambda c: int(c.get("number", 0)))

    def chapter_plan(self, number: int) -> dict[str, Any]:
        for chapter in self.chapters():
            if int(chapter.get("number", 0)) == number:
                return chapter
        raise KeyError(f"Chapter {number} is not in outline.json")

    def chapter_path(self, number: int) -> Path:
        return self.root / "chapters" / f"chapter-{number:04d}.md"

    def generated_numbers(self) -> list[int]:
        numbers = []
        for path in (self.root / "chapters").glob("chapter-*.md"):
            match = re.search(r"chapter-(\d+)\.md$", path.name)
            if match:
                numbers.append(int(match.group(1)))
        return sorted(numbers)

    def next_chapter_number(self) -> int:
        generated = set(self.generated_numbers())
        for chapter in self.chapters():
            number = int(chapter["number"])
            if number not in generated:
                return number
        raise RuntimeError("All outlined chapters are already generated. Extend the outline first.")

    def memories(self) -> list[dict[str, Any]]:
        if not self.memory_path.exists():
            return []
        records = []
        for line in self.memory_path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                records.append(json.loads(line))
        return records

    def relevant_memories(self, query: str, limit: int) -> list[dict[str, Any]]:
        query_tokens = tokens(query)
        scored = []
        for record in self.memories():
            text = json.dumps(record, ensure_ascii=False)
            score = len(query_tokens & tokens(text))
            # Recent chapters matter even when keyword overlap is weak.
            score += int(record.get("chapter", 0)) / 10000
            scored.append((score, record))
        return [record for _, record in sorted(scored, key=lambda x: x[0], reverse=True)[:limit]]

    def _content_instruction(self, config: dict[str, Any]) -> str:
        rating = config.get("content_rating", "general")
        if rating == "adult":
            return (
                "内容分级为成人向：可以按大纲描写成年角色之间自愿的亲密关系和成人主题，"
                "但所有参与者必须明确为成年人且自愿；不要涉及未成年人。"
            )
        if rating == "mature":
            return "内容分级为成熟向：可以处理复杂情感、暴力后果和成人主题，但避免露骨描写。"
        return "内容分级为通用向：避免露骨成人描写。"

    def generate_outline(
        self,
        idea: str,
        *,
        volumes: int = 1,
        chapters_per_volume: int = 10,
        extra: str = "",
    ) -> dict[str, Any]:
        config = self.config()
        system = (
            "OUTLINE_JSON。你是小说策划编辑。只输出合法 JSON，不要 Markdown。"
            "大纲必须可执行且有质量：每章有目标、冲突、至少3个因果相连的节拍、人物和伏笔；"
            "每章都要改变局面（信息、关系、风险、资源或人物认知至少一项发生变化），"
            "冲突逐步升级，伏笔有埋设也有回收计划，人物有欲望、缺陷和成长弧。"
            "禁止套模板：不要无理由的巧合、降智反派、重复打脸、流水账升级、"
            "靠误会拖剧情、每章同一种结尾钩子。不要把结局提前写死在第一卷。"
        )
        user = f"""
请为下面的小说生成结构化大纲。

书名：{config.get('title')}
类型：{config.get('genre') or '未指定'}
语言：{config.get('language')}
视角：{config.get('point_of_view')}
风格：{config.get('style')}
{self._content_instruction(config)}
卷数：{volumes}
每卷章数：{chapters_per_volume}
创意：{idea}
额外要求：{extra or '无'}

JSON 结构：
{{
  "title": "书名",
  "premise": "核心前提",
  "themes": ["主题"],
  "volumes": [
    {{"title": "第一卷", "goal": "卷目标", "chapters": [
      {{"number": 1, "title": "章名", "goal": "本章目标", "conflict": "核心冲突",
        "beats": ["节拍1", "节拍2"], "characters": ["人物"], "foreshadowing": ["伏笔"]}}
    ]}}
  ]
}}
""".strip()
        outline = extract_json(self.llm().complete(system, user, json_mode=True))
        self.save_outline(outline)
        return outline

    def extend_outline(self, instruction: str, *, chapters: int = 10) -> dict[str, Any]:
        outline = self.outline()
        last = max([int(c["number"]) for c in self.chapters()], default=0)
        config = self.config()
        system = "OUTLINE_JSON。你是小说策划编辑。只输出合法 JSON，不要 Markdown。"
        user = f"""
在已有大纲和已生成内容记忆的基础上，继续规划后续 {chapters} 章。
不要改写已有章节，只输出一个新 volume 对象，章号从 {last + 1} 开始连续编号。
{self._content_instruction(config)}
续写要求：{instruction}

已有大纲：{json.dumps(outline, ensure_ascii=False)}
最近记忆：{json.dumps(self.memories()[-5:], ensure_ascii=False)}

输出结构：{{"title":"新卷名","goal":"卷目标","chapters":[{{"number":{last + 1},"title":"章名","goal":"目标","conflict":"冲突","beats":[],"characters":[],"foreshadowing":[]}}]}}
""".strip()
        volume = extract_json(self.llm().complete(system, user, json_mode=True))
        outline.setdefault("volumes", []).append(volume)
        self.save_outline(outline)
        return outline

    def build_context(self, chapter: dict[str, Any], instruction: str = "") -> str:
        config = self.config()
        query = json.dumps(chapter, ensure_ascii=False) + instruction
        recent = self.memories()[-int(config.get("recent_summaries", 5)) :]
        relevant = self.relevant_memories(query, int(config.get("relevant_memories", 12)))
        # De-duplicate while preserving relevant-first order.
        seen: set[int] = set()
        memories = []
        for record in relevant + recent:
            number = int(record.get("chapter", -1))
            if number not in seen:
                seen.add(number)
                memories.append(record)
        memories.sort(key=lambda r: int(r.get("chapter", 0)))

        bible = ""
        bible_path = self.root / "story_bible.md"
        if bible_path.exists():
            bible = bible_path.read_text(encoding="utf-8")
        characters = read_json(self.root / "characters.json", {})
        world = read_json(self.root / "world.json", {})
        previous_text = ""
        previous_number = int(chapter["number"]) - 1
        previous_path = self.chapter_path(previous_number)
        if previous_path.exists():
            previous_text = previous_path.read_text(encoding="utf-8")[-2500:]

        sections = [
            ("故事圣经", bible),
            ("人物当前状态", json.dumps(characters, ensure_ascii=False, indent=2)),
            ("世界设定", json.dumps(world, ensure_ascii=False, indent=2)),
            ("本章大纲", json.dumps(chapter, ensure_ascii=False, indent=2)),
            ("相关历史记忆与最近章节摘要", json.dumps(memories, ensure_ascii=False, indent=2)),
            ("上一章结尾", previous_text),
        ]
        budget = int(config.get("context_budget_chars", 24000))
        output: list[str] = []
        used = 0
        for title, body in sections:
            if not body.strip():
                continue
            block = f"\n## {title}\n{body.strip()}\n"
            if used + len(block) > budget:
                remaining = budget - used
                if remaining > 500:
                    output.append(block[:remaining] + "\n[上下文已按预算截断]\n")
                break
            output.append(block)
            used += len(block)
        return "".join(output).strip()

    def plan_scenes(self, plan: dict[str, Any], context: str, instruction: str = "") -> dict[str, Any]:
        system = (
            "SCENE_PLAN_JSON。你是小说结构编辑。只输出合法 JSON。"
            "把本章拆成因果相连的场景：每个场景必须有目的、行动、转折和出口钩子；"
            "检查人物位置、时间、物品、伤势、已知信息是否与历史记忆一致；"
            "避免重复场景功能和无代价的巧合。"
        )
        user = f"""
本章大纲：{json.dumps(plan, ensure_ascii=False)}
本次要求：{instruction or '无'}
长期记忆与设定：
{context}

输出：{{"chapter_question":"本章核心问题","scenes":[{{"purpose":"场景目的","location":"地点","characters":[],"action":"关键行动","turn":"局面变化","exit_hook":"场景出口"}}],"continuity_checks":["连续性检查"],"avoid":["本章不要犯的错误"]}}
""".strip()
        return extract_json(self.llm().complete(system, user, json_mode=True))

    def critique_chapter(
        self, plan: dict[str, Any], context: str, body: str
    ) -> dict[str, Any]:
        system = (
            "QUALITY_JSON。你是严格的小说审稿编辑。只输出合法 JSON，不要客套。"
            "逐项检查：情节因果是否成立、人物动机与言行是否一致、是否违背历史记忆、"
            "时间地点物品是否连续、节奏是否拖沓或跳跃、对白是否像真人且有潜台词、"
            "文笔是否具体而非套话堆砌、是否只是模板化桥段。发现硬伤必须列入 critical_issues。"
        )
        user = f"""
本章大纲：{json.dumps(plan, ensure_ascii=False)}
长期记忆与设定：
{context}

正文：
{body}

按 0-10 分评分并输出：
{{"scores":{{"plot_logic":0,"character_consistency":0,"continuity":0,"pacing":0,"dialogue":0,"prose":0,"originality":0}},
"critical_issues":["逻辑硬伤/连续性错误"],"issues":["一般问题"],"strengths":["保留的优点"],
"revision_instructions":["具体到段落或场景的修改指令"]}}
""".strip()
        report = extract_json(self.llm().complete(system, user, json_mode=True))
        scores = report.get("scores", {})
        values = [float(v) for v in scores.values() if isinstance(v, (int, float))]
        report["average_score"] = round(sum(values) / len(values), 2) if values else 0
        report.setdefault("critical_issues", [])
        report.setdefault("issues", [])
        report.setdefault("revision_instructions", [])
        return report

    def revise_chapter(
        self,
        plan: dict[str, Any],
        context: str,
        body: str,
        report: dict[str, Any],
        instruction: str = "",
    ) -> str:
        config = self.config()
        system = (
            "你是长篇小说作者，正在按审稿意见重写本章。只输出修订后的完整正文。"
            "必须修复全部 critical_issues 和 revision_instructions；保留 strengths；"
            "不要用解释代替场景，不要新增与大纲和历史记忆冲突的设定；"
            "删掉套话、重复心理描写和模板化桥段，让每次转折都有前因和代价。"
            + self._content_instruction(config)
        )
        user = f"""
本章大纲：{json.dumps(plan, ensure_ascii=False)}
本次要求：{instruction or '无'}
长期记忆与设定：
{context}

审稿报告：{json.dumps(report, ensure_ascii=False)}

待修订正文：
{body}
""".strip()
        return self.llm().complete(system, user).strip()

    def generate_chapter(
        self,
        number: int | None = None,
        *,
        instruction: str = "",
        overwrite: bool = False,
        record: bool = True,
    ) -> Path:
        config = self.config()
        number = number or self.next_chapter_number()
        plan = self.chapter_plan(number)
        path = self.chapter_path(number)
        if path.exists() and not overwrite:
            raise FileExistsError(f"Chapter already exists: {path}. Use --overwrite to regenerate.")
        context = self.build_context(plan, instruction)
        quality = config.get("quality", {})
        scene_plan: dict[str, Any] = {}
        if quality.get("enabled", True) and quality.get("scene_plan", True):
            scene_plan = self.plan_scenes(plan, context, instruction)
        system = (
            "你是长篇小说作者。严格按本章大纲和场景计划推进，不提前完成后续章节的事件；"
            "人物言行必须符合人物状态和历史记忆；不要复述大纲，不要解释创作过程。"
            "质量要求：每个转折都要有前因、选择和代价；人物动机清楚且不降智；"
            "用具体场景、动作、感官细节和有潜台词的对话推进，少用空泛形容词和套话；"
            "句式长短有变化，避免重复句式、模板化桥段、无理由巧合和流水账；"
            "结尾保留自然的悬念或情绪落点，不要每章都用同一种钩子。"
            + self._content_instruction(config)
        )
        user = f"""
请生成第 {number} 章《{plan.get('title', '')}》正文。
目标字数约 {config.get('chapter_target_chars', 3000)} 字。
语言：{config.get('language')}；视角：{config.get('point_of_view')}；风格：{config.get('style')}
本次额外要求：{instruction or '无'}
场景计划：{json.dumps(scene_plan, ensure_ascii=False) if scene_plan else '无'}

以下是从项目文件检索出的长期记忆，不受单次对话上下文限制：
{context}

只输出正文，不要输出章号说明、摘要或创作分析。
""".strip()
        body = self.llm().complete(system, user).strip()

        reports: list[dict[str, Any]] = []
        if quality.get("enabled", True):
            min_score = float(quality.get("min_score", 8.0))
            max_revisions = int(quality.get("max_revisions", 2))
            for _ in range(max_revisions + 1):
                report = self.critique_chapter(plan, context, body)
                reports.append(report)
                if not report.get("critical_issues") and report.get("average_score", 0) >= min_score:
                    break
                if len(reports) > max_revisions:
                    break
                body = self.revise_chapter(plan, context, body, report, instruction)
            if quality.get("save_report", True):
                report_path = self.root / "summaries" / f"chapter-{number:04d}.quality.json"
                report_path.parent.mkdir(parents=True, exist_ok=True)
                write_json(
                    report_path,
                    {"chapter": number, "scene_plan": scene_plan, "reports": reports},
                )
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"# 第{number}章 {plan.get('title', '')}\n\n{body}\n", encoding="utf-8")
        if record:
            self.record_chapter(number, body=body)
        return path

    def record_chapter(self, number: int, *, body: str | None = None) -> dict[str, Any]:
        plan = self.chapter_plan(number)
        if body is None:
            text = self.chapter_path(number).read_text(encoding="utf-8")
            body = re.sub(r"^#.*?\n", "", text, count=1).strip()
        system = (
            "MEMORY_JSON。你是小说连续性编辑。只输出合法 JSON。"
            "从正文中提取以后续写必须记住的事实，不要编造正文没有发生的事。"
        )
        user = f"""
章节大纲：{json.dumps(plan, ensure_ascii=False)}
正文：{body}

输出 JSON：
{{
  "summary": "200字以内摘要",
  "events": ["已发生的关键事件"],
  "character_updates": {{"人物名": "状态/伤势/位置/目标变化"}},
  "world_facts": ["新确认的世界事实"],
  "relationship_changes": ["关系变化"],
  "items": ["重要物品及归属变化"],
  "unresolved_threads": ["未解决悬念或承诺"],
  "timeline": ["时间点或时间推进"]
}}
""".strip()
        try:
            extracted = extract_json(self.llm().complete(system, user, json_mode=True))
        except Exception:
            paragraphs = [p.strip() for p in body.split("\n\n") if p.strip()]
            extracted = {
                "summary": (paragraphs[0] if paragraphs else "")[:300],
                "events": [],
                "character_updates": {},
                "world_facts": [],
                "relationship_changes": [],
                "items": [],
                "unresolved_threads": [],
                "timeline": [],
            }
        record = {
            "chapter": number,
            "title": plan.get("title", ""),
            "recorded_at": now_iso(),
            **{field: extracted.get(field, {} if field == "character_updates" else "" if field == "summary" else []) for field in MEMORY_FIELDS},
        }
        records = [r for r in self.memories() if int(r.get("chapter", -1)) != number]
        records.append(record)
        records.sort(key=lambda r: int(r.get("chapter", 0)))
        self.memory_path.write_text(
            "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in records),
            encoding="utf-8",
        )
        summary_path = self.root / "summaries" / f"chapter-{number:04d}.md"
        summary_path.parent.mkdir(parents=True, exist_ok=True)
        summary_path.write_text(
            f"# 第{number}章 {plan.get('title', '')} · 摘要\n\n{record['summary']}\n\n"
            f"## 关键事件\n" + "".join(f"- {x}\n" for x in record["events"]) +
            f"\n## 未解决线索\n" + "".join(f"- {x}\n" for x in record["unresolved_threads"]),
            encoding="utf-8",
        )
        self._merge_character_updates(record.get("character_updates", {}))
        return record

    def _merge_character_updates(self, updates: dict[str, Any]) -> None:
        if not updates:
            return
        path = self.root / "characters.json"
        characters = read_json(path, {})
        for name, update in updates.items():
            entry = characters.setdefault(name, {"name": name, "profile": "", "current_state": ""})
            if isinstance(update, dict):
                entry.update(update)
            else:
                entry["current_state"] = str(update)
            entry["updated_at"] = now_iso()
        write_json(path, characters)

    def status(self) -> dict[str, Any]:
        planned = [int(c["number"]) for c in self.chapters()]
        generated = self.generated_numbers()
        return {
            "root": str(self.root),
            "title": self.config().get("title"),
            "planned_chapters": len(planned),
            "generated_chapters": generated,
            "memory_records": len(self.memories()),
            "next_chapter": next((n for n in planned if n not in generated), None),
        }

    def export(self, output: str | Path | None = None) -> Path:
        config = self.config()
        output_path = Path(output) if output else self.root / "exports" / "manuscript.md"
        if not output_path.is_absolute():
            output_path = self.root / output_path
        parts = [f"# {config.get('title', '未命名小说')}\n"]
        for number in self.generated_numbers():
            parts.append(self.chapter_path(number).read_text(encoding="utf-8").strip())
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text("\n\n".join(parts) + "\n", encoding="utf-8")
        return output_path
