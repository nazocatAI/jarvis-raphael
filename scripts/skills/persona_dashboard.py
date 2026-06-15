#!/usr/bin/env python3
"""
《第二人格 — ダッシュボード》— Terminal dashboard.

Renders all metrics from persona_metrics.collect() as ASCII bar charts and
a single-screen summary. No Grafana, no browser required.

Updates in-place every N seconds if `--watch`.

Usage:
    persona dashboard                       # one-shot render
    persona dashboard --watch              # refresh every 5s (Ctrl-C to exit)
    persona dashboard --watch --interval 2
"""
from __future__ import annotations

import argparse
import importlib.util
import os
import shutil
import sys
import time
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
SKILLS = ROOT / "scripts" / "skills"


def _load_metrics_collector():
    spec = importlib.util.spec_from_file_location(
        "persona_metrics", SKILLS / "persona_metrics.py"
    )
    if spec is None or spec.loader is None:
        return None
    m = importlib.util.module_from_spec(spec)
    sys.modules["persona_metrics"] = m
    spec.loader.exec_module(m)
    return m.collect


def _term_width() -> int:
    try:
        return max(60, shutil.get_terminal_size().columns)
    except Exception:
        return 80


def _bar(value: float, max_value: float, width: int) -> str:
    if max_value <= 0:
        return "─" * width
    fill = int(round(width * (value / max_value)))
    fill = max(0, min(width, fill))
    return "█" * fill + "·" * (width - fill)


def _human_bytes(n: float) -> str:
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024:
            return f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} PB"


C = {
    "title": "\033[1;33m",      # bold amber
    "label": "\033[36m",        # cyan
    "value": "\033[1;37m",      # bold white
    "muted": "\033[2m",         # dim
    "ok":    "\033[32m",        # green
    "warn":  "\033[33m",        # yellow
    "err":   "\033[31m",        # red
    "off":   "\033[0m",
}


def color(s: str, k: str, enable: bool) -> str:
    if not enable:
        return s
    return f"{C[k]}{s}{C['off']}"


def render(collect_fn, width: int, color_on: bool) -> str:
    metrics = collect_fn()
    by_name: dict[str, list[tuple[float, dict]]] = defaultdict(list)
    for name, value, labels in metrics:
        by_name[name].append((value, labels))

    def get_single(name: str, default: float = 0.0) -> float:
        if name in by_name and by_name[name]:
            return by_name[name][0][0]
        return default

    def get_labeled(name: str) -> dict[str, float]:
        out: dict[str, float] = {}
        for v, lab in by_name.get(name, []):
            key = next(iter(lab.values())) if lab else ""
            out[key] = v
        return out

    version = "?"
    for v, lab in by_name.get("jarvis_version", []):
        version = lab.get("version", "?")

    inner = max(20, width - 6)
    L: list[str] = []
    L.append(color("─ JARVIS Second-Self · Live ─" + "─" * (inner - 25), "title", color_on))
    L.append("")

    # Corpus
    n_corpus = int(get_single("jarvis_corpus_entries"))
    L.append(f"  {color('corpus', 'label', color_on):20} "
             f"{color(str(n_corpus), 'value', color_on)} entries")
    L.append(f"    {_bar(n_corpus, max(100, n_corpus), inner - 4)}")

    # Pending
    n_pending = int(get_single("jarvis_pending_drafts"))
    label = color(f"{n_pending} drafts", "warn" if n_pending > 0 else "muted", color_on)
    L.append(f"  {color('pending', 'label', color_on):20} {label}")

    # Training queue
    n_cand = int(get_single("jarvis_training_candidates_total"))
    L.append(f"  {color('training candidates', 'label', color_on):20} "
             f"{color(str(n_cand), 'value', color_on)}")

    # Feedback breakdown
    fb = get_labeled("jarvis_feedback_total")
    if fb:
        g = int(fb.get("good", 0))
        b = int(fb.get("bad", 0))
        n = int(fb.get("neutral", 0))
        total = g + b + n
        if total > 0:
            line = (color(f"+{g}", "ok", color_on) + " · " +
                    color(f"-{b}", "err", color_on) + " · " +
                    color(f"·{n}", "muted", color_on))
            pos_rate = g / max(1, g + b)
            L.append(f"  {color('feedback', 'label', color_on):20} {line}  "
                     f"({pos_rate:.0%} positive)")
        else:
            L.append(f"  {color('feedback', 'label', color_on):20} "
                     f"{color('(none recorded)', 'muted', color_on)}")

    # Archive
    arc = get_labeled("jarvis_archived_total")
    if arc:
        a = int(arc.get("approved", 0))
        r = int(arc.get("rejected", 0))
        e = int(arc.get("edited", 0))
        line = (color(f"a:{a}", "ok", color_on) + " · " +
                color(f"r:{r}", "err", color_on) + " · " +
                color(f"e:{e}", "label", color_on))
        L.append(f"  {color('archive', 'label', color_on):20} {line}")

    L.append("")

    # Backups
    n_backups = int(get_single("jarvis_backups_total"))
    age_h = get_single("jarvis_backup_age_hours")
    age_text = f"{age_h:.1f}h ago" if n_backups else "—"
    age_color = "ok" if age_h < 24 else "warn" if age_h < 72 else "err"
    L.append(f"  {color('backups', 'label', color_on):20} "
             f"{color(str(n_backups), 'value', color_on)} · "
             f"newest {color(age_text, age_color, color_on)}")

    # Disk
    free = get_single("jarvis_disk_free_bytes")
    free_gb = free / 1024**3
    disk_color = "ok" if free_gb > 10 else "warn" if free_gb > 2 else "err"
    L.append(f"  {color('disk', 'label', color_on):20} "
             f"{color(_human_bytes(free), disk_color, color_on)} free")

    # Watch loop
    running = int(get_single("jarvis_watch_running"))
    age = get_single("jarvis_watch_log_age_seconds")
    if running:
        state = color("● running", "ok", color_on)
        sub = f"(log {age:.0f}s ago)"
    else:
        state = color("○ stopped", "muted", color_on)
        sub = ""
    L.append(f"  {color('watch_loop', 'label', color_on):20} {state} {color(sub, 'muted', color_on)}")

    # Agent latency
    n_req = int(get_single("jarvis_agent_requests_total"))
    if n_req > 0:
        n_ok = int(get_single("jarvis_agent_requests_ok_total"))
        ok_rate = n_ok / max(1, n_req)
        p50 = get_single("jarvis_agent_latency_p50_seconds")
        p90 = get_single("jarvis_agent_latency_p90_seconds")
        p99 = get_single("jarvis_agent_latency_p99_seconds")
        rate_color = "ok" if ok_rate >= 0.95 else "warn" if ok_rate >= 0.80 else "err"
        L.append(f"  {color('agent', 'label', color_on):20} "
                 f"{color(str(n_req), 'value', color_on)} requests · "
                 f"{color(f'{ok_rate:.0%}', rate_color, color_on)} ok")
        L.append(f"  {'':20} p50={p50:.1f}s · p90={p90:.1f}s · p99={p99:.1f}s")

    # Voice conversation
    n_turns = int(get_single("jarvis_voice_turns_total"))
    if n_turns > 0:
        stt_p50 = get_single("jarvis_voice_stt_p50_ms")
        stt_p90 = get_single("jarvis_voice_stt_p90_ms")
        resp_p50 = get_single("jarvis_voice_response_p50_ms")
        resp_p90 = get_single("jarvis_voice_response_p90_ms")
        interrupted = int(get_single("jarvis_voice_interrupted_total"))
        int_rate = interrupted / max(1, n_turns)
        L.append(f"  {color('voice', 'label', color_on):20} "
                 f"{color(str(n_turns), 'value', color_on)} turns · "
                 f"{color(f'{int_rate:.0%}', 'muted', color_on)} interrupted")
        L.append(f"  {'':20} stt p50={stt_p50:.0f}ms p90={stt_p90:.0f}ms · "
                 f"resp p50={resp_p50:.0f}ms p90={resp_p90:.0f}ms")

    L.append("")
    L.append(color(f"v{version} · refresh: now", "muted", color_on))
    L.append(color("─" * inner, "muted", color_on))
    return "\n".join(L)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--watch", action="store_true",
                    help="Refresh in place every --interval seconds")
    ap.add_argument("--interval", type=float, default=5.0)
    ap.add_argument("--no-color", action="store_true")
    args = ap.parse_args()

    collect = _load_metrics_collector()
    if collect is None:
        print("[dashboard] failed to load metrics collector", file=sys.stderr)
        return 2

    color_on = sys.stdout.isatty() and not args.no_color

    if not args.watch:
        print(render(collect, _term_width(), color_on))
        return 0

    # Watch mode
    try:
        while True:
            # Clear screen
            sys.stdout.write("\033[H\033[2J")
            sys.stdout.flush()
            print(render(collect, _term_width(), color_on))
            time.sleep(args.interval)
    except KeyboardInterrupt:
        print()
        return 0


if __name__ == "__main__":
    sys.exit(main())
