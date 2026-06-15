#!/usr/bin/env python3
"""
《第二人格 — アーカイブ整理》— Compact / trim the pending_archive directory.

Walks `.jarvis/pending_archive/` and (a) groups by decision, (b) shows
counts and disk usage, (c) optionally deletes entries older than a cutoff.

The directory grows monotonically as drafts are reviewed. After a few
months of daily use it can reach thousands of files.

Usage:
    persona prune-archive                       # summary only
    persona prune-archive --older-than 30d --dry-run
    persona prune-archive --older-than 30d
    persona prune-archive --decision rejected --older-than 7d
    persona prune-archive --gzip                # compact (not delete) older entries
"""
from __future__ import annotations

import argparse
import datetime as _dt
import gzip
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
ARCHIVE = ROOT / ".jarvis" / "pending_archive"

NAME_RE = re.compile(
    r"^(?P<ts>\d{4}-\d{2}-\d{2}T\d{2}-\d{2}-\d{2})\."
    r"(?P<decision>approved|rejected|edited)\."
)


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


def _human_bytes(n: int) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024:
            return f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} TB"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--older-than", default="",
                    help="Touch only files older than e.g. 30d / 12h")
    ap.add_argument("--decision", default="all",
                    choices=("all", "approved", "rejected", "edited"))
    ap.add_argument("--gzip", action="store_true",
                    help="Compress qualifying entries instead of deleting")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    if not ARCHIVE.exists():
        print("(no pending_archive)")
        return 0

    cutoff = None
    if args.older_than:
        cutoff = _dt.datetime.now() - _parse_duration(args.older_than)

    files = sorted(ARCHIVE.glob("*.draft")) + sorted(ARCHIVE.glob("*.draft.gz"))
    if not files:
        print("(empty pending_archive)")
        return 0

    # Inventory
    counts: dict[str, int] = {}
    bytes_by_dec: dict[str, int] = {}
    qualifying: list[Path] = []
    for f in files:
        st = f.stat()
        m = NAME_RE.match(f.name)
        decision = m.group("decision") if m else "?"
        counts[decision] = counts.get(decision, 0) + 1
        bytes_by_dec[decision] = bytes_by_dec.get(decision, 0) + st.st_size
        if cutoff:
            mtime = _dt.datetime.fromtimestamp(st.st_mtime)
            if mtime >= cutoff:
                continue
        if args.decision != "all" and decision != args.decision:
            continue
        qualifying.append(f)

    print("─ pending_archive ────────────────────────────")
    for d in sorted(counts):
        print(f"  {d:9}  {counts[d]:>5} files   {_human_bytes(bytes_by_dec[d]):>10}")
    print(f"  total      {sum(counts.values()):>5} files   "
          f"{_human_bytes(sum(bytes_by_dec.values())):>10}")
    print("──────────────────────────────────────────────")

    if not args.older_than and not args.gzip:
        return 0

    print(f"{'would' if args.dry_run else 'will'} {'gzip' if args.gzip else 'delete'} "
          f"{len(qualifying)} file(s) matching filters")

    if args.dry_run:
        for f in qualifying[:10]:
            print(f"  {f.name}")
        if len(qualifying) > 10:
            print(f"  …and {len(qualifying) - 10} more")
        return 0

    done = 0
    for f in qualifying:
        try:
            if args.gzip:
                if f.suffix == ".gz":
                    continue
                with f.open("rb") as src, gzip.open(f.with_suffix(".draft.gz"), "wb") as dst:
                    dst.writelines(src)
                f.unlink()
                done += 1
            else:
                f.unlink()
                done += 1
        except Exception as e:
            print(f"  ! {f.name}: {e}", file=sys.stderr)

    print(f"{'gzipped' if args.gzip else 'deleted'} {done}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
