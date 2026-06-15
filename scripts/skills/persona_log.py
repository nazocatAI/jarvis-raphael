#!/usr/bin/env python3
"""
《第二人格 — ログ閲覧》— Tail / filter / paginate the watch_loop log.

Usage:
    persona log                    # last 50 lines
    persona log --tail 200
    persona log --follow            # tail -f
    persona log --since 1h          # only lines newer than 1h ago
    persona log --grep "smoke"      # filter
    persona log --json              # one event per line as JSON
"""
from __future__ import annotations

import argparse
import datetime as _dt
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
LOG_PATHS = {
    "watch": ROOT / ".jarvis" / "watch.log",
    "watch-stdout": ROOT / ".jarvis" / "watch.stdout.log",
    "watch-stderr": ROOT / ".jarvis" / "watch.stderr.log",
    "backup-stdout": ROOT / ".jarvis" / "backup.stdout.log",
    "backup-stderr": ROOT / ".jarvis" / "backup.stderr.log",
}

TS_RE = re.compile(r"^\[(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})\]\s+(.*)$")


def _parse_duration(s: str) -> _dt.timedelta:
    m = re.match(r"^(\d+)([dhmws])$", s.strip())
    if not m:
        raise ValueError(f"bad duration: {s}")
    n = int(m.group(1))
    return {
        "d": _dt.timedelta(days=n),
        "h": _dt.timedelta(hours=n),
        "m": _dt.timedelta(minutes=n),
        "w": _dt.timedelta(weeks=n),
        "s": _dt.timedelta(seconds=n),
    }[m.group(2)]


def _read_lines(path: Path) -> list[str]:
    if not path.exists():
        return []
    return path.read_text(encoding="utf-8", errors="replace").splitlines()


def _filter(lines: list[str], since: _dt.datetime | None,
            grep: re.Pattern | None) -> list[str]:
    out = []
    for line in lines:
        if grep and not grep.search(line):
            continue
        if since:
            m = TS_RE.match(line)
            if m:
                try:
                    ts = _dt.datetime.strptime(m.group(1), "%Y-%m-%d %H:%M:%S")
                except ValueError:
                    ts = None
                if ts and ts < since:
                    continue
        out.append(line)
    return out


def _render(line: str, as_json: bool, color: bool) -> str:
    if as_json:
        m = TS_RE.match(line)
        import json as _json
        if m:
            return _json.dumps({"ts": m.group(1), "msg": m.group(2)},
                                ensure_ascii=False)
        return _json.dumps({"raw": line}, ensure_ascii=False)
    if not color:
        return line
    # Subtle highlight for keywords
    if "error" in line.lower() or "fail" in line.lower():
        return f"\033[31m{line}\033[0m"
    if "warn" in line.lower():
        return f"\033[33m{line}\033[0m"
    if "→ draft saved" in line:
        return f"\033[32m{line}\033[0m"
    return line


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--source", default="watch", choices=list(LOG_PATHS))
    ap.add_argument("--tail", type=int, default=50)
    ap.add_argument("--follow", "-f", action="store_true")
    ap.add_argument("--since", default="", help="e.g. 1h / 30m / 7d")
    ap.add_argument("--grep", default="")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--no-color", action="store_true")
    args = ap.parse_args()

    path = LOG_PATHS[args.source]
    if not path.exists():
        print(f"(no log at {path})", file=sys.stderr)
        return 0

    since: _dt.datetime | None = None
    if args.since:
        since = _dt.datetime.now() - _parse_duration(args.since)
    grep = re.compile(args.grep) if args.grep else None
    color = sys.stdout.isatty() and not args.no_color

    if args.follow:
        # Tail -f style — print existing tail then watch for new lines
        existing = _read_lines(path)
        recent = _filter(existing[-args.tail:], since, grep)
        for line in recent:
            print(_render(line, args.json, color))
        with path.open("r", encoding="utf-8", errors="replace") as f:
            f.seek(0, 2)  # end
            while True:
                line = f.readline()
                if line:
                    line = line.rstrip("\n")
                    if grep and not grep.search(line):
                        continue
                    print(_render(line, args.json, color), flush=True)
                else:
                    try:
                        time.sleep(0.5)
                    except KeyboardInterrupt:
                        return 0
    else:
        lines = _read_lines(path)
        lines = _filter(lines, since, grep)
        lines = lines[-args.tail:] if args.tail else lines
        for line in lines:
            print(_render(line, args.json, color))
    return 0


if __name__ == "__main__":
    sys.exit(main())
