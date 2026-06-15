#!/usr/bin/env python3
"""
《第二人格 — 一発要約》— One-shot overview: dashboard + recent changes + status.

For the user who just typed `persona` and wants the most useful thing to
appear without choosing a subcommand. Combines:
  - persona dashboard (live metrics)
  - persona timeline (3 most recent versions)
  - persona corpus quality summary

Read-only; no Claude tokens spent.

Usage:
    persona quick
    persona quick --no-color
"""
from __future__ import annotations

import argparse
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
SKILLS = ROOT / "scripts" / "skills"


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, SKILLS / f"{name}.py")
    if spec is None or spec.loader is None:
        return None
    m = importlib.util.module_from_spec(spec)
    sys.modules[name] = m
    spec.loader.exec_module(m)
    return m


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--no-color", action="store_true")
    args = ap.parse_args()

    color_on = sys.stdout.isatty() and not args.no_color
    width = 80
    try:
        import shutil
        width = max(60, shutil.get_terminal_size().columns)
    except Exception:
        pass

    # 1. Dashboard
    dash = _load("persona_dashboard")
    metrics_mod = _load("persona_metrics")
    if dash and metrics_mod:
        print(dash.render(metrics_mod.collect, width, color_on))

    print()

    # 2. Timeline (3 most recent versions)
    tl = _load("persona_timeline")
    if tl:
        items = tl.parse()[:3]
        print(tl.render(items, color_on))

    print()

    # 3. Corpus quality summary
    cs = _load("persona_corpus_score")
    if cs:
        entries = cs.load()
        if entries:
            scored = cs.score(entries)
            scores = [r["score"] for r in scored]
            import statistics
            mean = statistics.mean(scores)
            weak = sum(1 for s in scores if s < 0.4)
            DIM = "\033[2m" if color_on else ""
            BOLD = "\033[1m" if color_on else ""
            AMBER = "\033[33m" if color_on else ""
            OFF = "\033[0m" if color_on else ""
            print(f"{AMBER}─ corpus health ─────────────────{OFF}")
            print(f"  {BOLD}{len(entries)}{OFF} entries · mean score "
                  f"{BOLD}{mean:.2f}{OFF}  {DIM}({weak} below 0.4 threshold){OFF}")
            print(f"{AMBER}─────────────────────────────────{OFF}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
