#!/usr/bin/env python3
"""
《第二人格 — リマインダ》— Read uncompleted Apple Reminders via osascript.

Surfaces what's still open in the macOS Reminders.app. Used by
`persona today` for the morning briefing, also runnable standalone.

Usage:
    persona reminders                      # list all uncompleted
    persona reminders --due today          # only due today
    persona reminders --due overdue        # past-due only
    persona reminders --list "Personal"     # only this list
    persona reminders --json
    persona reminders --speak              # JARVIS reads them aloud

Permission:
    macOS will prompt the first time Reminders.app data is requested.
    System Settings → Privacy & Security → Automation → Terminal → Reminders ✓
"""
from __future__ import annotations

import argparse
import datetime as _dt
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent


def fetch_reminders(list_name: str | None = None) -> list[dict]:
    """Return list of {name, due, list_name, priority} for uncompleted items."""
    # AppleScript: pull uncompleted reminders from selected (or all) lists.
    script_lines = [
        'tell application "Reminders"',
        '  set output to ""',
    ]
    if list_name:
        script_lines.append(f'  set theList to list "{list_name}"')
        script_lines.append('  set theReminders to (reminders of theList whose completed is false)')
    else:
        script_lines.append('  set theReminders to (every reminder whose completed is false)')
    script_lines += [
        '  repeat with r in theReminders',
        '    set rName to name of r',
        '    set rPriority to priority of r',
        '    set rContainer to name of container of r',
        '    set rDue to "—"',
        '    try',
        '      set rDue to (due date of r as string)',
        '    end try',
        '    set output to output & rName & "||" & rDue & "||" & rContainer & "||" & rPriority & linefeed',
        '  end repeat',
        '  return output',
        'end tell',
    ]
    script = "\n".join(script_lines)
    try:
        proc = subprocess.run(
            ["osascript", "-e", script],
            capture_output=True, text=True, timeout=15,
        )
    except subprocess.TimeoutExpired:
        return []
    except FileNotFoundError:
        return []
    if proc.returncode != 0:
        # Likely permission not yet granted
        sys.stderr.write(f"[reminders] osascript error: {proc.stderr.strip()}\n")
        return []
    items: list[dict] = []
    for line in proc.stdout.splitlines():
        parts = line.split("||")
        if len(parts) < 4:
            continue
        items.append({
            "name": parts[0].strip(),
            "due": parts[1].strip(),
            "list_name": parts[2].strip(),
            "priority": parts[3].strip(),
        })
    return items


def is_due_today(due_str: str) -> bool:
    if not due_str or due_str == "—":
        return False
    # AppleScript date format varies; we just check for today's date components
    today = _dt.date.today()
    patterns = [
        today.strftime("%Y/%m/%d"),
        today.strftime("%Y-%m-%d"),
        today.strftime("%m/%d/%Y"),
        today.strftime("%-m/%-d/%y"),
        today.strftime("%B %-d"),
    ]
    return any(p in due_str for p in patterns)


def is_overdue(due_str: str) -> bool:
    if not due_str or due_str == "—":
        return False
    # Parse a few common formats
    for fmt in ("%Y/%m/%d %H:%M:%S", "%Y-%m-%d %H:%M:%S",
                "%B %d, %Y at %I:%M:%S %p", "%Y/%m/%d", "%Y-%m-%d"):
        try:
            d = _dt.datetime.strptime(due_str, fmt)
            return d < _dt.datetime.now()
        except ValueError:
            continue
    return False


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--due", default="all",
                    choices=("all", "today", "overdue", "with-due"))
    ap.add_argument("--list", default="")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--speak", action="store_true")
    ap.add_argument("--limit", type=int, default=20)
    args = ap.parse_args()

    items = fetch_reminders(args.list or None)
    if args.due == "today":
        items = [i for i in items if is_due_today(i["due"])]
    elif args.due == "overdue":
        items = [i for i in items if is_overdue(i["due"])]
    elif args.due == "with-due":
        items = [i for i in items if i["due"] and i["due"] != "—"]

    items = items[:args.limit]

    if args.json:
        print(json.dumps(items, ensure_ascii=False, indent=2))
        return 0

    if not items:
        print("(no matching reminders)")
        return 0

    AMBER = "\033[33m" if sys.stdout.isatty() else ""
    DIM = "\033[2m" if sys.stdout.isatty() else ""
    OFF = "\033[0m" if sys.stdout.isatty() else ""
    print(f"{AMBER}─ Reminders ({args.due}) ─{OFF}")
    for i in items:
        prio = ""
        try:
            prio_n = int(i["priority"])
            if prio_n == 1:
                prio = "!!!"
            elif prio_n == 5:
                prio = "!!"
            elif prio_n == 9:
                prio = "!"
        except Exception:
            pass
        due = i.get("due", "")
        due_str = f" · {due}" if due and due != "—" else ""
        list_str = f"{DIM}[{i.get('list_name', '?')}]{OFF}"
        print(f"  {prio:3} {i['name']}{due_str}  {list_str}")

    if args.speak:
        try:
            import importlib.util
            spec = importlib.util.spec_from_file_location("voice_io",
                                                          ROOT / "scripts" / "voice_io.py")
            voice_io = importlib.util.module_from_spec(spec)  # type: ignore
            spec.loader.exec_module(voice_io)  # type: ignore[union-attr]
            text = f"{len(items)}件のリマインダがあります。"
            for i in items[:5]:
                text += i["name"] + "。"
            voice_io.speak(text, persona="jarvis")
        except Exception as e:
            print(f"[reminders] speak failed: {e}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
