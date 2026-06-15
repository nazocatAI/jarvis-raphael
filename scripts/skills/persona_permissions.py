#!/usr/bin/env python3
"""
《第二人格 — 許可申請レビュー》— Review and decide on autonomy permission requests.

When a persona's autonomous action is classified medium-risk, it lands as a
text file in `.jarvis/permission_requests/`. This skill walks them and lets
master approve / reject / defer interactively.

Approval semantics:
  - approve  → archives the request to `permission_requests/archive/approved/`
               and (best-effort) writes an audit hint suggesting how master
               can execute the action manually.
  - reject   → archives to `permission_requests/archive/rejected/`
  - defer    → leaves the file in place
  - delete   → permanently removes (use sparingly)

Usage:
    persona permissions                # interactive walk
    persona permissions --list         # list without prompting
    persona permissions --json
    persona permissions --approve <filename>
    persona permissions --reject <filename>
"""
from __future__ import annotations

import argparse
import datetime as _dt
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
PERMISSION_REQUESTS = ROOT / ".jarvis" / "permission_requests"
ARCHIVE_BASE = PERMISSION_REQUESTS / "archive"


def list_pending() -> list[Path]:
    if not PERMISSION_REQUESTS.exists():
        return []
    return sorted(p for p in PERMISSION_REQUESTS.glob("*.txt") if p.is_file())


def archive_to(category: str, src: Path) -> Path:
    target_dir = ARCHIVE_BASE / category
    target_dir.mkdir(parents=True, exist_ok=True)
    ts = _dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    dst = target_dir / f"{ts}.{src.name}"
    src.rename(dst)
    return dst


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--approve", default="", metavar="FILENAME")
    ap.add_argument("--reject", default="", metavar="FILENAME")
    args = ap.parse_args()

    if args.approve:
        target = PERMISSION_REQUESTS / args.approve
        if not target.exists():
            print(f"[permissions] no such request: {args.approve}", file=sys.stderr)
            return 2
        dst = archive_to("approved", target)
        print(f"  ✓ approved → {dst}")
        return 0

    if args.reject:
        target = PERMISSION_REQUESTS / args.reject
        if not target.exists():
            print(f"[permissions] no such request: {args.reject}", file=sys.stderr)
            return 2
        dst = archive_to("rejected", target)
        print(f"  ✓ rejected → {dst}")
        return 0

    pending = list_pending()

    if args.json:
        out = []
        for p in pending:
            out.append({"file": p.name,
                        "body": p.read_text(encoding="utf-8", errors="replace")})
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return 0

    if not pending:
        print("(no permission requests pending)")
        return 0

    if args.list:
        for p in pending:
            print(f"  {p.name}")
        print(f"{len(pending)} pending")
        return 0

    # Interactive walk
    print(f"{len(pending)} pending permission request(s)")
    for p in pending:
        print()
        print("─" * 70)
        print(p.name)
        print("─" * 70)
        print(p.read_text(encoding="utf-8", errors="replace"))
        while True:
            try:
                ans = input("(a)pprove / (r)eject / (d)efer / (D)elete / (q)uit > ").strip()
            except (EOFError, KeyboardInterrupt):
                return 0
            if ans in ("q", "Q", "quit"):
                return 0
            if ans in ("a", "approve"):
                archive_to("approved", p)
                print("  → approved")
                break
            if ans in ("r", "reject"):
                archive_to("rejected", p)
                print("  → rejected")
                break
            if ans in ("d", "defer"):
                print("  → deferred (left in place)")
                break
            if ans == "D":
                p.unlink()
                print("  → deleted")
                break
            print("  (a/r/d/D/q)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
