#!/usr/bin/env python3
"""
《第二人格 — エージェント統計》— Drill-down analysis of agent_latency.jsonl.

Beyond the p50/p90/p99 in the dashboard, this surfaces:
  - Distribution per persona (raphael / jarvis)
  - Distribution per model (haiku / sonnet / opus)
  - Top 5 slowest requests with context
  - Failure rate per model
  - Throughput trend (last 1h / 24h)

Usage:
    persona agent-stats
    persona agent-stats --since 24h
    persona agent-stats --slowest 10
    persona agent-stats --json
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
LATENCY = ROOT / ".jarvis" / "agent_latency.jsonl"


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
    if not LATENCY.exists():
        return []
    out = []
    for line in LATENCY.read_text(encoding="utf-8", errors="replace").splitlines():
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


def _summary_for(entries: list[dict]) -> dict:
    walls = [e["wall_seconds"] for e in entries if isinstance(e.get("wall_seconds"), (int, float))]
    if not walls:
        return {"n": 0}
    walls_sorted = sorted(walls)
    def pct(p):
        k = max(0, min(len(walls_sorted) - 1, int(round((p / 100) * (len(walls_sorted) - 1)))))
        return walls_sorted[k]
    ok = sum(1 for e in entries if e.get("ok") is True)
    return {
        "n": len(entries),
        "ok_rate": ok / len(entries),
        "mean": statistics.mean(walls),
        "p50": pct(50),
        "p90": pct(90),
        "p99": pct(99),
        "max": max(walls),
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--since", default="", help="e.g. 1h / 24h / 7d")
    ap.add_argument("--slowest", type=int, default=5)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    since = None
    if args.since:
        since = _dt.datetime.now() - _parse_duration(args.since)
    entries = load(since)
    if not entries:
        print("(no agent_latency.jsonl entries yet)" if not since else "(none in period)")
        return 0

    overall = _summary_for(entries)
    by_persona: dict[str, list[dict]] = defaultdict(list)
    by_model: dict[str, list[dict]] = defaultdict(list)
    for e in entries:
        by_persona[e.get("persona", "?")].append(e)
        by_model[e.get("model", "?")].append(e)

    persona_stats = {k: _summary_for(v) for k, v in by_persona.items()}
    model_stats = {k: _summary_for(v) for k, v in by_model.items()}

    slowest = sorted(entries, key=lambda e: -e.get("wall_seconds", 0))[:args.slowest]

    if args.json:
        print(json.dumps({
            "overall": overall,
            "by_persona": persona_stats,
            "by_model": model_stats,
            "slowest": slowest,
        }, ensure_ascii=False, indent=2))
        return 0

    AMBER = "\033[33m"
    DIM = "\033[2m"
    BOLD = "\033[1m"
    OFF = "\033[0m"
    if not sys.stdout.isatty():
        AMBER = DIM = BOLD = OFF = ""

    print(f"{AMBER}─ agent latency ─{OFF}")
    print(f"  {BOLD}{overall['n']}{OFF} requests · "
          f"ok_rate {overall['ok_rate']:.0%} · "
          f"mean {overall['mean']:.2f}s · "
          f"p50 {overall['p50']:.2f}s · p90 {overall['p90']:.2f}s · "
          f"p99 {overall['p99']:.2f}s · max {overall['max']:.2f}s")
    print()
    print(f"{AMBER}by persona{OFF}")
    for k, s in sorted(persona_stats.items()):
        print(f"  {k:14} n={s['n']:>4} mean={s.get('mean', 0):>5.2f}s p90={s.get('p90', 0):>5.2f}s "
              f"ok={s.get('ok_rate', 0):.0%}")
    print()
    print(f"{AMBER}by model{OFF}")
    for k, s in sorted(model_stats.items()):
        short = k.split("-", 2)[1] if k and "-" in k else k
        print(f"  {short:14} n={s['n']:>4} mean={s.get('mean', 0):>5.2f}s p90={s.get('p90', 0):>5.2f}s "
              f"ok={s.get('ok_rate', 0):.0%}")
    print()
    print(f"{AMBER}slowest {len(slowest)}{OFF}")
    for e in slowest:
        ts = e.get("ts", "")[:19]
        wall = e.get("wall_seconds", 0)
        persona = e.get("persona", "?")
        prompt_len = e.get("prompt_chars", 0)
        resp_len = e.get("response_chars", 0)
        print(f"  {DIM}{ts}{OFF}  {wall:>6.2f}s  {persona:8} "
              f"in={prompt_len:>5} out={resp_len:>5}")
    print(f"{AMBER}────────────────────{OFF}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
