#!/usr/bin/env python3
"""
《第二人格 — カレンダ》— Read macOS Calendar events via osascript.

Surfaces today's / tomorrow's scheduled events. Used by `persona today`
for the morning briefing, also runnable standalone. Mirrors the shape of
`persona reminders` — JARVIS speaks the events aloud with --speak.

Usage:
    persona calendar                       # today's events
    persona calendar --range tomorrow      # tomorrow's events
    persona calendar --range week          # next 7 days
    persona calendar --calendar "Work"      # filter by calendar name
    persona calendar --json
    persona calendar --speak               # JARVIS reads them aloud

Permission:
    macOS will prompt the first time Calendar.app data is requested.
    System Settings → Privacy & Security → Automation → Terminal → Calendar ✓
"""
from __future__ import annotations

import argparse
import datetime as _dt
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent


def _osa_build_date(varname: str, d: _dt.datetime) -> str:
    """Generate locale-independent AppleScript that builds a date variable."""
    return (
        f'set {varname} to current date\n'
        f'  set year of {varname} to {d.year}\n'
        f'  set month of {varname} to {d.month}\n'
        f'  set day of {varname} to {d.day}\n'
        f'  set hours of {varname} to {d.hour}\n'
        f'  set minutes of {varname} to {d.minute}\n'
        f'  set seconds of {varname} to {d.second}'
    )


def fetch_events(start: _dt.datetime, end: _dt.datetime,
                 calendar_name: str | None = None) -> list[dict]:
    """Return list of {summary, start, end, calendar, location} between start and end."""
    cal_filter = (
        f'set targetCals to {{calendar "{calendar_name}"}}'
        if calendar_name else 'set targetCals to calendars'
    )
    start_block = _osa_build_date("rangeStart", start)
    end_block = _osa_build_date("rangeEnd", end)
    script = f'''
tell application "Calendar"
  set output to ""
  {cal_filter}
  {start_block}
  {end_block}
  repeat with c in targetCals
    try
      set evts to (every event of c whose start date is greater than or equal to rangeStart and start date is less than rangeEnd)
      repeat with e in evts
        set eSummary to summary of e
        set eStart to (start date of e) as string
        set eEnd to (end date of e) as string
        set eCal to title of c
        set eLoc to ""
        try
          set eLoc to location of e
        end try
        set output to output & eSummary & "||" & eStart & "||" & eEnd & "||" & eCal & "||" & eLoc & linefeed
      end repeat
    end try
  end repeat
  return output
end tell
'''
    try:
        proc = subprocess.run(
            ["osascript", "-e", script],
            capture_output=True, text=True, timeout=30,
        )
    except subprocess.TimeoutExpired:
        return []
    except FileNotFoundError:
        return []
    if proc.returncode != 0:
        sys.stderr.write(f"[calendar] osascript error: {proc.stderr.strip()}\n")
        return []
    items: list[dict] = []
    for line in proc.stdout.splitlines():
        parts = line.split("||")
        if len(parts) < 4:
            continue
        items.append({
            "summary": parts[0].strip(),
            "start": parts[1].strip(),
            "end": parts[2].strip(),
            "calendar": parts[3].strip(),
            "location": (parts[4].strip() if len(parts) >= 5 else ""),
        })
    items.sort(key=lambda x: x.get("start", ""))
    return items


def _short_time(s: str) -> str:
    """Squeeze AppleScript date string into HH:MM."""
    for fmt in ("%A, %B %d, %Y at %I:%M:%S %p",
                "%B %d, %Y at %I:%M:%S %p",
                "%Y/%m/%d %H:%M:%S"):
        try:
            d = _dt.datetime.strptime(s, fmt)
            return d.strftime("%H:%M")
        except ValueError:
            continue
    return s


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--range", default="today",
                    choices=("today", "tomorrow", "week"),
                    help="Date range (default: today)")
    ap.add_argument("--calendar", default="",
                    help="Filter by a single calendar name")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--speak", action="store_true")
    ap.add_argument("--limit", type=int, default=20)
    args = ap.parse_args()

    now = _dt.datetime.now()
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
    if args.range == "today":
        start = midnight
        end = midnight + _dt.timedelta(days=1)
    elif args.range == "tomorrow":
        start = midnight + _dt.timedelta(days=1)
        end = midnight + _dt.timedelta(days=2)
    else:  # week
        start = midnight
        end = midnight + _dt.timedelta(days=7)

    items = fetch_events(start, end, args.calendar or None)
    items = items[:args.limit]

    if args.json:
        print(json.dumps(items, ensure_ascii=False, indent=2))
        return 0

    if not items:
        print(f"(no events in range: {args.range})")
        return 0

    AMBER = "\033[33m" if sys.stdout.isatty() else ""
    DIM = "\033[2m" if sys.stdout.isatty() else ""
    OFF = "\033[0m" if sys.stdout.isatty() else ""
    print(f"{AMBER}─ Calendar ({args.range}) ─{OFF}")
    for i in items:
        st = _short_time(i.get("start", ""))
        en = _short_time(i.get("end", ""))
        loc = f" @ {i['location']}" if i.get("location") else ""
        cal = f"{DIM}[{i.get('calendar', '?')}]{OFF}"
        print(f"  {st}–{en}  {i['summary']}{loc}  {cal}")

    if args.speak:
        try:
            import importlib.util
            spec = importlib.util.spec_from_file_location("voice_io",
                                                          ROOT / "scripts" / "voice_io.py")
            voice_io = importlib.util.module_from_spec(spec)  # type: ignore
            spec.loader.exec_module(voice_io)  # type: ignore[union-attr]
            label = {"today": "本日", "tomorrow": "明日", "week": "今週"}[args.range]
            text = f"{label}の予定が{len(items)}件ございます。"
            for i in items[:5]:
                t = _short_time(i.get("start", ""))
                text += f"{t}より{i['summary']}。"
            voice_io.speak(text, persona="jarvis")
        except Exception as e:
            print(f"[calendar] speak failed: {e}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
