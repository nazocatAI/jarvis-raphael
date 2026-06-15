#!/usr/bin/env python3
"""
《第二人格 — ノート》— Read recent Apple Notes via osascript.

Surfaces master's own Notes.app drafts — blog seeds, half-finished
journal entries, snippets of personal philosophy. These are the highest-
signal corpus material we can ingest: words master actually chose to
write down.

Usage:
    persona notes                       # 10 newest notes (preview)
    persona notes --limit 30
    persona notes --folder "Notes"      # only this folder
    persona notes --since 7d            # modified within last N days/hours
    persona notes --search "Raphael"   # title or body contains
    persona notes --json
    persona notes --to-corpus           # write fresh entries to corpus (--source note)

Permission:
    macOS will prompt the first time Notes.app data is requested.
    System Settings → Privacy & Security → Automation → Terminal → Notes ✓
"""
from __future__ import annotations

import argparse
import datetime as _dt
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
CORPUS = ROOT / ".jarvis" / "persona_corpus.jsonl"
SEEN_INDEX = ROOT / ".jarvis" / "notes_ingested.json"

# Separator unlikely to occur in Notes content
SEP = "␟"  # Symbol for Unit Separator


def _strip_html(s: str) -> str:
    """Notes returns body with HTML tags — flatten to text."""
    s = re.sub(r"<br\s*/?>", "\n", s, flags=re.I)
    s = re.sub(r"</p>", "\n", s, flags=re.I)
    s = re.sub(r"<[^>]+>", "", s)
    s = re.sub(r"&nbsp;", " ", s)
    s = re.sub(r"&amp;", "&", s)
    s = re.sub(r"&lt;", "<", s)
    s = re.sub(r"&gt;", ">", s)
    s = re.sub(r"&quot;", '"', s)
    return s.strip()


def _parse_since(spec: str) -> _dt.datetime | None:
    """Parse '7d', '6h', '2w' → datetime cutoff in local time."""
    m = re.match(r"^(\d+)([dhwm])$", spec.strip())
    if not m:
        return None
    n, unit = int(m.group(1)), m.group(2)
    if unit == "h":
        delta = _dt.timedelta(hours=n)
    elif unit == "d":
        delta = _dt.timedelta(days=n)
    elif unit == "w":
        delta = _dt.timedelta(weeks=n)
    elif unit == "m":  # minutes
        delta = _dt.timedelta(minutes=n)
    else:
        return None
    return _dt.datetime.now() - delta


def fetch_notes(folder: str | None = None, limit: int = 50,
                with_body: bool = False, timeout: int = 30) -> list[dict]:
    """Return [{id, title, modified, folder, body?}] from Notes.app.

    Body extraction is opt-in: fetching the full body for every note is
    expensive (Notes.app HTML serialization), so the default returns
    metadata only and callers ask for body only on a final, filtered set.
    """
    folder_filter = (
        f'set theNotes to notes of folder "{folder}"'
        if folder else 'set theNotes to notes'
    )
    body_extract = (
        '\n      set nBody to body of note_i'
        if with_body
        else '\n      set nBody to ""'
    )
    script = f'''
tell application "Notes"
  set output to ""
  {folder_filter}
  set n to count of theNotes
  if n > {limit} then set n to {limit}
  repeat with i from 1 to n
    set note_i to item i of theNotes
    try
      set nID to id of note_i
      set nTitle to name of note_i{body_extract}
      set nMod to (modification date of note_i) as string
      set nFolder to ""
      try
        set nFolder to name of (container of note_i)
      end try
      set output to output & nID & "{SEP}" & nTitle & "{SEP}" & nMod & "{SEP}" & nFolder & "{SEP}" & nBody & linefeed & "===END===" & linefeed
    end try
  end repeat
  return output
end tell
'''
    try:
        proc = subprocess.run(
            ["osascript", "-e", script],
            capture_output=True, text=True, timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        sys.stderr.write("[notes] osascript timed out\n")
        return []
    except FileNotFoundError:
        return []
    if proc.returncode != 0:
        sys.stderr.write(f"[notes] osascript error: {proc.stderr.strip()}\n")
        return []

    items: list[dict] = []
    raw = proc.stdout
    for block in raw.split("===END===\n"):
        block = block.strip("\n")
        if not block:
            continue
        parts = block.split(SEP)
        if len(parts) < 5:
            continue
        items.append({
            "id": parts[0].strip(),
            "title": parts[1].strip(),
            "modified": parts[2].strip(),
            "folder": parts[3].strip(),
            "body": _strip_html(parts[4]),
        })
    return items


def _parse_apple_date(s: str) -> _dt.datetime | None:
    for fmt in ("%A, %B %d, %Y at %I:%M:%S %p",
                "%B %d, %Y at %I:%M:%S %p",
                "%Y年%m月%d日 %H:%M:%S",
                "%Y/%m/%d %H:%M:%S",
                "%Y-%m-%d %H:%M:%S"):
        try:
            return _dt.datetime.strptime(s, fmt)
        except ValueError:
            continue
    return None


def to_corpus(items: list[dict]) -> tuple[int, int]:
    """Append new entries to persona_corpus.jsonl. Returns (added, skipped)."""
    seen: dict = {}
    if SEEN_INDEX.exists():
        try:
            seen = json.loads(SEEN_INDEX.read_text(encoding="utf-8"))
        except Exception:
            seen = {}
    added = 0
    skipped = 0
    with CORPUS.open("a", encoding="utf-8") as f:
        for it in items:
            body = (it.get("body") or "").strip()
            if not body or len(body) < 20:
                skipped += 1
                continue
            h = hashlib.sha256(body.encode("utf-8")).hexdigest()[:16]
            if seen.get(it["id"]) == h:
                skipped += 1
                continue
            entry = {
                "source": "note",
                "text": body[:2000],
                "title": it.get("title", ""),
                "modified": it.get("modified", ""),
                "folder": it.get("folder", ""),
                "captured_at": _dt.datetime.now().replace(microsecond=0).isoformat(),
            }
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
            seen[it["id"]] = h
            added += 1
    try:
        SEEN_INDEX.write_text(json.dumps(seen, ensure_ascii=False, indent=2),
                              encoding="utf-8")
    except Exception:
        pass
    return added, skipped


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--limit", type=int, default=10)
    ap.add_argument("--folder", default="")
    ap.add_argument("--since", default="",
                    help="Filter to notes modified in last N{h,d,w,m}")
    ap.add_argument("--search", default="",
                    help="Match string in title or body (case-insensitive)")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--to-corpus", action="store_true",
                    help="Ingest fresh notes into persona_corpus.jsonl (--source note)")
    ap.add_argument("--with-body", action="store_true",
                    help="Also fetch note bodies (slower)")
    ap.add_argument("--timeout", type=int, default=30,
                    help="osascript timeout in seconds (default 30)")
    args = ap.parse_args()

    # Body is required for search/to-corpus; otherwise metadata only.
    need_body = args.with_body or args.to_corpus or bool(args.search)
    items = fetch_notes(args.folder or None,
                        limit=max(args.limit, 30),
                        with_body=need_body,
                        timeout=args.timeout)

    if args.since:
        cutoff = _parse_since(args.since)
        if cutoff:
            kept = []
            for i in items:
                d = _parse_apple_date(i.get("modified", ""))
                if d and d >= cutoff:
                    kept.append(i)
            items = kept

    if args.search:
        q = args.search.lower()
        items = [i for i in items
                 if q in (i.get("title", "").lower())
                 or q in (i.get("body", "").lower())]

    items = items[:args.limit]

    if args.to_corpus:
        added, skipped = to_corpus(items)
        print(f"[notes] ingested {added}, skipped {skipped} (already-seen or too-short)")
        return 0

    if args.json:
        print(json.dumps(items, ensure_ascii=False, indent=2))
        return 0

    if not items:
        print("(no matching notes)")
        return 0

    AMBER = "\033[33m" if sys.stdout.isatty() else ""
    DIM = "\033[2m" if sys.stdout.isatty() else ""
    OFF = "\033[0m" if sys.stdout.isatty() else ""
    print(f"{AMBER}─ Notes ({len(items)}) ─{OFF}")
    for i in items:
        title = i.get("title") or "(untitled)"
        folder = i.get("folder", "")
        mod = i.get("modified", "")
        preview = (i.get("body") or "").replace("\n", " ")[:80]
        print(f"  {title}  {DIM}[{folder}] {mod}{OFF}")
        if preview:
            print(f"    {DIM}{preview}{OFF}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
