#!/usr/bin/env python3
"""
《第二人格 — アンインストール》— Clean removal of launchd agents and
runtime state without touching code, prompts, or backups.

What gets removed by default:
  - ~/Library/LaunchAgents/ai.jarvis.*.plist
  - launchctl bootout for ai.jarvis.*
  - .jarvis/STOP file (if present)
  - .jarvis/watch.{stdout,stderr,log} log files

What gets preserved (unless --deep):
  - bin/, scripts/, prompts/, docs/, web/
  - .jarvis/persona_corpus.jsonl
  - .jarvis/memory.db
  - .jarvis/training_candidates.jsonl
  - .jarvis/feedback.jsonl
  - .jarvis/sessions/
  - .jarvis/pending/ and pending_archive/
  - All /Volumes/2 backups

Use --deep to also nuke .jarvis/* (CORPUS LOSS — irreversible without backup).

Usage:
    persona uninstall                       # default: agents + logs only
    persona uninstall --deep                # also wipe .jarvis state
    persona uninstall --dry-run             # show what would happen
    persona uninstall --yes                 # skip confirmation
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
LA_DIR = Path.home() / "Library" / "LaunchAgents"
JARVIS = ROOT / ".jarvis"


def _list_agents() -> list[Path]:
    if not LA_DIR.exists():
        return []
    return sorted(LA_DIR.glob("ai.jarvis.*.plist"))


def _bootout(label: str) -> None:
    uid = os.getuid()
    subprocess.run(
        ["launchctl", "bootout", f"gui/{uid}/{label}"],
        capture_output=True,
    )


def confirm(prompt: str, auto_yes: bool) -> bool:
    if auto_yes:
        return True
    try:
        ans = input(f"{prompt} (y/N) ").strip().lower()
    except (EOFError, KeyboardInterrupt):
        return False
    return ans in ("y", "yes", "はい")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--deep", action="store_true",
                    help="Also nuke .jarvis state (corpus, memory.db, drafts)")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--yes", action="store_true",
                    help="Skip confirmation")
    args = ap.parse_args()

    agents = _list_agents()
    plan: list[str] = []

    if agents:
        for p in agents:
            label = p.stem
            plan.append(f"  launchctl bootout gui/$UID/{label}")
            plan.append(f"  rm {p}")
    else:
        plan.append("  (no launchd agents installed)")

    # Logs
    for name in ("watch.log", "watch.stdout.log", "watch.stderr.log",
                  "backup.stdout.log", "backup.stderr.log"):
        f = JARVIS / name
        if f.exists():
            plan.append(f"  rm {f}")

    # Stop file
    stop = JARVIS / "STOP"
    if stop.exists():
        plan.append(f"  rm {stop}")

    if args.deep:
        plan.append("  --deep — also remove the following state:")
        for child in JARVIS.iterdir() if JARVIS.exists() else []:
            plan.append(f"    {child}")

    print("─ persona uninstall ────────────────────────")
    print(f"workspace: {ROOT}")
    print()
    print("steps:")
    for line in plan:
        print(line)
    print()

    if args.dry_run:
        print("dry-run — no changes made")
        return 0

    if not confirm("実行しますか?", args.yes):
        print("aborted")
        return 0

    # Bootout + remove plists
    for p in agents:
        label = p.stem
        _bootout(label)
        try:
            p.unlink()
            print(f"  ✓ removed {p.name}")
        except Exception as e:
            print(f"  ! failed to remove {p.name}: {e}", file=sys.stderr)

    # Remove logs
    for name in ("watch.log", "watch.stdout.log", "watch.stderr.log",
                  "backup.stdout.log", "backup.stderr.log"):
        f = JARVIS / name
        if f.exists():
            try:
                f.unlink()
                print(f"  ✓ removed {name}")
            except Exception as e:
                print(f"  ! {name}: {e}", file=sys.stderr)

    # Stop file
    if stop.exists():
        try:
            stop.unlink()
            print(f"  ✓ removed STOP")
        except Exception:
            pass

    # Deep
    if args.deep and JARVIS.exists():
        for child in JARVIS.iterdir():
            try:
                if child.is_dir():
                    shutil.rmtree(child)
                else:
                    child.unlink()
                print(f"  ✓ removed {child.name}")
            except Exception as e:
                print(f"  ! {child.name}: {e}", file=sys.stderr)

    print()
    print("uninstall complete. The system can be reinstalled with:")
    print("  bin/persona init")
    print("  bash scripts/launchagent/install-all.sh")
    return 0


if __name__ == "__main__":
    sys.exit(main())
