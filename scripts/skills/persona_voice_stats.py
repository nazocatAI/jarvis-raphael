#!/usr/bin/env python3
"""
《第二人格 — 音声統計》— Drill-down on .jarvis/voice_metrics.jsonl.

Beyond the dashboard's single-line summary, this surfaces:
  - Per-persona breakdown (raphael / jarvis turn counts and latencies)
  - Distribution by audio duration (short / medium / long utterances)
  - Slowest 5 turns with context
  - Interrupt rate trend (last 24h vs lifetime)

Usage:
    persona voice-stats
    persona voice-stats --since 24h
    persona voice-stats --slowest 10
    persona voice-stats --json
"""
from __future__ import annotations

import argparse
import datetime as _dt
import json
import re
import statistics
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
LOG = ROOT / ".jarvis" / "voice_metrics.jsonl"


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


def load(since: _dt.datetime | None = None) -> list[dict]:
    if not LOG.exists():
        return []
    out = []
    for line in LOG.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            e = json.loads(line)
        except json.JSONDecodeError:
            continue
        if since:
            ts_str = e.get("ts", "")
            try:
                ts = _dt.datetime.fromisoformat(ts_str[:19])
            except Exception:
                continue
            if ts < since:
                continue
        out.append(e)
    return out


def _summary(entries: list[dict]) -> dict:
    if not entries:
        return {"n": 0}
    stt = sorted(e["stt_ms"] for e in entries if isinstance(e.get("stt_ms"), (int, float)))
    resp = sorted(e["resp_ms"] for e in entries if isinstance(e.get("resp_ms"), (int, float)))

    def pct(arr, p):
        if not arr:
            return 0
        k = max(0, min(len(arr) - 1, int(round((p / 100) * (len(arr) - 1)))))
        return arr[k]

    interrupted = sum(1 for e in entries if e.get("interrupted"))
    return {
        "n": len(entries),
        "stt_p50": pct(stt, 50),
        "stt_p90": pct(stt, 90),
        "stt_p99": pct(stt, 99),
        "resp_p50": pct(resp, 50),
        "resp_p90": pct(resp, 90),
        "resp_p99": pct(resp, 99),
        "interrupted": interrupted,
        "interrupted_rate": interrupted / len(entries),
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--since", default="")
    ap.add_argument("--slowest", type=int, default=5)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    since = _dt.datetime.now() - _parse_duration(args.since) if args.since else None
    entries = load(since)
    if not entries:
        print("(no voice turns recorded yet)" if not since else "(none in period)")
        return 0

    overall = _summary(entries)

    by_persona: dict[str, list[dict]] = defaultdict(list)
    for e in entries:
        by_persona[e.get("persona", "?")].append(e)
    persona_stats = {k: _summary(v) for k, v in by_persona.items()}

    # By utterance duration bucket
    buckets: dict[str, list[dict]] = {"short(<1s)": [], "mid(1-3s)": [], "long(>3s)": []}
    for e in entries:
        dur = e.get("audio_dur_s") or 0
        if dur < 1:
            buckets["short(<1s)"].append(e)
        elif dur <= 3:
            buckets["mid(1-3s)"].append(e)
        else:
            buckets["long(>3s)"].append(e)
    bucket_stats = {k: _summary(v) for k, v in buckets.items() if v}

    slowest = sorted(entries, key=lambda e: -(e.get("resp_ms") or 0))[:args.slowest]

    if args.json:
        print(json.dumps({
            "overall": overall,
            "by_persona": persona_stats,
            "by_duration_bucket": bucket_stats,
            "slowest": slowest,
        }, ensure_ascii=False, indent=2))
        return 0

    AMBER = "\033[33m"; DIM = "\033[2m"; BOLD = "\033[1m"; OFF = "\033[0m"
    if not sys.stdout.isatty():
        AMBER = DIM = BOLD = OFF = ""

    print(f"{AMBER}─ voice conversation stats ─{OFF}")
    print(f"  {BOLD}{overall['n']}{OFF} turns · "
          f"interrupted {overall['interrupted']} ({overall['interrupted_rate']:.0%})")
    print(f"  stt  p50={overall['stt_p50']:>4}ms p90={overall['stt_p90']:>4}ms "
          f"p99={overall['stt_p99']:>4}ms")
    print(f"  resp p50={overall['resp_p50']:>4}ms p90={overall['resp_p90']:>4}ms "
          f"p99={overall['resp_p99']:>4}ms")
    print()
    print(f"{AMBER}by persona{OFF}")
    for k, s in sorted(persona_stats.items()):
        print(f"  {k:10} n={s['n']:>4}  stt p50={s.get('stt_p50', 0):>4}ms  "
              f"resp p50={s.get('resp_p50', 0):>4}ms  "
              f"int={s.get('interrupted_rate', 0):.0%}")
    print()
    print(f"{AMBER}by utterance duration{OFF}")
    for k, s in bucket_stats.items():
        print(f"  {k:14} n={s['n']:>4}  resp p50={s.get('resp_p50', 0):>4}ms  "
              f"p90={s.get('resp_p90', 0):>4}ms")
    print()
    print(f"{AMBER}slowest {len(slowest)}{OFF}")
    for e in slowest:
        ts = (e.get("ts") or "")[:19]
        resp = e.get("resp_ms", 0)
        persona = e.get("persona", "?")
        dur = e.get("audio_dur_s", 0)
        text_len = e.get("text_len", 0)
        flag = "!" if e.get("interrupted") else " "
        print(f"  {DIM}{ts}{OFF}  {resp:>5}ms  {persona:8} "
              f"audio={dur:.1f}s text={text_len:>3}c {flag}")
    print(f"{AMBER}────────────────────────────{OFF}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
