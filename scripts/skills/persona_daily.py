#!/usr/bin/env python3
"""
《第二人格 — 日報》— Daily activity summary of the second-self.

Walks pending_archive/ and counts approvals vs rejections by channel and by
hour. Outputs a compact terminal report. Optionally pipes the summary
through Raphael for narrative interpretation.

Usage:
    persona daily              # today
    persona daily --date 2026-06-13
    persona daily --days 7     # past 7 days
    persona daily --narrate    # also have Raphael narrate the summary
"""
from __future__ import annotations

import argparse
import re
import sys
import datetime as _dt
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
ARCHIVE = ROOT / ".jarvis" / "pending_archive"

# Archived filenames look like:
#   2026-06-14T20-30-15.approved.<id>.draft
#   2026-06-14T20-31-02.rejected.<id>.draft
PATTERN = re.compile(
    r"^(\d{4}-\d{2}-\d{2})T(\d{2})-(\d{2})-(\d{2})\.(approved|rejected)\."
)


def parse_filename(name: str) -> dict | None:
    m = PATTERN.match(name)
    if not m:
        return None
    return {
        "date": m.group(1),
        "hour": int(m.group(2)),
        "decision": m.group(5),
    }


def gather(days_back: int, target_date: str | None) -> dict:
    if not ARCHIVE.exists():
        return {"files": [], "date_range": (None, None)}
    today = _dt.date.today()
    if target_date:
        date_set = {target_date}
    else:
        date_set = {(today - _dt.timedelta(days=i)).isoformat() for i in range(days_back)}

    files = []
    for f in ARCHIVE.glob("*.draft"):
        info = parse_filename(f.name)
        if not info:
            continue
        if info["date"] not in date_set:
            continue
        files.append(info | {"name": f.name})

    return {"files": files, "date_range": (min(date_set), max(date_set))}


def report(data: dict) -> str:
    files = data["files"]
    if not files:
        return f"(no drafts archived in {data['date_range']})"

    L = []
    L.append("─ persona daily summary ────────────────────")
    lo, hi = data["date_range"]
    L.append(f"  range: {lo} … {hi}   total: {len(files)} archived")
    L.append("")

    decisions = Counter(f["decision"] for f in files)
    L.append(f"  decisions:  approved={decisions['approved']}  rejected={decisions['rejected']}")

    # By date
    by_date_dec: dict[str, Counter[str]] = defaultdict(Counter)
    for f in files:
        by_date_dec[f["date"]][f["decision"]] += 1
    L.append("")
    L.append("  by date:")
    for d in sorted(by_date_dec.keys()):
        a = by_date_dec[d]["approved"]
        r = by_date_dec[d]["rejected"]
        bar = "█" * a + "░" * r
        L.append(f"    {d}  {bar:<30}  +{a}  -{r}")

    # By hour
    by_hour = Counter(f["hour"] for f in files)
    L.append("")
    L.append("  hourly activity:")
    peak_h, peak_n = by_hour.most_common(1)[0] if by_hour else (None, 0)
    if peak_h is not None:
        L.append(f"    peak hour: {peak_h:02d}:00 ({peak_n} drafts)")

    L.append("─────────────────────────────────────────────")
    return "\n".join(L)


def narrate(text: str) -> int:
    # Late import to avoid hard dep when narration is off
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from agent import Agent  # noqa: E402
    prompt = (
        "次の日報サマリを読み、マスター（向井地奏）に向けて1〜2文で短く所感を述べてください。"
        "数字に対する所感、明日の調整提案を含めて下さい。出力はラファエル人格のままで。\n\n"
        + text
    )
    agent = Agent(persona="raphael", model="claude-haiku-4-5-20251001")
    agent.send(prompt, stream=True)
    print()
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--date", help="YYYY-MM-DD; default = today")
    ap.add_argument("--days", type=int, default=1, help="Days back (used if --date omitted)")
    ap.add_argument("--narrate", action="store_true")
    args = ap.parse_args()

    data = gather(args.days, args.date)
    text = report(data)
    print(text)
    if args.narrate:
        print()
        print("─ ラファエル所感 ──")
        narrate(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
