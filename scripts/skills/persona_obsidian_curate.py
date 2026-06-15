#!/usr/bin/env python3
"""
《第二人格 — Obsidian curation》— Walk the queue of new vault notes and
selectively promote individual lines into persona_corpus.

Filling the gap between `persona obsidian-watch` (auto-detects) and
`persona corpus seed-dir` (bulk imports). This is line-level, interactive,
so private notes stay private and only the master-voice lines that
genuinely help draft quality land in corpus.

Workflow per file:
    1. Show summary (path, head, size)
    2. Master picks: (s)kip whole file / (a)ll lines / (p)er-line
    3. If per-line, walk each candidate line (filter applied) and approve

After successful processing, the entry is removed from the candidates file.

Usage:
    persona corpus obsidian-curate                  # walk queue
    persona corpus obsidian-curate --limit 5
    persona corpus obsidian-curate --auto-skip      # skip files without prompt
"""
from __future__ import annotations

import argparse
import datetime as _dt
import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
CANDIDATES = ROOT / ".jarvis" / "obsidian_candidates.jsonl"
CORPUS = ROOT / ".jarvis" / "persona_corpus.jsonl"
ARCHIVED = ROOT / ".jarvis" / "obsidian_candidates_archive.jsonl"


# Skip patterns — boilerplate / non-master-voice content
SKIP_PATTERNS = [
    re.compile(r"^```"),
    re.compile(r"^#{1,6}\s"),
    re.compile(r"^---\s*$"),
    re.compile(r"^\[\[.+\]\]\s*$"),     # bare wiki-link
    re.compile(r"^https?://\S+\s*$"),
    re.compile(r"^!\[.+\]\(.+\)$"),     # markdown image
    re.compile(r"^[-*+]\s*$"),
]


def _looks_master_voice(line: str) -> bool:
    if any(p.match(line) for p in SKIP_PATTERNS):
        return False
    if len(line) < 5 or len(line) > 280:
        return False
    has_jp_or_ascii = bool(re.search(r"[ぁ-ヿ一-龯a-zA-Z]", line))
    return has_jp_or_ascii


def load_candidates() -> list[dict]:
    if not CANDIDATES.exists():
        return []
    out = []
    for line in CANDIDATES.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            out.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return out


def existing_hashes() -> set[str]:
    seen = set()
    if not CORPUS.exists():
        return seen
    for line in CORPUS.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            e = json.loads(line)
        except json.JSONDecodeError:
            continue
        t = e.get("text", "")
        if t:
            seen.add(hashlib.sha1(t.encode("utf-8")).hexdigest())
    return seen


def append_corpus_entry(text: str, note_path: str) -> None:
    entry = {
        "source": "obsidian",
        "text": text,
        "tone": "auto",
        "notes": f"obsidian:{note_path}",
        "ts": _dt.datetime.now().replace(microsecond=0).isoformat(),
    }
    CORPUS.parent.mkdir(parents=True, exist_ok=True)
    with CORPUS.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def archive_candidate(entry: dict) -> None:
    ARCHIVED.parent.mkdir(parents=True, exist_ok=True)
    with ARCHIVED.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def rewrite_candidates(remaining: list[dict]) -> None:
    if not remaining:
        if CANDIDATES.exists():
            CANDIDATES.unlink()
        return
    CANDIDATES.write_text(
        "\n".join(json.dumps(e, ensure_ascii=False) for e in remaining) + "\n",
        encoding="utf-8",
    )


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--limit", type=int, default=0,
                    help="Stop after N files (0 = all)")
    ap.add_argument("--auto-skip", action="store_true",
                    help="Skip files without prompting (useful for cleanup)")
    args = ap.parse_args()

    candidates = load_candidates()
    if not candidates:
        print("(no Obsidian candidates queued)")
        return 0

    print(f"{len(candidates)} candidate file(s) in queue\n")

    seen = existing_hashes()
    remaining: list[dict] = []
    files_processed = 0
    total_added = 0

    for entry in candidates:
        if args.limit and files_processed >= args.limit:
            remaining.append(entry)
            continue
        abs_path = Path(entry.get("abs_path") or "")
        if not abs_path.exists():
            archive_candidate(entry)
            continue

        rel = entry.get("path", abs_path.name)
        try:
            content = abs_path.read_text(encoding="utf-8", errors="replace")
        except Exception as e:
            print(f"  skip {rel}: read failed ({e})")
            archive_candidate(entry)
            continue

        head = content.replace("\n", " ")[:120]
        print(f"─ file {files_processed + 1}/{len(candidates)} · {rel}")
        print(f"  {head}")

        if args.auto_skip:
            choice = "s"
        else:
            try:
                choice = input("  (s)kip / (a)ll / (p)er-line / (q)uit > ").strip().lower()
            except (EOFError, KeyboardInterrupt):
                print("\n(interrupted; queue preserved)")
                remaining.append(entry)
                remaining.extend(candidates[files_processed + 1:])
                rewrite_candidates(remaining)
                return 0

        if choice in ("q", "quit"):
            remaining.append(entry)
            remaining.extend(candidates[files_processed + 1:])
            rewrite_candidates(remaining)
            print(f"(quit; {files_processed} processed · {total_added} added)")
            return 0

        if choice in ("s", "skip"):
            archive_candidate(entry)
            files_processed += 1
            continue

        # Gather candidate lines
        lines = [l.strip() for l in content.splitlines()]
        master_voice = [l for l in lines if _looks_master_voice(l)]

        if not master_voice:
            print("  (no qualifying lines found)")
            archive_candidate(entry)
            files_processed += 1
            continue

        if choice in ("a", "all"):
            for l in master_voice:
                h = hashlib.sha1(l.encode("utf-8")).hexdigest()
                if h in seen:
                    continue
                seen.add(h)
                append_corpus_entry(l, rel)
                total_added += 1
            print(f"  +{len(master_voice)} candidate lines from this file")
            archive_candidate(entry)
            files_processed += 1
            continue

        if choice in ("p", "per-line"):
            for i, l in enumerate(master_voice, 1):
                h = hashlib.sha1(l.encode("utf-8")).hexdigest()
                if h in seen:
                    continue
                print(f"    [{i}/{len(master_voice)}] {l[:120]}")
                try:
                    ans = input("    add? (a/s/q) > ").strip().lower()
                except (EOFError, KeyboardInterrupt):
                    print("\n(interrupted)")
                    remaining.append(entry)
                    remaining.extend(candidates[files_processed + 1:])
                    rewrite_candidates(remaining)
                    return 0
                if ans in ("q", "quit"):
                    remaining.append(entry)
                    remaining.extend(candidates[files_processed + 1:])
                    rewrite_candidates(remaining)
                    return 0
                if ans in ("a", "add", "y", "yes"):
                    seen.add(h)
                    append_corpus_entry(l, rel)
                    total_added += 1
            archive_candidate(entry)
            files_processed += 1
            continue

    rewrite_candidates(remaining)
    print(f"\n+{total_added} entries to corpus · {files_processed} file(s) processed "
          f"· {len(remaining)} still queued")
    return 0


if __name__ == "__main__":
    sys.exit(main())
