#!/usr/bin/env python3
"""
《第二人格 — 人格学習コーパス》— Manage master's writing samples for voice mimicry.

The persona-voice skills (discord_persona, x_persona) consult this corpus to
mimic the master's style. v0.1 stores samples as JSONL and exposes simple
add / list / sample / inject commands.

File layout:
    JARVIS_WORKSPACE/.jarvis/persona_corpus.jsonl
        {"source": "x|discord|note|email|...", "text": "...", "ts": "...",
         "tone": "casual|formal|business", "notes": "..."}

Usage:
    # Add a sample (from CLI or stdin)
    python persona_corpus.py add --source x --tone casual --text "..."
    cat sample.txt | python persona_corpus.py add --source note

    # Import every line of a text file as samples (one per line)
    python persona_corpus.py import-file --source x ~/x_export.txt

    # List
    python persona_corpus.py list
    python persona_corpus.py list --source x --limit 20

    # Random sample (returns N entries for prompt injection)
    python persona_corpus.py sample --n 5
    python persona_corpus.py sample --n 5 --source discord

    # Stats
    python persona_corpus.py stats
"""
from __future__ import annotations

import argparse
import json
import random
import sys
import datetime as _dt
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
CORPUS = ROOT / ".jarvis" / "persona_corpus.jsonl"
CORPUS.parent.mkdir(parents=True, exist_ok=True)


def _now() -> str:
    return _dt.datetime.now().replace(microsecond=0).isoformat()


def _iter_entries():
    if not CORPUS.exists():
        return
    with CORPUS.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                yield json.loads(line)
            except json.JSONDecodeError:
                continue


def cmd_add(args: argparse.Namespace) -> int:
    text = (args.text or "").strip()
    if not text and not sys.stdin.isatty():
        text = sys.stdin.read().strip()
    if not text:
        print("[persona_corpus] no text. pass --text or pipe via stdin.",
              file=sys.stderr)
        return 2
    entry = {
        "source": args.source,
        "text": text,
        "tone": args.tone,
        "notes": args.notes or "",
        "ts": _now(),
    }
    with CORPUS.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    print(f"[persona_corpus] +1 entry ({args.source}, {len(text)} chars)")
    return 0


def cmd_import_file(args: argparse.Namespace) -> int:
    p = Path(args.path).expanduser()
    if not p.exists():
        print(f"[persona_corpus] no such file: {p}", file=sys.stderr)
        return 2
    added = 0
    with CORPUS.open("a", encoding="utf-8") as out:
        for raw in p.read_text(encoding="utf-8", errors="replace").splitlines():
            text = raw.strip()
            if len(text) < args.min_chars:
                continue
            entry = {
                "source": args.source,
                "text": text,
                "tone": args.tone,
                "notes": f"imported:{p.name}",
                "ts": _now(),
            }
            out.write(json.dumps(entry, ensure_ascii=False) + "\n")
            added += 1
    print(f"[persona_corpus] +{added} entries from {p.name}")
    return 0


def cmd_list(args: argparse.Namespace) -> int:
    entries = list(_iter_entries())
    if args.source:
        entries = [e for e in entries if e.get("source") == args.source]
    entries = entries[-args.limit:] if args.limit else entries
    for e in entries:
        ts = e.get("ts", "")[:19]
        src = e.get("source", "?")
        tone = e.get("tone", "?")
        text = e.get("text", "").replace("\n", " ")
        if len(text) > 100:
            text = text[:97] + "…"
        print(f"{ts}  [{src}/{tone}] {text}")
    return 0


def cmd_sample(args: argparse.Namespace) -> int:
    pool = [e for e in _iter_entries()
            if not args.source or e.get("source") == args.source]
    if not pool:
        print("[persona_corpus] corpus empty.", file=sys.stderr)
        return 0
    picked = random.sample(pool, min(args.n, len(pool)))
    if args.json:
        for e in picked:
            print(json.dumps(e, ensure_ascii=False))
    else:
        for i, e in enumerate(picked, 1):
            src = e.get("source", "?")
            tone = e.get("tone", "?")
            print(f"## sample {i} [{src}/{tone}]")
            print(e.get("text", ""))
            print()
    return 0


def cmd_stats(_: argparse.Namespace) -> int:
    entries = list(_iter_entries())
    print(f"total entries : {len(entries)}")
    if not entries:
        return 0
    by_source: dict[str, int] = {}
    by_tone: dict[str, int] = {}
    total_chars = 0
    for e in entries:
        by_source[e.get("source", "?")] = by_source.get(e.get("source", "?"), 0) + 1
        by_tone[e.get("tone", "?")] = by_tone.get(e.get("tone", "?"), 0) + 1
        total_chars += len(e.get("text", ""))
    print(f"total chars   : {total_chars}")
    print("by source     :", ", ".join(f"{k}={v}" for k, v in sorted(by_source.items())))
    print("by tone       :", ", ".join(f"{k}={v}" for k, v in sorted(by_tone.items())))
    return 0


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)

    a = sub.add_parser("add")
    a.add_argument("--source", required=True,
                   choices=["x", "discord", "note", "email", "blog", "other"])
    a.add_argument("--tone", default="auto",
                   choices=["auto", "casual", "formal", "business", "tech"])
    a.add_argument("--text", default="")
    a.add_argument("--notes", default="")

    imp = sub.add_parser("import-file")
    imp.add_argument("path")
    imp.add_argument("--source", required=True,
                     choices=["x", "discord", "note", "email", "blog", "other"])
    imp.add_argument("--tone", default="auto")
    imp.add_argument("--min-chars", type=int, default=10)

    lst = sub.add_parser("list")
    lst.add_argument("--source", default="")
    lst.add_argument("--limit", type=int, default=20)

    smp = sub.add_parser("sample")
    smp.add_argument("--n", type=int, default=5)
    smp.add_argument("--source", default="")
    smp.add_argument("--json", action="store_true")

    sub.add_parser("stats")

    return p.parse_args()


def main() -> int:
    args = parse_args()
    if args.cmd == "add":
        return cmd_add(args)
    if args.cmd == "import-file":
        return cmd_import_file(args)
    if args.cmd == "list":
        return cmd_list(args)
    if args.cmd == "sample":
        return cmd_sample(args)
    if args.cmd == "stats":
        return cmd_stats(args)
    return 1


if __name__ == "__main__":
    sys.exit(main())
