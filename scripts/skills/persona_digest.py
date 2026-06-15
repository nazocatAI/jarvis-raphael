#!/usr/bin/env python3
"""
《第二人格 — 週次ダイジェスト》— Compact weekly recap of all observable activity.

Pulls:
  - drafts archived this period (approved / rejected / edited)
  - corpus growth
  - training queue (candidates / approved)
  - feedback signal (good / bad / neutral)
  - watch log highlights
  - backups
  - version bumps

Output is a one-screen Markdown summary, suitable to print or copy to a
journal entry.

Usage:
    persona digest                # last 7 days
    persona digest --days 30
    persona digest --json
    persona digest --narrate      # let Raphael wrap it up in a one-liner
"""
from __future__ import annotations

import argparse
import datetime as _dt
import json
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
JARVIS = ROOT / ".jarvis"
ARCHIVE = JARVIS / "pending_archive"
CORPUS = JARVIS / "persona_corpus.jsonl"
CANDIDATES = JARVIS / "training_candidates.jsonl"
FEEDBACK = JARVIS / "feedback.jsonl"
WATCH_LOG = JARVIS / "watch.log"
BACKUP_ROOT = Path("/Volumes/2/JARVIS_BACKUP")
VERSION = ROOT / "VERSION"
CHANGELOG = ROOT / "CHANGELOG.md"


def _count_jsonl(p: Path, since: _dt.datetime | None = None) -> int:
    if not p.exists():
        return 0
    n = 0
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        if since:
            try:
                e = json.loads(line)
            except json.JSONDecodeError:
                continue
            ts_str = e.get("ts", "")
            try:
                ts = _dt.datetime.fromisoformat(ts_str[:19])
            except Exception:
                continue
            if ts < since:
                continue
        n += 1
    return n


def collect(days: int) -> dict:
    cutoff = _dt.datetime.now() - _dt.timedelta(days=days)
    out: dict = {
        "period_days": days,
        "from": cutoff.isoformat(timespec="seconds"),
        "to": _dt.datetime.now().isoformat(timespec="seconds"),
    }

    # Drafts in pending_archive
    if ARCHIVE.exists():
        files = list(ARCHIVE.glob("*.draft")) + list(ARCHIVE.glob("*.draft.gz"))
        recent = [f for f in files
                  if _dt.datetime.fromtimestamp(f.stat().st_mtime) >= cutoff]
        dec_counter: Counter[str] = Counter()
        name_re = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}-\d{2}-\d{2}\.(\w+)\.")
        for f in recent:
            m = name_re.match(f.name)
            dec_counter[m.group(1) if m else "?"] += 1
        out["archived"] = {
            "total": len(recent),
            "by_decision": dict(dec_counter),
        }
    else:
        out["archived"] = {"total": 0, "by_decision": {}}

    # Corpus growth (entries with ts within period)
    out["corpus_added"] = _count_jsonl(CORPUS, since=cutoff)

    # Training queue
    out["training_candidates"] = _count_jsonl(CANDIDATES, since=cutoff)

    # Feedback
    if FEEDBACK.exists():
        fb_counter: Counter[str] = Counter()
        for line in FEEDBACK.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                e = json.loads(line)
            except json.JSONDecodeError:
                continue
            ts_str = e.get("ts", "")
            try:
                ts = _dt.datetime.fromisoformat(ts_str[:19])
            except Exception:
                continue
            if ts < cutoff:
                continue
            fb_counter[e.get("verdict", "?")] += 1
        out["feedback"] = dict(fb_counter)
    else:
        out["feedback"] = {}

    # Watch log highlights
    log_n = 0
    log_drafts = 0
    log_errors = 0
    if WATCH_LOG.exists():
        for line in WATCH_LOG.read_text(encoding="utf-8", errors="replace").splitlines():
            log_n += 1
            if "→ draft saved" in line:
                log_drafts += 1
            if "error" in line.lower() or "fail" in line.lower():
                log_errors += 1
    out["watch_log"] = {"lines": log_n, "drafts_saved": log_drafts, "errors": log_errors}

    # Backups in period
    if BACKUP_ROOT.exists():
        recent_backups = [p for p in BACKUP_ROOT.glob("JARVIS_WORKSPACE_*")
                          if _dt.datetime.fromtimestamp(p.stat().st_mtime) >= cutoff]
        out["backups"] = len(recent_backups)
    else:
        out["backups"] = 0

    # Version
    out["version"] = VERSION.read_text(encoding="utf-8").strip() if VERSION.exists() else "?"

    # CHANGELOG recent versions
    versions = []
    if CHANGELOG.exists():
        for line in CHANGELOG.read_text(encoding="utf-8").splitlines():
            m = re.match(r"^## \[(\d+\.\d+\.\d+)\]", line)
            if m:
                versions.append(m.group(1))
                if len(versions) >= 5:
                    break
    out["recent_versions"] = versions

    return out


def render(d: dict) -> str:
    L = []
    L.append("# 第二人格 · 週次ダイジェスト")
    L.append("")
    L.append(f"- 期間: {d['from'][:10]} 〜 {d['to'][:10]}  ({d['period_days']} 日間)")
    L.append(f"- 現バージョン: **{d['version']}**")
    if d['recent_versions']:
        L.append(f"- 最近のリリース: {' · '.join(d['recent_versions'])}")
    L.append("")

    a = d["archived"]
    L.append(f"## 草案承認 ({a['total']} 件)")
    if a["by_decision"]:
        for k, v in a["by_decision"].items():
            L.append(f"- {k}: {v}")
    else:
        L.append("- (期間内の草案承認なし)")
    L.append("")

    L.append(f"## コーパス追加: {d['corpus_added']} 件")
    L.append("")

    L.append(f"## 学習データ: candidates +{d['training_candidates']}")
    if d["feedback"]:
        items = " · ".join(f"{k}={v}" for k, v in d["feedback"].items())
        L.append(f"- フィードバック: {items}")
    L.append("")

    w = d["watch_log"]
    L.append(f"## 監視ループ: {w['lines']} ログ行, 草案保存 {w['drafts_saved']}, "
             f"エラー {w['errors']}")
    L.append("")
    L.append(f"## バックアップ: {d['backups']} 回")
    return "\n".join(L)


def narrate(text: str) -> int:
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from agent import Agent  # noqa: E402
    prompt = (
        "次のダイジェストに対して、マスターに向けて 1〜2 文で感想と来週の優先 1 件を述べてください。"
        "数値を踏まえること。ラファエル人格、敬語、タグ付き。\n\n"
        + text
    )
    agent = Agent(persona="raphael", model="claude-haiku-4-5-20251001")
    agent.send(prompt, stream=True)
    print()
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--days", type=int, default=7)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--narrate", action="store_true")
    args = ap.parse_args()
    d = collect(args.days)
    if args.json:
        print(json.dumps(d, ensure_ascii=False, indent=2, default=str))
        return 0
    text = render(d)
    print(text)
    if args.narrate:
        print()
        print("─ ラファエル所感 ──")
        narrate(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
