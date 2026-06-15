#!/usr/bin/env python3
"""
《第二人格 — コーパス品質スコア》— Score each entry on its training value.

Heuristics (all simple, stdlib only):
  - Length signal — too short or too long is penalized
  - Lexical diversity — unique chars / total chars
  - Redundancy — penalty if near-duplicate of another entry (char-bigram overlap)
  - Domain breadth — bonus if entry covers a topic underrepresented in the corpus
  - Source diversity — slight penalty for over-concentration in one source

Output:
  - Tabular per-entry: id / score / source / tone / first 60 chars
  - Bottom-N candidates for review/removal
  - Cluster summary by source/tone

Usage:
    persona corpus score                       # full report
    persona corpus score --bottom 5            # only bottom 5
    persona corpus score --json
    persona corpus score --suggest-remove       # output remove candidates only
"""
from __future__ import annotations

import argparse
import json
import math
import statistics
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
CORPUS = ROOT / ".jarvis" / "persona_corpus.jsonl"

# Length sweet spot
MIN_OK = 10
MAX_OK = 240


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
    # Also ascii word pairs
    words = [w for w in "".join(c if c.isalnum() else " " for c in s).split()]
    for i in range(len(words) - 1):
        out.add(words[i] + " " + words[i+1])
    return out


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


def score(entries: list[dict]) -> list[dict]:
    if not entries:
        return []

    # Pre-compute bigram sets
    bg_cache = [_bigrams(e.get("text", "")) for e in entries]
    source_counts = Counter(e.get("source", "?") for e in entries)
    n = len(entries)

    out: list[dict] = []
    for i, e in enumerate(entries):
        text = e.get("text", "")
        length = len(text)

        # 1. Length signal — bell-curve around MIN_OK..MAX_OK
        if length < MIN_OK:
            len_score = length / MIN_OK
        elif length > MAX_OK:
            # Soft penalty
            over = length - MAX_OK
            len_score = max(0.1, 1.0 - over / 400)
        else:
            len_score = 1.0

        # 2. Lexical diversity (unique chars / total)
        if length > 0:
            diversity = len(set(text)) / length
        else:
            diversity = 0
        # Normalize: typical Japanese sentence diversity 0.5-0.9
        div_score = min(1.0, diversity / 0.7)

        # 3. Redundancy — penalty if max overlap with another entry is high
        bg = bg_cache[i]
        max_overlap = 0.0
        for j, other_bg in enumerate(bg_cache):
            if j == i or not bg or not other_bg:
                continue
            inter = len(bg & other_bg)
            denom = max(len(bg), len(other_bg))
            if denom == 0:
                continue
            overlap = inter / denom
            if overlap > max_overlap:
                max_overlap = overlap
        redundancy_penalty = max_overlap  # 0..1
        red_score = 1.0 - redundancy_penalty

        # 4. Source diversity — slight reward for under-represented sources
        src = e.get("source", "?")
        src_share = source_counts[src] / n
        # If a source covers > 50% of corpus, penalize entries from it slightly
        if src_share > 0.5:
            src_score = 1.0 - (src_share - 0.5)
        else:
            src_score = 1.0

        # Aggregate: weighted average
        composite = (
            0.30 * len_score +
            0.30 * div_score +
            0.30 * red_score +
            0.10 * src_score
        )

        out.append({
            "_line": e.get("_line"),
            "source": src,
            "tone": e.get("tone", "?"),
            "text": text,
            "len": length,
            "len_score": round(len_score, 3),
            "diversity": round(div_score, 3),
            "redundancy_penalty": round(redundancy_penalty, 3),
            "src_score": round(src_score, 3),
            "score": round(composite, 3),
        })
    return out


def render_table(rows: list[dict], limit: int = 0) -> str:
    if not rows:
        return "(no entries)"
    if limit:
        rows = rows[:limit]
    L = []
    L.append("─ corpus score ─────────────────────────────────")
    L.append(f"{'score':>5}  {'len':>4}  {'div':>4}  {'red':>4}  "
             f"{'source':10}  text")
    L.append("─" * 70)
    for r in rows:
        text_head = r["text"].replace("\n", " ")[:50]
        if len(r["text"]) > 50:
            text_head += "…"
        L.append(
            f"{r['score']:>5.2f}  {r['len']:>4}  {r['diversity']:>4.2f}  "
            f"{r['redundancy_penalty']:>4.2f}  {r['source']:10}  {text_head}"
        )
    L.append("─────────────────────────────────────────────────")
    return "\n".join(L)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--bottom", type=int, default=0,
                    help="Show only worst N entries")
    ap.add_argument("--top", type=int, default=0,
                    help="Show only best N entries")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--suggest-remove", action="store_true",
                    help="Print only entries whose score < 0.4 (candidates for removal)")
    ap.add_argument("--threshold", type=float, default=0.4)
    args = ap.parse_args()

    entries = load()
    if not entries:
        print("(no corpus)")
        return 0
    scored = score(entries)

    if args.suggest_remove:
        weak = [r for r in scored if r["score"] < args.threshold]
        if args.json:
            print(json.dumps(weak, ensure_ascii=False, indent=2))
        else:
            print(f"# {len(weak)} entries below threshold {args.threshold}")
            for r in sorted(weak, key=lambda r: r["score"]):
                print(f"  line {r['_line']:>3}  score={r['score']}  "
                      f"{r['text'][:60]}")
        return 0

    if args.bottom:
        scored.sort(key=lambda r: r["score"])
        rows = scored
    elif args.top:
        scored.sort(key=lambda r: -r["score"])
        rows = scored
    else:
        scored.sort(key=lambda r: -r["score"])
        rows = scored

    if args.json:
        print(json.dumps(rows[:args.bottom or args.top or len(rows)],
                          ensure_ascii=False, indent=2))
        return 0

    print(render_table(rows, args.bottom or args.top))

    # Summary
    if not args.bottom and not args.top:
        scores = [r["score"] for r in scored]
        print()
        print(f"summary: {len(scored)} entries · "
              f"mean={statistics.mean(scores):.2f} · "
              f"median={statistics.median(scores):.2f} · "
              f"min={min(scores):.2f} · max={max(scores):.2f}")
        weak = [r for r in scored if r["score"] < 0.4]
        if weak:
            print(f"  → {len(weak)} below 0.4 (run --suggest-remove for details)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
