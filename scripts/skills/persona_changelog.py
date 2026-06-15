#!/usr/bin/env python3
"""
《第二人格 — CHANGELOG 閲覧》— View CHANGELOG.md sections from the CLI.

Usage:
    persona changelog                # latest 3 versions
    persona changelog --limit 10
    persona changelog --version 1.4.0
    persona changelog --since 1.0.0   # everything 1.0.0 and newer
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
CHANGELOG = ROOT / "CHANGELOG.md"

VERSION_HEADER = re.compile(r"^## \[(\d+\.\d+\.\d+(?:[-+][\w.]+)?)\](.*)$")


def parse() -> list[dict]:
    if not CHANGELOG.exists():
        return []
    sections: list[dict] = []
    current: dict | None = None
    for line in CHANGELOG.read_text(encoding="utf-8").splitlines():
        m = VERSION_HEADER.match(line)
        if m:
            if current:
                sections.append(current)
            current = {
                "version": m.group(1),
                "header": line,
                "lines": [],
            }
            continue
        if current:
            current["lines"].append(line)
    if current:
        sections.append(current)
    return sections


def _vkey(v: str) -> tuple[int, ...]:
    head = v.split("-")[0].split("+")[0]
    return tuple(int(x) for x in head.split("."))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--limit", type=int, default=3)
    ap.add_argument("--version", default="", help="Show only this exact version")
    ap.add_argument("--since", default="", help="Show this version and newer")
    args = ap.parse_args()

    sections = parse()
    if not sections:
        print("(no CHANGELOG)")
        return 0

    if args.version:
        sections = [s for s in sections if s["version"] == args.version]
        if not sections:
            print(f"(no entry for version {args.version})")
            return 0
    elif args.since:
        try:
            cutoff = _vkey(args.since)
        except ValueError:
            print(f"[changelog] bad version: {args.since}", file=sys.stderr)
            return 2
        sections = [s for s in sections if _vkey(s["version"]) >= cutoff]
    else:
        sections = sections[:args.limit]

    for s in sections:
        # Color the header amber-ish via ANSI
        if sys.stdout.isatty():
            print(f"\033[33m{s['header']}\033[0m")
        else:
            print(s["header"])
        for line in s["lines"]:
            # Highlight sub-headers (### Added etc.)
            if line.startswith("### ") and sys.stdout.isatty():
                print(f"\033[1m{line}\033[0m")
            else:
                print(line)
        print()

    return 0


if __name__ == "__main__":
    sys.exit(main())
