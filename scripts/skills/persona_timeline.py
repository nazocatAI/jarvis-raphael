#!/usr/bin/env python3
"""
《第二人格 — 履歴可視化》— ASCII timeline of CHANGELOG.

Walks CHANGELOG.md and renders each version as a vertical timeline node
with date, version, headline, and the count of bullet entries in that
section. Useful when introducing the project to others.

Usage:
    persona timeline                 # full timeline
    persona timeline --limit 10      # last 10 versions
    persona timeline --json          # for tooling
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
CHANGELOG = ROOT / "CHANGELOG.md"

VERSION_RE = re.compile(r"^## \[(\d+\.\d+\.\d+)\] — (\d{4}-\d{2}-\d{2})")
SECTION_RE = re.compile(r"^### (.+)$")


def parse() -> list[dict]:
    if not CHANGELOG.exists():
        return []
    sections: list[dict] = []
    cur: dict | None = None
    for line in CHANGELOG.read_text(encoding="utf-8").splitlines():
        m = VERSION_RE.match(line)
        if m:
            if cur:
                sections.append(cur)
            cur = {
                "version": m.group(1),
                "date": m.group(2),
                "sections": [],
                "headline": "",
                "bullets": 0,
            }
            continue
        if not cur:
            continue
        sm = SECTION_RE.match(line)
        if sm:
            cur["sections"].append(sm.group(1))
            if not cur["headline"]:
                cur["headline"] = sm.group(1)
            continue
        if line.startswith("- "):
            cur["bullets"] += 1
    if cur:
        sections.append(cur)
    return sections


def render(items: list[dict], use_color: bool) -> str:
    if not items:
        return "(no CHANGELOG)"
    AMBER = "\033[33m" if use_color else ""
    DIM = "\033[2m" if use_color else ""
    BOLD = "\033[1m" if use_color else ""
    OFF = "\033[0m" if use_color else ""

    L = []
    L.append(f"{AMBER}─ JARVIS Second-Self · Timeline ─{OFF}")
    L.append("")
    for i, it in enumerate(items):
        last = i == len(items) - 1
        glyph = f"{AMBER}◆{OFF}"
        stem = "│" if not last else " "
        L.append(f"  {glyph}  {BOLD}v{it['version']}{OFF}   {DIM}{it['date']}{OFF}")
        if it.get("headline"):
            L.append(f"  {stem}      {it['headline']}")
        if it["bullets"]:
            L.append(f"  {stem}      {DIM}{it['bullets']} entries{OFF}")
        if not last:
            L.append(f"  {DIM}{stem}{OFF}")
    L.append("")
    L.append(f"  {DIM}total: {len(items)} versions{OFF}")
    L.append(f"{AMBER}─────────────────────────────────{OFF}")
    return "\n".join(L)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--limit", type=int, default=0,
                    help="Show only the most recent N versions")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--no-color", action="store_true")
    args = ap.parse_args()

    items = parse()
    if args.limit:
        items = items[:args.limit]

    if args.json:
        print(json.dumps(items, ensure_ascii=False, indent=2))
        return 0

    color_on = sys.stdout.isatty() and not args.no_color
    print(render(items, color_on))
    return 0


if __name__ == "__main__":
    sys.exit(main())
