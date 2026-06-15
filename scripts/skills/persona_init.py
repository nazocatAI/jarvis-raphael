#!/usr/bin/env python3
"""
《第二人格 — 初期化》— Bootstrap a fresh JARVIS_WORKSPACE environment.

Idempotent. Runs:
  1. Create required .jarvis/ subdirectories
  2. Touch / verify memory.db
  3. Seed an empty persona_corpus.jsonl (skip if present)
  4. Make all bin/ executable
  5. Print a status summary (calls persona_status)

Usage:
    persona init                # interactive guidance
    persona init --quiet        # minimal output
"""
from __future__ import annotations

import argparse
import os
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
JARVIS_DIR = ROOT / ".jarvis"
PROMPTS = ROOT / "prompts" / "system"
BIN_DIR = ROOT / "bin"

REQUIRED_DIRS = [
    JARVIS_DIR,
    JARVIS_DIR / "sessions",
    JARVIS_DIR / "pending",
    JARVIS_DIR / "pending_archive",
    JARVIS_DIR / "watch_inbox",
    JARVIS_DIR / "watch_processed",
]


def _say(msg: str, quiet: bool) -> None:
    if not quiet:
        print(msg)


def init(quiet: bool) -> int:
    _say("─ persona init ──────────────────────────", quiet)

    # 1. Ensure dirs
    for d in REQUIRED_DIRS:
        d.mkdir(parents=True, exist_ok=True)
    _say(f"  ✓ created {len(REQUIRED_DIRS)} working dirs under .jarvis/", quiet)

    # 2. Empty memory.db if missing
    db = JARVIS_DIR / "memory.db"
    if not db.exists():
        conn = sqlite3.connect(db)
        conn.execute(
            "CREATE TABLE IF NOT EXISTS memories ("
            "id TEXT PRIMARY KEY, content TEXT NOT NULL, type TEXT DEFAULT 'fact',"
            "tags TEXT DEFAULT '', importance INTEGER DEFAULT 3, embedding TEXT,"
            "createdAt TEXT NOT NULL, lastAccessedAt TEXT NOT NULL, accessCount INTEGER DEFAULT 0)"
        )
        conn.commit()
        conn.close()
        _say(f"  ✓ created empty memory.db at {db}", quiet)
    else:
        _say(f"  · memory.db exists ({db})", quiet)

    # 3. Empty persona_corpus.jsonl if missing
    corpus = JARVIS_DIR / "persona_corpus.jsonl"
    if not corpus.exists():
        corpus.touch()
        _say(f"  ✓ touched empty persona_corpus.jsonl", quiet)
    else:
        n = sum(1 for line in corpus.read_text(encoding="utf-8").splitlines() if line.strip())
        _say(f"  · persona_corpus.jsonl exists ({n} entries)", quiet)

    # 4. chmod +x on bin scripts and skill .py
    chmoded = 0
    for path in list(BIN_DIR.iterdir()) + list((ROOT / "scripts" / "skills").glob("*.py")):
        if path.is_file():
            mode = path.stat().st_mode
            new_mode = mode | 0o111
            if mode != new_mode:
                path.chmod(new_mode)
                chmoded += 1
    _say(f"  ✓ ensured executable: {chmoded} new chmod +x", quiet)

    # 5. Check persona files
    for name in ("raphael.md", "jarvis.md"):
        p = PROMPTS / name
        if p.exists():
            _say(f"  · {name} ok ({p.stat().st_size}B)", quiet)
        else:
            _say(f"  ✗ MISSING: {p}", quiet)

    # 6. Hint corpus seeding
    if not corpus.stat().st_size:
        _say("", quiet)
        _say("  Next steps:", quiet)
        _say("    persona corpus add --source x --tone casual --text \"...\"", quiet)
        _say("    persona corpus seed-dir <dir> --source note --tone casual", quiet)
        _say("    persona harvest --limit 200          # claude-mem から取り込み", quiet)

    _say("─────────────────────────────────────────", quiet)
    if not quiet:
        # Show status
        try:
            sys.path.insert(0, str(Path(__file__).resolve().parent))
            from persona_status import collect, render_text  # type: ignore
            print()
            print(render_text(collect()))
        except Exception:
            pass
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args()
    return init(args.quiet)


if __name__ == "__main__":
    sys.exit(main())
