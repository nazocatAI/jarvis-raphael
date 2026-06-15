#!/usr/bin/env python3
"""
《第二人格 — 品質フィードバック》— Collect quality signal on drafts.

After approving / rejecting a draft, the master can attach a verdict
(good / bad / neutral) and an optional reason. These verdicts get written
to a separate JSONL and are used during the next LoRA pass to learn from
both positive and negative examples.

The file flow:
  - .jarvis/feedback.jsonl         ← all verdicts (append-only)
  - .jarvis/pending_archive/...    ← original drafts (referenced by id)

Usage:
    # Record a verdict (no draft id required if you can quote the text)
    persona feedback good   --id <draft-id>            --reason "文体が完全一致"
    persona feedback bad    --id <draft-id>            --reason "敬語が不自然"
    persona feedback neutral --id <draft-id>            --reason "可"

    # Inspect what's collected
    persona feedback list
    persona feedback stats

    # Bulk review (walks recent pending_archive and asks for verdict)
    persona feedback walk
"""
from __future__ import annotations

import argparse
import datetime as _dt
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
FEEDBACK = ROOT / ".jarvis" / "feedback.jsonl"
ARCHIVE = ROOT / ".jarvis" / "pending_archive"

VERDICTS = ("good", "bad", "neutral")


def _now() -> str:
    return _dt.datetime.now().replace(microsecond=0).isoformat()


def _read_all() -> list[dict]:
    out: list[dict] = []
    if not FEEDBACK.exists():
        return out
    for line in FEEDBACK.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            out.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return out


def _append(entry: dict) -> None:
    FEEDBACK.parent.mkdir(parents=True, exist_ok=True)
    with FEEDBACK.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def _find_archive_text(draft_id: str) -> str | None:
    if not ARCHIVE.exists():
        return None
    # Match suffix <id>.draft (filename pattern: <ts>.<decision>.<id>.draft)
    for p in ARCHIVE.glob(f"*.{draft_id}.draft"):
        try:
            return p.read_text(encoding="utf-8")
        except Exception:
            return None
    return None


def cmd_record(args: argparse.Namespace) -> int:
    if args.verdict not in VERDICTS:
        print(f"[feedback] verdict must be one of {VERDICTS}", file=sys.stderr)
        return 2
    if not args.id and not args.text:
        print("[feedback] --id or --text required", file=sys.stderr)
        return 2
    quoted: str | None = None
    if args.id:
        quoted = _find_archive_text(args.id)
    entry = {
        "ts": _now(),
        "verdict": args.verdict,
        "id": args.id or "",
        "reason": args.reason or "",
        "text_excerpt": (args.text or quoted or "")[:240],
    }
    _append(entry)
    label = {"good": "✅", "bad": "❌", "neutral": "·"}[args.verdict]
    print(f"  {label} recorded ({args.verdict}) id={args.id or '(text)'}")
    return 0


def cmd_list(args: argparse.Namespace) -> int:
    entries = _read_all()
    if args.verdict and args.verdict != "all":
        entries = [e for e in entries if e.get("verdict") == args.verdict]
    entries = entries[-args.limit:] if args.limit else entries
    if not entries:
        print("(no feedback yet)")
        return 0
    for e in entries:
        ts = e.get("ts", "")[:19]
        v = e.get("verdict", "?")
        label = {"good": "+", "bad": "-", "neutral": "·"}.get(v, "?")
        eid = e.get("id", "") or "(text)"
        reason = e.get("reason", "")
        head = e.get("text_excerpt", "").replace("\n", " ")[:80]
        print(f"  {ts}  {label} {v:7}  id={eid:30}  {reason or '(no reason)'}")
        if head:
            print(f"           \033[2m{head}\033[0m")
    return 0


def cmd_stats(_: argparse.Namespace) -> int:
    entries = _read_all()
    if not entries:
        print("(no feedback yet)")
        return 0
    by_v: Counter[str] = Counter(e.get("verdict", "?") for e in entries)
    by_id_count = len({e.get("id", "") for e in entries if e.get("id")})
    print(f"total feedback: {len(entries)}")
    print(f"  good    : {by_v['good']}")
    print(f"  bad     : {by_v['bad']}")
    print(f"  neutral : {by_v['neutral']}")
    print(f"unique drafts rated: {by_id_count}")
    if entries:
        first = entries[0].get("ts", "")[:19]
        last = entries[-1].get("ts", "")[:19]
        print(f"range: {first} … {last}")
    if by_v["good"] + by_v["bad"] > 0:
        positive_rate = by_v["good"] / (by_v["good"] + by_v["bad"])
        print(f"positive rate: {positive_rate:.0%}")
    return 0


def cmd_walk(_: argparse.Namespace) -> int:
    """Interactive bulk review: walk archive, ask verdict for each."""
    if not ARCHIVE.exists():
        print("(no pending_archive — nothing to walk)")
        return 0
    drafts = sorted(ARCHIVE.glob("*.draft"), key=lambda p: p.stat().st_mtime, reverse=True)
    if not drafts:
        print("(empty pending_archive)")
        return 0
    seen_ids = {e.get("id") for e in _read_all() if e.get("id")}
    todo = []
    for p in drafts:
        # Extract id from filename pattern <ts>.<decision>.<id>.draft
        stem = p.stem
        parts = stem.split(".", 2)
        draft_id = parts[2] if len(parts) >= 3 else stem
        if draft_id in seen_ids:
            continue
        todo.append((p, draft_id))
    if not todo:
        print("(all archived drafts already have feedback)")
        return 0
    print(f"{len(todo)} unrated drafts in archive. (g)ood / (b)ad / (n)eutral / (s)kip / (q)uit")
    for p, draft_id in todo:
        print()
        print("=" * 70)
        body = p.read_text(encoding="utf-8")[:1000]
        print(body)
        print("-" * 70)
        try:
            ans = input(f"  id={draft_id}  verdict? > ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            print("\n(interrupted)")
            return 0
        if ans in ("q", "quit"):
            return 0
        if ans in ("s", "skip", ""):
            continue
        verdict = {"g": "good", "b": "bad", "n": "neutral"}.get(ans[0])
        if not verdict:
            print("  (not recognized)")
            continue
        try:
            reason = input("  reason (optional)? > ").strip()
        except (EOFError, KeyboardInterrupt):
            reason = ""
        _append({
            "ts": _now(),
            "verdict": verdict,
            "id": draft_id,
            "reason": reason,
            "text_excerpt": body[:240],
        })
        label = {"good": "+", "bad": "-", "neutral": "·"}[verdict]
        print(f"  {label} recorded")
    return 0


def parse_args() -> argparse.Namespace:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    for v in VERDICTS:
        s = sub.add_parser(v)
        s.add_argument("--id", default="", help="Draft id in pending_archive/")
        s.add_argument("--text", default="", help="Inline excerpt if id unknown")
        s.add_argument("--reason", default="")
        s.set_defaults(verdict=v)

    lst = sub.add_parser("list")
    lst.add_argument("--verdict", default="all",
                     choices=("all", "good", "bad", "neutral"))
    lst.add_argument("--limit", type=int, default=20)

    sub.add_parser("stats")
    sub.add_parser("walk")

    return ap.parse_args()


def main() -> int:
    args = parse_args()
    if args.cmd in VERDICTS:
        return cmd_record(args)
    return {
        "list": cmd_list,
        "stats": cmd_stats,
        "walk": cmd_walk,
    }[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
