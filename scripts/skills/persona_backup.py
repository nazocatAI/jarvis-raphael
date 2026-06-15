#!/usr/bin/env python3
"""
《第二人格 — バックアップ》— rsync JARVIS_WORKSPACE to /Volumes/2 with timestamp.

Skips node_modules, .next, .git, tsconfig.tsbuildinfo, *.uuid by default.

Usage:
    persona backup                       # default: /Volumes/2/JARVIS_BACKUP/<ts>
    persona backup --dst ~/MyBackups     # different destination root
    persona backup --include-git         # keep .git too
    persona backup --list                # list existing backups
    persona backup --prune-older-than 7d # delete backups older than N days
"""
from __future__ import annotations

import argparse
import datetime as _dt
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
DEFAULT_DST = Path("/Volumes/2/JARVIS_BACKUP")

DEFAULT_EXCLUDES = [
    "node_modules", ".next", ".git", "tsconfig.tsbuildinfo", "*.uuid",
]


def _ts() -> str:
    return _dt.datetime.now().strftime("%Y%m%d_%H%M%S")


def _parse_duration(s: str) -> _dt.timedelta:
    m = re.match(r"^(\d+)([dhmw])$", s.strip())
    if not m:
        raise ValueError(f"bad duration: {s}")
    n = int(m.group(1))
    unit = m.group(2)
    return {
        "d": _dt.timedelta(days=n),
        "h": _dt.timedelta(hours=n),
        "m": _dt.timedelta(minutes=n),
        "w": _dt.timedelta(weeks=n),
    }[unit]


def cmd_backup(args: argparse.Namespace) -> int:
    dst_root = Path(args.dst).expanduser()
    if not dst_root.parent.exists():
        print(f"[backup] parent of {dst_root} does not exist", file=sys.stderr)
        return 2
    dst = dst_root / f"JARVIS_WORKSPACE_{_ts()}"
    dst.mkdir(parents=True, exist_ok=True)

    excludes = list(DEFAULT_EXCLUDES)
    if args.include_git:
        excludes = [e for e in excludes if e != ".git"]

    cmd = ["rsync", "-a", "--stats"]
    for ex in excludes:
        cmd.extend(["--exclude", ex])
    cmd.extend([str(ROOT) + "/", str(dst) + "/"])

    print(f"[backup] {ROOT} → {dst}")
    print(f"[backup] excludes: {excludes}")
    rc = subprocess.run(cmd).returncode
    if rc != 0:
        print(f"[backup] rsync exit {rc}", file=sys.stderr)
        return rc
    size = subprocess.check_output(["du", "-sh", str(dst)], text=True).strip()
    print(f"[backup] ✓ {size}")
    return 0


def cmd_list(args: argparse.Namespace) -> int:
    dst_root = Path(args.dst).expanduser()
    if not dst_root.exists():
        print(f"(no backups at {dst_root})")
        return 0
    backups = sorted(dst_root.glob("JARVIS_WORKSPACE_*"))
    if not backups:
        print(f"(no backups in {dst_root})")
        return 0
    for b in backups:
        try:
            size = subprocess.check_output(["du", "-sh", str(b)], text=True).split()[0]
        except Exception:
            size = "?"
        mtime = _dt.datetime.fromtimestamp(b.stat().st_mtime).isoformat(timespec="seconds")
        print(f"  {b.name}   {size:>8}   {mtime}")
    print(f"total: {len(backups)} backups in {dst_root}")
    return 0


def cmd_prune(args: argparse.Namespace) -> int:
    if not args.prune_older_than:
        print("[backup] --prune-older-than requires a duration like 7d", file=sys.stderr)
        return 2
    cutoff = _dt.datetime.now() - _parse_duration(args.prune_older_than)
    dst_root = Path(args.dst).expanduser()
    deleted = 0
    for b in sorted(dst_root.glob("JARVIS_WORKSPACE_*")):
        mtime = _dt.datetime.fromtimestamp(b.stat().st_mtime)
        if mtime < cutoff:
            if args.dry_run:
                print(f"  would delete {b.name}  ({mtime.isoformat(timespec='seconds')})")
            else:
                shutil.rmtree(b)
                print(f"  deleted {b.name}")
            deleted += 1
    print(f"[backup] {'would delete' if args.dry_run else 'deleted'} {deleted}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dst", default=str(DEFAULT_DST))
    ap.add_argument("--include-git", action="store_true")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--prune-older-than", default="",
                    help="Delete backups older than e.g. 7d / 24h / 2w")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    if args.list:
        return cmd_list(args)
    if args.prune_older_than:
        return cmd_prune(args)
    return cmd_backup(args)


if __name__ == "__main__":
    sys.exit(main())
