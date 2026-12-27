from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from dataclasses import dataclass


@dataclass
class LLMConfig:
    provider: str = "mock"
    base_url: str = "https://api.openai.com/v1"
    model: str = "gpt-4o-mini"
    api_key_env: str = "NOVEL_API_KEY"
    temperature: float = 0.8
    timeout: int = 180

    @classmethod
    def from_dict(cls, data: dict | None) -> "LLMConfig":
        data = data or {}
        return cls(
            provider=data.get("provider", "mock"),
            base_url=data.get("base_url", "https://api.openai.com/v1").rstrip("/"),
            model=data.get("model", "gpt-4o-mini"),
            api_key_env=data.get("api_key_env", "NOVEL_API_KEY"),
            temperature=float(data.get("temperature", 0.8)),
            timeout=int(data.get("timeout", 180)),
        )


class LLMClient:
    """Small OpenAI-compatible chat client plus an offline mock provider.

    The mock provider is deliberately simple: it lets users test the whole
    outline -> chapter -> memory pipeline before connecting a real model.
    """

    def __init__(self, config: LLMConfig):
        self.config = config

    def complete(self, system: str, user: str, *, json_mode: bool = False) -> str:
        if self.config.provider == "mock":
            return self._mock(system, user, json_mode=json_mode)
        if self.config.provider != "openai-compatible":
            raise ValueError(f"Unsupported provider: {self.config.provider}")
        return self._openai_compatible(system, user, json_mode=json_mode)

    def _openai_compatible(self, system: str, user: str, *, json_mode: bool) -> str:
        api_key = os.environ.get(self.config.api_key_env, "").strip()
        if not api_key:
            raise RuntimeError(
                f"Missing API key. Set environment variable {self.config.api_key_env}."
            )
        payload: dict = {
            "model": self.config.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "temperature": self.config.temperature,
        }
        if json_mode:
            payload["response_format"] = {"type": "json_object"}
        request = urllib.request.Request(
            f"{self.config.base_url}/chat/completions",
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.config.timeout) as response:
                data = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")[:1000]
            raise RuntimeError(f"LLM API HTTP {exc.code}: {detail}") from exc
        try:
            return data["choices"][0]["message"]["content"].strip()
        except (KeyError, IndexError, TypeError) as exc:
            raise RuntimeError(f"Unexpected LLM API response: {data!r:.1000}") from exc

    @staticmethod
    def _mock(system: str, user: str, *, json_mode: bool) -> str:
        if json_mode and "OUTLINE_JSON" in system:
            return json.dumps(
                {
                    "title": "未命名小说",
                    "premise": "主角被卷入一场改变命运的事件。",
                    "themes": ["成长", "选择"],
                    "volumes": [
                        {
                            "title": "第一卷",
                            "goal": "建立世界与主要冲突",
                            "chapters": [
                                {
                                    "number": 1,
                                    "title": "开端",
                                    "goal": "主角登场并遭遇异常事件",
                                    "conflict": "日常被打破",
                                    "beats": ["日常场景", "异常出现", "主角作出选择"],
                                    "characters": ["主角"],
                                    "foreshadowing": ["神秘信物"],
                                },
                                {
                                    "number": 2,
                                    "title": "追寻",
                                    "goal": "主角开始调查真相",
                                    "conflict": "线索指向危险人物",
                                    "beats": ["调查", "遭遇阻碍", "获得新线索"],
                                    "characters": ["主角"],
                                    "foreshadowing": [],
                                },
                            ],
                        }
                    ],
                },
                ensure_ascii=False,
            )
        if json_mode and "QUALITY_JSON" in system:
            return json.dumps(
                {
                    "scores": {
                        "plot_logic": 9,
                        "character_consistency": 9,
                        "continuity": 9,
                        "pacing": 8,
                        "dialogue": 8,
                        "prose": 8,
                        "originality": 8,
                    },
                    "critical_issues": [],
                    "issues": [],
                    "strengths": ["mock 测试稿结构完整"],
                    "revision_instructions": [],
                },
                ensure_ascii=False,
            )
        if json_mode and "SCENE_PLAN_JSON" in system:
            return json.dumps(
                {
                    "chapter_question": "主角是否敢推开那扇门？",
                    "scenes": [
                        {
                            "purpose": "建立异常与压力",
                            "location": "门前",
                            "characters": ["主角"],
                            "action": "主角发现异常并作出选择",
                            "turn": "退路被切断",
                            "exit_hook": "门后传来响动",
                        }
                    ],
                    "continuity_checks": ["信物仍在主角手中"],
                    "avoid": ["不要提前揭晓真相"],
                },
                ensure_ascii=False,
            )
        if json_mode and "MEMORY_JSON" in system:
            return json.dumps(
                {
                    "summary": "本章完成了大纲要求的主要事件，并留下新的悬念。",
                    "events": ["主角经历了本章核心事件"],
                    "character_updates": {},
                    "world_facts": [],
                    "relationship_changes": [],
                    "items": [],
                    "unresolved_threads": ["新的悬念尚未解决"],
                    "timeline": [],
                },
                ensure_ascii=False,
            )
        return (
            "夜色压得很低。主角站在门前，听见里面传来一声极轻的响动。\n\n"
            "这不是他预想中的开端，却已经没有退路。他握紧手中的信物，推门走了进去。\n\n"
            "【这是 mock 模型生成的测试正文。连接真实模型后，这里会按大纲、人物设定和历史记忆生成正式章节。】"
        )
