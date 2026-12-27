import json
import tempfile
import unittest
from pathlib import Path

from novelgen.project import NovelProject


class NovelProjectTest(unittest.TestCase):
    def test_outline_chapter_memory_export_flow(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = NovelProject(Path(tmp) / "book")
            project.init("测试小说", genre="都市", content_rating="adult")
            outline = project.generate_outline("主角收到神秘信物", chapters_per_volume=2)
            self.assertEqual(len(outline["volumes"][0]["chapters"]), 2)
            self.assertTrue((project.root / "outline.md").exists())

            chapter = project.generate_chapter()
            self.assertTrue(chapter.exists())
            self.assertEqual(project.generated_numbers(), [1])
            memories = project.memories()
            self.assertEqual(len(memories), 1)
            self.assertEqual(memories[0]["chapter"], 1)
            self.assertIn("summary", memories[0])
            quality = json.loads(
                (project.root / "summaries" / "chapter-0001.quality.json").read_text(encoding="utf-8")
            )
            self.assertGreaterEqual(quality["reports"][0]["average_score"], 8)

            context = project.build_context(project.chapter_plan(2))
            self.assertIn("相关历史记忆", context)

            exported = project.export()
            self.assertIn("测试小说", exported.read_text(encoding="utf-8"))
            status = project.status()
            self.assertEqual(status["next_chapter"], 2)

    def test_config_is_plain_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = NovelProject(Path(tmp) / "book")
            project.init("配置测试")
            config = json.loads((project.root / "config.json").read_text(encoding="utf-8"))
            self.assertEqual(config["llm"]["provider"], "mock")


if __name__ == "__main__":
    unittest.main()
