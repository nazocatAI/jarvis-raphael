#!/usr/bin/env python3
"""
《第二人格 — 会話要約》— Summarize voice conversation sessions via Raphael.

Reads transcripts from `.jarvis/voice_transcripts/` and produces a master-
voice-aware summary (key topics, decisions, action items, open questions).
Optionally writes the summary into memory.db so future `--memory` invocations
can recall what was discussed.

Usage:
    persona voice-summarize --today
    persona voice-summarize --last                   # most recent session only
    persona voice-summarize --date 2026-06-15
    persona voice-summarize --session HHMMSS_abc123
    persona voice-summarize --today --commit-to-memory   # persist to memory.db
"""
from __future__ import annotations

import argparse
import datetime as _dt
import json
import sqlite3
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
TRANSCRIPTS = ROOT / ".jarvis" / "voice_transcripts"
MEMORY_DB = ROOT / ".jarvis" / "memory.db"

sys.path.insert(0, str(ROOT / "scripts"))
from agent import Agent  # noqa: E402


def collect_transcript(*, session: str | None, date: str | None,
                       today: bool, last: bool) -> list[dict]:
    if not TRANSCRIPTS.exists():
        return []
    matching: list[Path] = []
    if today:
        date = _dt.date.today().isoformat()
    if date:
        d = TRANSCRIPTS / date
        if d.exists():
            matching = sorted(d.glob("*.jsonl"))
    elif session:
        for d in TRANSCRIPTS.iterdir():
            if d.is_dir():
                for f in d.glob(f"{session}*.jsonl"):
                    matching.append(f)
    else:
        # default: walk newest dir, all sessions
        dirs = sorted([d for d in TRANSCRIPTS.iterdir() if d.is_dir()], reverse=True)
        if dirs:
            matching = sorted(dirs[0].glob("*.jsonl"))
    if last and matching:
        matching = [sorted(matching)[-1]]

    entries: list[dict] = []
    for f in matching:
        for line in f.read_text(encoding="utf-8", errors="replace").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                entries.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return entries


PROMPT = """《詠唱》会話要約致します。

下記は本日のマスター × 第二人格の音声会話ログです。マスターに後で読みやすい形でまとめてください。

■ 構造:
   ─ Summary ──
   <1 段落、120 字以内、本日の要点>

   ─ Topics ──
   - <主題 1>
   - <主題 2>

   ─ Decisions ──
   - <決定事項 (あれば)>

   ─ Action items ──
   - <マスターが取るべき次の動き>

   ─ Open questions ──
   - <未解決事項>

■ ルール:
   - 確度の低い項目は (確度 XX%) を付ける
   - マスター本人の発話を引用する場合は「」で
   - 推測を事実として書かない

■ 会話ログ:
---
{transcript_text}
---
"""


def render_transcript(entries: list[dict]) -> str:
    L = []
    for e in entries:
        persona = e.get("persona", "?")
        user = (e.get("user") or "").strip()
        asst = (e.get("assistant") or "").strip()
        L.append(f"master: {user}")
        L.append(f"{persona}: {asst}")
    return "\n".join(L)


def commit_summary_to_memory(summary: str) -> str:
    """Insert a fact-type memory containing the summary, return memory id."""
    if not MEMORY_DB.exists():
        return ""
    tid = uuid.uuid4().hex
    now_iso = _dt.datetime.now().isoformat()
    conn = sqlite3.connect(MEMORY_DB)
    try:
        conn.execute(
            "INSERT INTO memories (id, content, type, tags, importance, embedding, "
            "createdAt, lastAccessedAt, accessCount) "
            "VALUES (?, ?, 'fact', 'voice,summary', 4, '', ?, ?, 0)",
            (tid, summary[:1500], now_iso, now_iso),
        )
        conn.commit()
    finally:
        conn.close()
    return tid


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--session", default="")
    g.add_argument("--date", default="")
    g.add_argument("--today", action="store_true")
    g.add_argument("--last", action="store_true")
    ap.add_argument("--commit-to-memory", action="store_true",
                    help="Insert the resulting summary into memory.db as a fact")
    ap.add_argument("--fast", action="store_true")
    ap.add_argument("--ultimate", action="store_true")
    args = ap.parse_args()

    if not (args.session or args.date or args.today or args.last):
        # default: today
        args.today = True

    entries = collect_transcript(
        session=args.session or None,
        date=args.date or None,
        today=args.today,
        last=args.last,
    )
    if not entries:
        print("(no transcript matches filter)")
        return 0

    transcript_text = render_transcript(entries)
    if len(transcript_text) > 8000:
        # Truncate from the start to keep recent turns
        transcript_text = "...[truncated earlier turns]...\n" + transcript_text[-8000:]

    if args.ultimate:
        model = "claude-opus-4-7"
    elif args.fast:
        model = "claude-haiku-4-5-20251001"
    else:
        model = "claude-sonnet-4-6"

    agent = Agent(persona="raphael", model=model)
    print(f"[voice-summarize] {len(entries)} turns · model={model.split('-')[1]}")
    summary = agent.send(PROMPT.format(transcript_text=transcript_text), stream=True)
    print()

    if args.commit_to_memory:
        tid = commit_summary_to_memory(summary)
        if tid:
            print(f"─ committed to memory.db · id={tid[:8]} ─")
        else:
            print("─ commit failed (memory.db missing) ─", file=sys.stderr)

    return 0


if __name__ == "__main__":
    sys.exit(main())
