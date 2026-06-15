#!/usr/bin/env python3
"""
《finetune training capture》— Log JARVIS / Raphael conversations as training pairs.

Real conversations (user → assistant turns) become the dataset.jsonl for the
next LoRA fine-tune of FlashMoE-20B / JARVIS-1.7B. No fabrication — only
captured real exchanges, with master's manual approval before training.

File flow:
    JARVIS_WORKSPACE/.jarvis/training_candidates.jsonl   ← appended here
    JARVIS_WORKSPACE/.jarvis/training_rejected.jsonl     ← what master nuked
    flashmoe/finetune/dataset.jsonl                       ← official training set

Usage:
    # Append a turn (manually or wired into agent.py)
    python training_capture.py append \\
        --persona raphael --user "解析して" --assistant "《詠唱》..."

    # Bulk review pending candidates (interactive)
    python training_capture.py review

    # Approve a candidate by id → moves to dataset.jsonl
    python training_capture.py approve <id>

    # Reject (moves to training_rejected.jsonl)
    python training_capture.py reject <id>

    # Stats
    python training_capture.py stats
"""
from __future__ import annotations

import argparse
import datetime as _dt
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
JARVIS_DIR = ROOT / ".jarvis"
CANDIDATES = JARVIS_DIR / "training_candidates.jsonl"
REJECTED = JARVIS_DIR / "training_rejected.jsonl"
DATASET = Path("/Users/sou/flashmoe/finetune/dataset.jsonl")

CANDIDATES.parent.mkdir(parents=True, exist_ok=True)


def _now() -> str:
    return _dt.datetime.now().replace(microsecond=0).isoformat()


def _read_jsonl(p: Path) -> list[dict]:
    if not p.exists():
        return []
    return [json.loads(line) for line in p.read_text(encoding="utf-8").splitlines() if line.strip()]


def _append_jsonl(p: Path, entry: dict) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def _write_jsonl(p: Path, entries: list[dict]) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("w", encoding="utf-8") as f:
        for e in entries:
            f.write(json.dumps(e, ensure_ascii=False) + "\n")


def cmd_append(args: argparse.Namespace) -> int:
    if not args.user or not args.assistant:
        print("[capture] both --user and --assistant required", file=sys.stderr)
        return 2
    entry = {
        "id": f"cap-{int(_dt.datetime.now().timestamp())}",
        "persona": args.persona,
        "ts": _now(),
        "approved": False,
        "messages": [
            {"role": "user", "content": args.user},
            {"role": "assistant", "content": args.assistant},
        ],
    }
    _append_jsonl(CANDIDATES, entry)
    print(f"[capture] +1 candidate ({args.persona}, user={len(args.user)}c assistant={len(args.assistant)}c)")
    return 0


def cmd_review(_: argparse.Namespace) -> int:
    cands = _read_jsonl(CANDIDATES)
    if not cands:
        print("(no pending candidates)")
        return 0
    for c in cands:
        if c.get("approved"):
            continue
        print("─" * 60)
        print(f"id: {c.get('id')}  persona: {c.get('persona')}  ts: {c.get('ts')}")
        msgs = c.get("messages", [])
        for m in msgs:
            head = m.get('content', '').replace('\n', ' ')
            if len(head) > 200:
                head = head[:197] + "…"
            print(f"  [{m.get('role')}] {head}")
    print("─" * 60)
    print("Use:  persona training-capture approve <id> | reject <id>")
    return 0


def _move_to(entry: dict, dst: Path) -> None:
    cands = _read_jsonl(CANDIDATES)
    cands = [c for c in cands if c.get("id") != entry.get("id")]
    _write_jsonl(CANDIDATES, cands)
    _append_jsonl(dst, entry)


def _find(cand_id: str) -> dict | None:
    for c in _read_jsonl(CANDIDATES):
        if c.get("id") == cand_id:
            return c
    return None


def cmd_approve(args: argparse.Namespace) -> int:
    entry = _find(args.id)
    if entry is None:
        print(f"[capture] no candidate id {args.id}", file=sys.stderr)
        return 2
    approved = {
        "messages": entry["messages"],
    }
    _move_to(entry, DATASET) if False else None  # candidates file no longer holds it
    # We append a clean dataset entry to dataset.jsonl
    DATASET.parent.mkdir(parents=True, exist_ok=True)
    with DATASET.open("a", encoding="utf-8") as f:
        f.write(json.dumps(approved, ensure_ascii=False) + "\n")
    # Remove from candidates
    cands = [c for c in _read_jsonl(CANDIDATES) if c.get("id") != args.id]
    _write_jsonl(CANDIDATES, cands)
    print(f"[capture] approved → {DATASET}")
    return 0


def cmd_reject(args: argparse.Namespace) -> int:
    entry = _find(args.id)
    if entry is None:
        print(f"[capture] no candidate id {args.id}", file=sys.stderr)
        return 2
    _move_to(entry, REJECTED)
    print(f"[capture] rejected → {REJECTED}")
    return 0


def cmd_stats(_: argparse.Namespace) -> int:
    cands = _read_jsonl(CANDIDATES)
    rej = _read_jsonl(REJECTED)
    ds = []
    if DATASET.exists():
        ds = [line for line in DATASET.read_text(encoding="utf-8").splitlines() if line.strip()]
    print(f"candidates pending : {len(cands)}")
    print(f"rejected (kept)    : {len(rej)}")
    print(f"dataset.jsonl size : {len(ds)} lines")
    print(f"dataset path       : {DATASET}")
    return 0


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)

    a = sub.add_parser("append")
    a.add_argument("--persona", required=True, choices=["raphael", "jarvis"])
    a.add_argument("--user", required=True)
    a.add_argument("--assistant", required=True)

    sub.add_parser("review")

    ap = sub.add_parser("approve")
    ap.add_argument("id")

    rj = sub.add_parser("reject")
    rj.add_argument("id")

    sub.add_parser("stats")

    return p.parse_args()


def main() -> int:
    args = parse_args()
    return {
        "append": cmd_append,
        "review": cmd_review,
        "approve": cmd_approve,
        "reject": cmd_reject,
        "stats": cmd_stats,
    }[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
