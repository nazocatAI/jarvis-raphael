#!/usr/bin/env python3
"""
《第二人格 — コーパス重複除去》— Find and optionally remove near-duplicate
entries in persona_corpus.

Uses the same char-bigram Jaccard similarity as `persona corpus score`. When
two entries exceed the similarity threshold, the SHORTER one is flagged for
removal (the longer one carries more signal).

Modes:
  - default: list duplicate pairs above threshold
  - --interactive: walk pairs, ask "keep/discard which"
  - --auto: drop the shorter half of every pair automatically
  - --dry-run: print plan without writing

Usage:
    persona corpus dedupe                       # list pairs above 0.6 similarity
    persona corpus dedupe --threshold 0.8
    persona corpus dedupe --auto --dry-run
    persona corpus dedupe --auto                # do it
    persona corpus dedupe --interactive
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
CORPUS = ROOT / ".jarvis" / "persona_corpus.jsonl"


def _is_japanese(c: str) -> bool:
    return ("一" <= c <= "鿿") or ("ぁ" <= c <= "ゟ") or ("゠" <= c <= "ヿ")


def _bigrams(text: str) -> set[str]:
    out: set[str] = set()
    s = text
    i = 0
    while i < len(s) - 1:
        if _is_japanese(s[i]):
            out.add(s[i:i+2])
        i += 1
    words = [w for w in "".join(c if c.isalnum() else " " for c in s).split()]
    for i in range(len(words) - 1):
        out.add(f"{words[i]} {words[i+1]}")
    return out


def _jaccard(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    inter = len(a & b)
    union = len(a | b)
    return inter / union if union > 0 else 0.0


def load() -> list[dict]:
    if not CORPUS.exists():
        return []
    entries: list[dict] = []
    for i, line in enumerate(CORPUS.read_text(encoding="utf-8").splitlines()):
        line = line.strip()
        if not line:
            continue
        try:
            e = json.loads(line)
        except json.JSONDecodeError:
            continue
        e["_line"] = i + 1
        entries.append(e)
    return entries


def find_pairs(entries: list[dict], threshold: float) -> list[tuple[float, dict, dict]]:
    """Return (similarity, longer_entry, shorter_entry) tuples sorted by similarity desc."""
    bg = [(_bigrams(e.get("text", "")), e) for e in entries]
    pairs: list[tuple[float, dict, dict]] = []
    for i in range(len(bg)):
        ba, ea = bg[i]
        for j in range(i + 1, len(bg)):
            bb, eb = bg[j]
            sim = _jaccard(ba, bb)
            if sim >= threshold:
                # Longer first
                if len(ea.get("text", "")) >= len(eb.get("text", "")):
                    pairs.append((sim, ea, eb))
                else:
                    pairs.append((sim, eb, ea))
    pairs.sort(key=lambda r: -r[0])
    return pairs


def write_filtered(entries: list[dict], drop_lines: set[int]) -> tuple[int, int]:
    keep: list[str] = []
    for e in entries:
        if e.get("_line") in drop_lines:
            continue
        clean = {k: v for k, v in e.items() if not k.startswith("_")}
        keep.append(json.dumps(clean, ensure_ascii=False))
    backup = CORPUS.with_suffix(".jsonl.bak")
    backup.write_text(CORPUS.read_text(encoding="utf-8"), encoding="utf-8")
    CORPUS.write_text("\n".join(keep) + ("\n" if keep else ""), encoding="utf-8")
    return len(keep), len(entries) - len(keep)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--threshold", type=float, default=0.6)
    ap.add_argument("--auto", action="store_true",
                    help="Auto-drop shorter entries above threshold")
    ap.add_argument("--interactive", action="store_true",
                    help="Walk each pair and decide which to keep")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    entries = load()
    if not entries:
        print("(no corpus)")
        return 0

    pairs = find_pairs(entries, args.threshold)
    if not pairs:
        print(f"(no pairs at threshold ≥ {args.threshold})")
        return 0

    if args.json:
        out = []
        for sim, longer, shorter in pairs:
            out.append({
                "similarity": round(sim, 3),
                "longer_line": longer["_line"],
                "shorter_line": shorter["_line"],
                "longer_text": longer.get("text", ""),
                "shorter_text": shorter.get("text", ""),
            })
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return 0

    print(f"# {len(pairs)} pair(s) at threshold ≥ {args.threshold}")
    print(f"#   (line A is the longer, line B is shorter)")
    print()
    drop: set[int] = set()
    for sim, longer, shorter in pairs:
        print(f"  similarity={sim:.2f}")
        print(f"    keep   line {longer['_line']}: {longer.get('text', '')[:80]}")
        print(f"    drop?  line {shorter['_line']}: {shorter.get('text', '')[:80]}")
        if args.interactive:
            try:
                ans = input(f"    (k)eep / (d)rop short / (s)kip / (q)uit > ").strip().lower()
            except (EOFError, KeyboardInterrupt):
                return 0
            if ans in ("q", "quit"):
                break
            if ans in ("d", "drop"):
                drop.add(shorter["_line"])
                print("    → marked drop")
            else:
                print("    → kept")
        elif args.auto:
            drop.add(shorter["_line"])
        print()

    if not drop:
        return 0

    if args.dry_run:
        print(f"\n# dry-run: would drop {len(drop)} entries")
        return 0

    kept, dropped = write_filtered(entries, drop)
    print(f"\n# wrote {kept} entries · dropped {dropped} · backup at {CORPUS.with_suffix('.jsonl.bak')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
