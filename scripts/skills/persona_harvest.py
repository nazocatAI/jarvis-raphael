#!/usr/bin/env python3
"""
《第二人格 — 実発話ハーベスト》— Pull master's real user-role messages from
the claude-mem corpus and seed persona_corpus.

claude-mem stores cross-session observations of work. Many entries quote
the master's actual phrasing. We can mine those quotes for authentic
voice samples.

Heuristic:
  - Walk recent observations (count limited by --limit)
  - Extract any text that looks like a quoted user utterance:
      * 「...」 (Japanese quote brackets) — high precedence
      * "..." (ASCII quotes) — medium precedence
      * Lines that begin with "user:" / "User:" / "user query:"
  - Filter out tool outputs, JSON, file paths, code blocks
  - Append to persona_corpus.jsonl as source=note, tone=auto

Usage:
    persona harvest --limit 200 --dry-run
    persona harvest --limit 200
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import datetime as _dt
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
CORPUS = ROOT / ".jarvis" / "persona_corpus.jsonl"
CORPUS.parent.mkdir(parents=True, exist_ok=True)

# Likely locations of the claude-mem SQLite store
CANDIDATE_DBS = [
    Path.home() / ".claude" / "data" / "claude-mem.db",
    Path.home() / ".claude" / "plugins" / "data" / "claude-mem.db",
    Path.home() / ".claude" / "projects" / "-Users-sou" / "claude-mem.db",
    Path.home() / ".claude" / "projects" / "-Users-sou" / "memory" / "claude-mem.db",
]

JP_QUOTE = re.compile(r"「([^「」]{4,300})」")
ASCII_QUOTE = re.compile(r'"([^"\n]{4,300})"')
LINE_PREFIX = re.compile(r"^\s*(?:user|User|USER|user query|user input)\s*[:：]\s*(.+)$",
                         re.MULTILINE)

NOISE = re.compile(r"(?:^|\s)(?:https?://|/Users/|/tmp/|/etc/|TODO|FIXME)")
JSON_LIKE = re.compile(r"^\s*[\[{].*[\]}]\s*$")


def _find_db() -> Path | None:
    for c in CANDIDATE_DBS:
        if c.exists():
            return c
    # Glob fallback
    for c in (Path.home() / ".claude").rglob("*claude-mem*.db"):
        return c
    return None


def _existing_hashes() -> set[str]:
    hashes: set[str] = set()
    if not CORPUS.exists():
        return hashes
    with CORPUS.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                e = json.loads(line)
            except json.JSONDecodeError:
                continue
            t = e.get("text", "")
            if t:
                hashes.add(hashlib.sha1(t.encode("utf-8")).hexdigest())
    return hashes


def _candidates_from(text: str) -> list[str]:
    out: list[str] = []
    for m in JP_QUOTE.findall(text):
        if not NOISE.search(m) and not JSON_LIKE.match(m):
            out.append(m.strip())
    for m in ASCII_QUOTE.findall(text):
        if not NOISE.search(m) and not JSON_LIKE.match(m):
            out.append(m.strip())
    for m in LINE_PREFIX.findall(text):
        if not NOISE.search(m) and not JSON_LIKE.match(m):
            out.append(m.strip())
    return out


def _read_observations(db: Path, limit: int) -> list[str]:
    """Return the most recent N text blobs from any obvious observation table.
    The schema varies between claude-mem versions; query broadly."""
    conn = sqlite3.connect(db)
    out: list[str] = []
    try:
        tables = [r[0] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        ).fetchall()]
        for t in tables:
            cols = [r[1] for r in conn.execute(f"PRAGMA table_info({t})").fetchall()]
            text_cols = [c for c in cols if c in
                         ("content", "body", "text", "observation", "details", "summary")]
            if not text_cols:
                continue
            col = text_cols[0]
            try:
                rows = conn.execute(
                    f"SELECT {col} FROM {t} ORDER BY rowid DESC LIMIT ?",
                    (limit,)
                ).fetchall()
                for (val,) in rows:
                    if val and isinstance(val, str):
                        out.append(val)
            except sqlite3.Error:
                continue
            if len(out) >= limit:
                break
    finally:
        conn.close()
    return out[:limit]


def _now() -> str:
    return _dt.datetime.now().replace(microsecond=0).isoformat()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--limit", type=int, default=200,
                    help="Number of recent observations to scan")
    ap.add_argument("--min-chars", type=int, default=8)
    ap.add_argument("--max-chars", type=int, default=300)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    db = _find_db()
    if db is None:
        print("[persona_harvest] claude-mem DB not found in known locations.",
              file=sys.stderr)
        return 2
    print(f"[persona_harvest] db={db}")

    obs = _read_observations(db, args.limit)
    print(f"[persona_harvest] scanned {len(obs)} observations")

    seen = _existing_hashes()
    added: list[dict] = []
    skipped = 0
    for blob in obs:
        for cand in _candidates_from(blob):
            if len(cand) < args.min_chars or len(cand) > args.max_chars:
                skipped += 1
                continue
            h = hashlib.sha1(cand.encode("utf-8")).hexdigest()
            if h in seen:
                skipped += 1
                continue
            seen.add(h)
            added.append({
                "source": "note",
                "text": cand,
                "tone": "auto",
                "notes": "harvest:claude-mem",
                "ts": _now(),
            })

    if args.dry_run:
        print(f"[persona_harvest] dry-run: would add {len(added)} (skipped {skipped})")
        for e in added[:5]:
            head = e["text"][:80]
            print(f"  + {head}")
        if len(added) > 5:
            print(f"  …and {len(added) - 5} more")
        return 0

    if not added:
        print(f"[persona_harvest] nothing to add (skipped {skipped})")
        return 0
    with CORPUS.open("a", encoding="utf-8") as f:
        for e in added:
            f.write(json.dumps(e, ensure_ascii=False) + "\n")
    print(f"[persona_harvest] +{len(added)} entries ({skipped} skipped) → {CORPUS}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
