from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .project import NovelProject


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="novelgen", description="Persistent-memory novel generator")
    parser.add_argument("--project", default="novel", help="Novel project directory (default: ./novel)")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("init", help="Initialize a novel project")
    p.add_argument("--title", required=True)
    p.add_argument("--genre", default="")
    p.add_argument("--rating", choices=["general", "mature", "adult"], default="general")

    p = sub.add_parser("outline", help="Generate a structured outline from an idea")
    p.add_argument("idea")
    p.add_argument("--volumes", type=int, default=1)
    p.add_argument("--chapters-per-volume", type=int, default=10)
    p.add_argument("--extra", default="")

    p = sub.add_parser("extend-outline", help="Append more outlined chapters using existing memory")
    p.add_argument("instruction")
    p.add_argument("--chapters", type=int, default=10)

    p = sub.add_parser("chapter", help="Generate one chapter from the outline")
    p.add_argument("number", nargs="?", type=int, help="Chapter number; omit for next ungenerated chapter")
    p.add_argument("--instruction", default="")
    p.add_argument("--overwrite", action="store_true")
    p.add_argument("--no-record", action="store_true", help="Do not extract memory after generation")

    p = sub.add_parser("record", help="Re-extract summary/memory for an existing chapter")
    p.add_argument("number", type=int)

    p = sub.add_parser("context", help="Preview retrieved long-term context for a chapter")
    p.add_argument("number", type=int)
    p.add_argument("--instruction", default="")

    sub.add_parser("status", help="Show project status")

    p = sub.add_parser("export", help="Export generated chapters into one Markdown manuscript")
    p.add_argument("--output", default="")

    p = sub.add_parser("config-model", help="Configure an OpenAI-compatible model endpoint")
    p.add_argument("--base-url", required=True, help="Example: https://api.openai.com/v1")
    p.add_argument("--model", required=True)
    p.add_argument("--api-key-env", default="NOVEL_API_KEY")
    p.add_argument("--temperature", type=float, default=0.8)

    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    project = NovelProject(Path(args.project))
    try:
        if args.command == "init":
            project.init(args.title, genre=args.genre, content_rating=args.rating)
            print(f"Initialized novel project: {project.root}")
        elif args.command == "outline":
            outline = project.generate_outline(
                args.idea,
                volumes=args.volumes,
                chapters_per_volume=args.chapters_per_volume,
                extra=args.extra,
            )
            print(f"Outline saved: {project.root / 'outline.md'}")
            print(f"Volumes: {len(outline.get('volumes', []))}; chapters: {len(project.chapters())}")
        elif args.command == "extend-outline":
            project.extend_outline(args.instruction, chapters=args.chapters)
            print(f"Outline extended. Planned chapters: {len(project.chapters())}")
        elif args.command == "chapter":
            path = project.generate_chapter(
                args.number,
                instruction=args.instruction,
                overwrite=args.overwrite,
                record=not args.no_record,
            )
            print(f"Chapter saved: {path}")
            if not args.no_record:
                print(f"Memory updated: {project.memory_path}")
        elif args.command == "record":
            record = project.record_chapter(args.number)
            print(json.dumps(record, ensure_ascii=False, indent=2))
        elif args.command == "context":
            print(project.build_context(project.chapter_plan(args.number), args.instruction))
        elif args.command == "status":
            print(json.dumps(project.status(), ensure_ascii=False, indent=2))
        elif args.command == "export":
            print(f"Exported: {project.export(args.output or None)}")
        elif args.command == "config-model":
            config = project.config()
            config["llm"] = {
                "provider": "openai-compatible",
                "base_url": args.base_url.rstrip("/"),
                "model": args.model,
                "api_key_env": args.api_key_env,
                "temperature": args.temperature,
                "timeout": 180,
            }
            project.save_config(config)
            print("Model configured. Set the API key in environment variable:", args.api_key_env)
    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
