#!/usr/bin/env python3
"""
《第二人格 — 今日のブリーフィング》— Morning routine briefing.

Pulls together every data source the system already maintains into one
glance: pending drafts, autonomous thoughts, recent voice activity,
inbound channel queues (iMessage / Obsidian), backups, and disk state.

Designed to be the first thing master runs in the morning. With
`--narrate`, JARVIS speaks the briefing aloud — pair with AivisSpeech for
a Tony-Stark-on-coffee experience.

Usage:
    persona today
    persona today --narrate
    persona today --persona raphael
    persona today --json
"""
from __future__ import annotations

import argparse
import datetime as _dt
import importlib.util
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
JARVIS = ROOT / ".jarvis"
SKILLS = ROOT / "scripts" / "skills"


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        return None
    m = importlib.util.module_from_spec(spec)
    sys.modules[name] = m
    spec.loader.exec_module(m)
    return m


def collect() -> dict:
    out: dict = {"ts": _dt.datetime.now().replace(microsecond=0).isoformat()}

    # Pending drafts
    pending = JARVIS / "pending"
    pending_files = sorted(pending.glob("*.draft")) if pending.exists() else []
    out["pending_count"] = len(pending_files)
    if pending_files:
        out["oldest_pending"] = pending_files[0].name

    # Autonomy thoughts in last 24h
    log = JARVIS / "autonomy_log.jsonl"
    actionable = []
    thought_count = 24
    if log.exists():
        cutoff = _dt.datetime.now() - _dt.timedelta(hours=24)
        recent = []
        for line in log.read_text(encoding="utf-8", errors="replace").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                e = json.loads(line)
            except json.JSONDecodeError:
                continue
            try:
                ts = _dt.datetime.fromisoformat((e.get("ts") or "")[:19])
            except Exception:
                continue
            if ts >= cutoff:
                recent.append(e)
        thought_count = len(recent)
        actionable = [e for e in recent if e.get("action_for_master")
                       and e["action_for_master"] not in ("none", "", "n/a")]
    out["autonomy_thoughts_24h"] = thought_count
    out["actionable_autonomy"] = len(actionable)

    # Permission requests
    perms = JARVIS / "permission_requests"
    out["permission_requests"] = len(list(perms.glob("*.txt"))) if perms.exists() else 0

    # Voice activity (voice_metrics in last 24h)
    vmlog = JARVIS / "voice_metrics.jsonl"
    voice_count = 0
    if vmlog.exists():
        cutoff = _dt.datetime.now() - _dt.timedelta(hours=24)
        for line in vmlog.read_text(encoding="utf-8", errors="replace").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                e = json.loads(line)
                ts = _dt.datetime.fromisoformat((e.get("ts") or "")[:19])
            except Exception:
                continue
            if ts >= cutoff:
                voice_count += 1
    out["voice_turns_24h"] = voice_count

    # iMessage state
    imstate = JARVIS / "imessage_state.json"
    if imstate.exists():
        try:
            d = json.loads(imstate.read_text(encoding="utf-8"))
            out["imessage_last_rowid"] = d.get("last_rowid", 0)
        except Exception:
            pass

    # Obsidian candidates
    obscand = JARVIS / "obsidian_candidates.jsonl"
    out["obsidian_pending_candidates"] = (
        sum(1 for l in obscand.read_text(encoding="utf-8").splitlines() if l.strip())
        if obscand.exists() else 0
    )

    # Watch loop liveness
    wlog = JARVIS / "watch.log"
    if wlog.exists():
        import time
        age = time.time() - wlog.stat().st_mtime
        out["watch_loop_log_age_s"] = round(age, 1)
        out["watch_loop_running"] = age < 120

    # Corpus
    corpus = JARVIS / "persona_corpus.jsonl"
    out["corpus_entries"] = (
        sum(1 for l in corpus.read_text(encoding="utf-8").splitlines() if l.strip())
        if corpus.exists() else 0
    )

    # Today's calendar events + reminders (best-effort; osascript may be unauthorized)
    out["calendar_today_count"] = 0
    out["calendar_today_first"] = ""
    out["reminders_today_count"] = 0
    out["reminders_today_first"] = ""
    try:
        cal = _load("persona_calendar", SKILLS / "persona_calendar.py")
        if cal:
            now = _dt.datetime.now()
            midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
            evts = cal.fetch_events(midnight, midnight + _dt.timedelta(days=1))
            out["calendar_today_count"] = len(evts)
            if evts:
                first = evts[0]
                out["calendar_today_first"] = (
                    f"{cal._short_time(first.get('start', ''))} {first.get('summary', '')}"
                )
    except Exception:
        pass
    try:
        rem = _load("persona_reminders", SKILLS / "persona_reminders.py")
        if rem:
            items = rem.fetch_reminders()
            today_or_overdue = [i for i in items
                                if rem.is_due_today(i.get("due", "")) or rem.is_overdue(i.get("due", ""))]
            out["reminders_today_count"] = len(today_or_overdue)
            if today_or_overdue:
                out["reminders_today_first"] = today_or_overdue[0].get("name", "")
    except Exception:
        pass

    # Latest autonomy proposal (if any)
    out["recent_proposal"] = ""
    if log.exists():
        for line in reversed(log.read_text(encoding="utf-8").splitlines()):
            line = line.strip()
            if not line:
                continue
            try:
                e = json.loads(line)
            except json.JSONDecodeError:
                continue
            if e.get("thought_type") == "proposal" and e.get("summary"):
                out["recent_proposal"] = e["summary"]
                break

    return out


def render_text(d: dict, persona: str) -> str:
    L = []
    intro = ("《告》 マスター。本日のブリーフィングを致します。"
             if persona == "raphael"
             else "Sir. Today's briefing.")
    L.append(intro)
    L.append("")

    n_pending = d.get("pending_count", 0)
    if n_pending:
        L.append(f"・草案 {n_pending} 件が承認待ちです" if persona == "raphael"
                 else f"- {n_pending} draft(s) pending review")
    else:
        L.append("・草案の承認待ちはございません" if persona == "raphael"
                 else "- No pending drafts")

    n_action = d.get("actionable_autonomy", 0)
    if n_action:
        L.append(f"・自走スレッドからの提案 {n_action} 件" if persona == "raphael"
                 else f"- {n_action} actionable autonomy thought(s)")

    if d.get("recent_proposal"):
        L.append("  最新提案: " + d["recent_proposal"][:80])

    n_perms = d.get("permission_requests", 0)
    if n_perms:
        L.append(f"・許可申請 {n_perms} 件" if persona == "raphael"
                 else f"- {n_perms} permission request(s) awaiting decision")

    voice = d.get("voice_turns_24h", 0)
    if voice:
        L.append(f"・直近24時間の会話 {voice} ターン" if persona == "raphael"
                 else f"- {voice} voice turn(s) in the last 24h")

    n_cal = d.get("calendar_today_count", 0)
    if n_cal:
        first = d.get("calendar_today_first", "")
        if persona == "raphael":
            L.append(f"・本日の予定 {n_cal} 件" + (f"。初手 {first}" if first else ""))
        else:
            L.append(f"- {n_cal} event(s) today" + (f". First: {first}" if first else ""))

    n_rem = d.get("reminders_today_count", 0)
    if n_rem:
        first = d.get("reminders_today_first", "")
        if persona == "raphael":
            L.append(f"・本日対応のリマインダ {n_rem} 件" + (f"。{first}" if first else ""))
        else:
            L.append(f"- {n_rem} reminder(s) due/overdue" + (f". {first}" if first else ""))

    obs = d.get("obsidian_pending_candidates", 0)
    if obs:
        L.append(f"・Obsidian 候補 {obs} 件 (curation 待ち)" if persona == "raphael"
                 else f"- {obs} Obsidian note(s) awaiting curation")

    watch_run = d.get("watch_loop_running")
    if watch_run is False:
        L.append("・監視ループ停止中" if persona == "raphael"
                 else "- Watch loop stopped")
    elif watch_run is True:
        L.append("・監視ループ稼働中" if persona == "raphael"
                 else "- Watch loop running")

    L.append("")
    closing = ("以上、ご報告致します、マスター。"
               if persona == "raphael" else "That's all, Sir.")
    L.append(closing)
    return "\n".join(L)


def render_box(d: dict, persona: str, color_on: bool) -> str:
    AMBER = "\033[33m" if color_on else ""
    BOLD = "\033[1m" if color_on else ""
    DIM = "\033[2m" if color_on else ""
    OFF = "\033[0m" if color_on else ""
    L = []
    L.append(f"{AMBER}─ Today · {d['ts']} ─{OFF}")
    L.append(f"  pending drafts        {BOLD}{d.get('pending_count', 0)}{OFF}")
    L.append(f"  actionable thoughts   {BOLD}{d.get('actionable_autonomy', 0)}{OFF}"
              f" {DIM}of {d.get('autonomy_thoughts_24h', 0)} in 24h{OFF}")
    L.append(f"  permission requests   {BOLD}{d.get('permission_requests', 0)}{OFF}")
    L.append(f"  voice turns 24h       {BOLD}{d.get('voice_turns_24h', 0)}{OFF}")
    L.append(f"  calendar today        {BOLD}{d.get('calendar_today_count', 0)}{OFF}"
              + (f" {DIM}({d.get('calendar_today_first', '')}){OFF}"
                 if d.get('calendar_today_first') else ""))
    L.append(f"  reminders due today   {BOLD}{d.get('reminders_today_count', 0)}{OFF}"
              + (f" {DIM}({d.get('reminders_today_first', '')}){OFF}"
                 if d.get('reminders_today_first') else ""))
    L.append(f"  obsidian candidates   {BOLD}{d.get('obsidian_pending_candidates', 0)}{OFF}")
    if d.get("watch_loop_log_age_s") is not None:
        state = "running" if d.get("watch_loop_running") else "stopped"
        L.append(f"  watch loop            {BOLD}{state}{OFF}"
                  f" {DIM}(log {d['watch_loop_log_age_s']:.0f}s ago){OFF}")
    L.append(f"  corpus entries        {BOLD}{d.get('corpus_entries', 0)}{OFF}")
    if d.get("recent_proposal"):
        L.append(f"")
        L.append(f"  {DIM}recent proposal:{OFF}")
        L.append(f"  {d['recent_proposal'][:120]}")
    L.append(f"{AMBER}─────────────────────────────────────{OFF}")
    return "\n".join(L)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--persona", default="jarvis", choices=("jarvis", "raphael"))
    ap.add_argument("--narrate", action="store_true",
                    help="Speak the briefing through voice_io")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--no-color", action="store_true")
    args = ap.parse_args()

    d = collect()
    if args.json:
        print(json.dumps(d, ensure_ascii=False, indent=2))
        return 0

    color_on = sys.stdout.isatty() and not args.no_color
    print(render_box(d, args.persona, color_on))

    if args.narrate:
        text = render_text(d, args.persona)
        try:
            voice_io = _load("voice_io", ROOT / "scripts" / "voice_io.py")
            if voice_io:
                voice_io.speak(text, persona=args.persona)
        except Exception as e:
            print(f"[today] narrate failed: {e}", file=sys.stderr)

    return 0


if __name__ == "__main__":
    sys.exit(main())
