#!/usr/bin/env python3
"""
《第二人格 — コーパス自動取り込み》— Bulk-seed persona_corpus from a directory.

Recursively scans a directory for plain-text writing samples (md / txt /
plain-text exports), splits into paragraphs, filters by length/quality,
deduplicates against existing corpus, and appends.

Heuristic filters:
  - Lines < min_chars are skipped
  - Lines > max_chars (likely paragraphs of structured doc, not chat) split
    on sentence boundaries
  - Lines starting with code-block fence (```), markdown heading (#), URL only,
    or boilerplate (license / copyright) are skipped
  - Dedupe by exact text + by SHA-1 prefix

Usage:
    persona corpus seed-dir ~/Documents/notes --source note --tone casual
    persona corpus seed-dir ~/Downloads/x_export --source x --tone casual --min 10
    persona corpus seed-dir ~/Desktop/Brain --source note --dry-run
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import datetime as _dt
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
CORPUS = ROOT / ".jarvis" / "persona_corpus.jsonl"
CORPUS.parent.mkdir(parents=True, exist_ok=True)

# Skip lines that match these (low signal for style mimicry)
SKIP_PATTERNS = [
    re.compile(r"^```"),
    re.compile(r"^#{1,6}\s"),
    re.compile(r"^https?://\S+$"),
    re.compile(r"^[-=*_]{3,}\s*$"),
    re.compile(r"^\s*(Copyright|License|Permission)\b", re.I),
    re.compile(r"^\s*<.+>\s*$"),  # HTML-only lines
    re.compile(r"^\s*\|.*\|\s*$"),  # markdown table rows
]


def _looks_like_master_voice(text: str) -> bool:
    """Cheap heuristic. Not perfect, but rejects obvious non-master content."""
    # Master writes mostly in Japanese, often タメ口, often short
    if len(text) < 5:
        return False
    if not re.search(r"[぀-ヿ一-龯]|[a-zA-Z]", text):
        return False
    # Reject all-caps shouts
    if text == text.upper() and len(text) > 20:
        return False
    return True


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
            text = e.get("text", "")
            if text:
                hashes.add(hashlib.sha1(text.encode("utf-8")).hexdigest())
    return hashes


def _split_paragraphs(text: str) -> list[str]:
    """Split on blank line, then trim. Keeps within-paragraph newlines as one paragraph."""
    paragraphs = re.split(r"\n\s*\n", text)
    return [p.strip() for p in paragraphs if p.strip()]


def _now() -> str:
    return _dt.datetime.now().replace(microsecond=0).isoformat()


def scan(args: argparse.Namespace) -> int:
    target = Path(args.path).expanduser()
    if not target.exists():
        print(f"[persona_seed] no such path: {target}", file=sys.stderr)
        return 2

    paths: list[Path]
    if target.is_file():
        paths = [target]
    else:
        exts = {".md", ".txt", ".markdown"}
        paths = sorted(p for p in target.rglob("*") if p.is_file() and p.suffix.lower() in exts)
    if not paths:
        print(f"[persona_seed] no .md/.txt files under {target}", file=sys.stderr)
        return 0
    print(f"[persona_seed] scanning {len(paths)} files…")

    seen = _existing_hashes()
    added = 0
    skipped = 0

    out_lines: list[str] = []
    for p in paths:
        try:
            txt = p.read_text(encoding="utf-8", errors="replace")
        except Exception:
            continue
        for para in _split_paragraphs(txt):
            lines = para.splitlines()
            # Treat each line as candidate; reject obvious skip patterns
            for ln in lines:
                text = ln.strip()
                if not text:
                    continue
                if any(pat.match(text) for pat in SKIP_PATTERNS):
                    continue
                if len(text) < args.min_chars or len(text) > args.max_chars:
                    skipped += 1
                    continue
                if not _looks_like_master_voice(text):
                    skipped += 1
                    continue
                h = hashlib.sha1(text.encode("utf-8")).hexdigest()
                if h in seen:
                    skipped += 1
                    continue
                seen.add(h)
                entry = {
                    "source": args.source,
                    "text": text,
                    "tone": args.tone,
                    "notes": f"seed-from:{p.relative_to(target.parent if target.is_file() else target)}",
                    "ts": _now(),
                }
                out_lines.append(json.dumps(entry, ensure_ascii=False))
                added += 1
                if args.limit and added >= args.limit:
                    break
            if args.limit and added >= args.limit:
                break
        if args.limit and added >= args.limit:
            break

    if args.dry_run:
        print(f"[persona_seed] dry-run: would add {added} (skipped {skipped})")
        for s in out_lines[:5]:
            j = json.loads(s)
            head = j["text"][:80]
            print(f"  + {head}")
        if added > 5:
            print(f"  …and {added - 5} more")
        return 0

    if not added:
        print(f"[persona_seed] nothing to add (skipped {skipped})")
        return 0

    with CORPUS.open("a", encoding="utf-8") as f:
        for s in out_lines:
            f.write(s + "\n")
    print(f"[persona_seed] +{added} entries ({skipped} skipped) → {CORPUS}")
    return 0


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("path")
    p.add_argument("--source", required=True,
                   choices=["x", "discord", "note", "email", "blog", "other"])
    p.add_argument("--tone", default="auto")
    p.add_argument("--min-chars", type=int, default=8)
    p.add_argument("--max-chars", type=int, default=400)
    p.add_argument("--limit", type=int, default=0,
                   help="Stop after N additions (0=unlimited)")
    p.add_argument("--dry-run", action="store_true")
    return p.parse_args()


if __name__ == "__main__":
    sys.exit(scan(parse_args()))
