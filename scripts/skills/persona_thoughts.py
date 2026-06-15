#!/usr/bin/env python3
"""
《第二人格 — 思考閲覧》— View the autonomy thought stream.

Shows recent autonomous thoughts from Raphael and JARVIS, with filtering
by persona, thought type, time range, or actionability.

Usage:
    persona thoughts                              # last 20
    persona thoughts --tail 50
    persona thoughts --persona raphael
    persona thoughts --type proposal              # only actionable proposals
    persona thoughts --actionable                  # only those with action_for_master
    persona thoughts --since 24h
    persona thoughts --json
"""
from __future__ import annotations

import argparse
import datetime as _dt
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
LOG = ROOT / ".jarvis" / "autonomy_log.jsonl"
PENDING_THOUGHTS = ROOT / ".jarvis" / "pending_thoughts"


def _parse_duration(s: str) -> _dt.timedelta:
    m = re.match(r"^(\d+)([dhmw])$", s.strip())
    if not m:
        raise ValueError(f"bad duration: {s}")
    n = int(m.group(1))
    return {
        "d": _dt.timedelta(days=n),
        "h": _dt.timedelta(hours=n),
        "m": _dt.timedelta(minutes=n),
        "w": _dt.timedelta(weeks=n),
    }[m.group(2)]


def load() -> list[dict]:
    if not LOG.exists():
        return []
    out: list[dict] = []
    for line in LOG.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            out.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--tail", type=int, default=20)
    ap.add_argument("--persona", default="all",
                    choices=("all", "raphael", "jarvis"))
    ap.add_argument("--type", default="all",
                    help="Filter by thought type (observation/analysis/proposal/memory_write/alert/silence/raw)")
    ap.add_argument("--actionable", action="store_true",
                    help="Only show thoughts with action_for_master != none")
    ap.add_argument("--since", default="")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--pending", action="store_true",
                    help="Show pending_thoughts/ instead of full log")
    args = ap.parse_args()

    if args.pending:
        if not PENDING_THOUGHTS.exists():
            print("(no pending_thoughts/)")
            return 0
        files = sorted(PENDING_THOUGHTS.glob("*.txt"))
        if not files:
            print("(empty pending_thoughts/)")
            return 0
        for f in files[-args.tail:]:
            print(f"─ {f.name} " + "─" * (60 - len(f.name)))
            print(f.read_text(encoding="utf-8"))
            print()
        return 0

    items = load()
    if args.persona != "all":
        items = [e for e in items if e.get("persona") == args.persona]
    if args.type != "all":
        items = [e for e in items if e.get("thought_type") == args.type]
    if args.actionable:
        items = [e for e in items
                 if e.get("action_for_master") not in ("none", "", "n/a", None)]
    if args.since:
        cutoff = _dt.datetime.now() - _parse_duration(args.since)
        items2 = []
        for e in items:
            try:
                ts = _dt.datetime.fromisoformat((e.get("ts") or "")[:19])
            except Exception:
                continue
            if ts >= cutoff:
                items2.append(e)
        items = items2

    items = items[-args.tail:] if args.tail else items

    if args.json:
        print(json.dumps(items, ensure_ascii=False, indent=2))
        return 0

    if not items:
        print("(no thoughts match filter)")
        return 0

    for e in items:
        ts = (e.get("ts") or "")[:19]
        persona = e.get("persona", "?")
        tt = e.get("thought_type", "?")
        summary = (e.get("summary") or "").replace("\n", " ")
        action = e.get("action_for_master") or ""
        conf = e.get("confidence") or ""
        marker = "★" if action and action not in ("none", "", "n/a") else " "
        print(f"  {marker} {ts}  [{persona:7}/{tt:14}]  {summary[:80]}")
        if action and action not in ("none", "", "n/a"):
            print(f"      → action: {action[:80]}")
    print()
    print(f"{len(items)} thought(s)" +
          (f" (filtered)" if any([args.persona != "all", args.type != "all",
                                  args.actionable, args.since]) else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
