#!/usr/bin/env python3
"""
《第二人格 — システム状態》— Live dashboard of the second-self system.

Reports in a single screen:
  - Corpus stats (entries, sources, tone distribution)
  - Pending drafts count + oldest age
  - Training capture queue size and approved dataset size
  - Watch loop running? (lock file or recent log activity)
  - Persona files (size, last modified)
  - Disk space at /Volumes/2 (backup destination)

Usage:
    persona status
    persona status --json
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
JARVIS_DIR = ROOT / ".jarvis"
PROMPTS = ROOT / "prompts" / "system"

CORPUS = JARVIS_DIR / "persona_corpus.jsonl"
PENDING = JARVIS_DIR / "pending"
TRAINING_CAND = JARVIS_DIR / "training_candidates.jsonl"
TRAINING_REJ = JARVIS_DIR / "training_rejected.jsonl"
DATASET = Path("/Users/sou/flashmoe/finetune/dataset.jsonl")
WATCH_LOG = JARVIS_DIR / "watch.log"
STOP_FILE = JARVIS_DIR / "STOP"
BACKUP_ROOT = Path("/Volumes/2/JARVIS_BACKUP")


def _count_jsonl(p: Path) -> int:
    if not p.exists():
        return 0
    return sum(1 for line in p.read_text(encoding="utf-8").splitlines() if line.strip())


def _human_age(seconds: float) -> str:
    if seconds < 60:
        return f"{int(seconds)}s"
    if seconds < 3600:
        return f"{int(seconds / 60)}m"
    if seconds < 86400:
        return f"{int(seconds / 3600)}h"
    return f"{int(seconds / 86400)}d"


def collect() -> dict:
    out: dict = {"ts": datetime.now().isoformat(timespec="seconds")}

    # Corpus
    corpus_total = 0
    corpus_chars = 0
    by_source: dict[str, int] = {}
    by_tone: dict[str, int] = {}
    if CORPUS.exists():
        with CORPUS.open("r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    e = json.loads(line)
                except json.JSONDecodeError:
                    continue
                corpus_total += 1
                corpus_chars += len(e.get("text", ""))
                by_source[e.get("source", "?")] = by_source.get(e.get("source", "?"), 0) + 1
                by_tone[e.get("tone", "?")] = by_tone.get(e.get("tone", "?"), 0) + 1
    out["corpus"] = {
        "entries": corpus_total,
        "chars": corpus_chars,
        "by_source": by_source,
        "by_tone": by_tone,
    }

    # Pending drafts
    pending = list(PENDING.glob("*.draft")) if PENDING.exists() else []
    pending.sort(key=lambda p: p.stat().st_mtime)
    oldest_age = (time.time() - pending[0].stat().st_mtime) if pending else None
    out["pending"] = {
        "count": len(pending),
        "oldest_age_seconds": oldest_age,
        "oldest_age_human": _human_age(oldest_age) if oldest_age else None,
    }

    # Training capture
    out["training"] = {
        "candidates": _count_jsonl(TRAINING_CAND),
        "rejected": _count_jsonl(TRAINING_REJ),
        "approved_dataset": _count_jsonl(DATASET),
    }

    # Watch loop status
    watch_running = False
    last_log_age = None
    if WATCH_LOG.exists():
        last_log_age = time.time() - WATCH_LOG.stat().st_mtime
        watch_running = last_log_age < 120  # ≤2min since last write
    out["watch_loop"] = {
        "running": watch_running,
        "log_last_seen_seconds": last_log_age,
        "log_last_seen_human": _human_age(last_log_age) if last_log_age else None,
        "stop_file_present": STOP_FILE.exists(),
    }

    # Persona files
    out["personas"] = {}
    for name in ("raphael.md", "jarvis.md"):
        p = PROMPTS / name
        if p.exists():
            stat = p.stat()
            out["personas"][name] = {
                "size_bytes": stat.st_size,
                "mtime": datetime.fromtimestamp(stat.st_mtime).isoformat(timespec="seconds"),
            }
        else:
            out["personas"][name] = None

    # Backup status
    if BACKUP_ROOT.exists():
        backups = sorted(BACKUP_ROOT.glob("JARVIS_WORKSPACE_*"))
        if backups:
            latest = backups[-1]
            stat = latest.stat()
            out["backup"] = {
                "count": len(backups),
                "latest": latest.name,
                "latest_age_seconds": time.time() - stat.st_mtime,
                "latest_age_human": _human_age(time.time() - stat.st_mtime),
            }
        else:
            out["backup"] = {"count": 0, "latest": None}
    else:
        out["backup"] = {"count": 0, "latest": None, "note": "/Volumes/2 not mounted"}

    # Disk
    try:
        st = os.statvfs("/Volumes/2") if BACKUP_ROOT.exists() else os.statvfs(str(ROOT))
        out["disk"] = {
            "where": "/Volumes/2" if BACKUP_ROOT.exists() else str(ROOT),
            "free_gb": round(st.f_bavail * st.f_frsize / 1024**3, 1),
        }
    except Exception:
        out["disk"] = None

    return out


def render_text(d: dict) -> str:
    L = []
    L.append("─ JARVIS Second-Self · Status ─────────────────")
    L.append(f"  as of {d['ts']}")
    L.append("")
    c = d["corpus"]
    L.append(f"[corpus]     {c['entries']} entries / {c['chars']} chars")
    if c["by_source"]:
        L.append(f"             by source: {dict(c['by_source'])}")
    p = d["pending"]
    age = f" (oldest {p['oldest_age_human']})" if p.get("oldest_age_human") else ""
    L.append(f"[pending]    {p['count']} drafts{age}")
    t = d["training"]
    L.append(f"[training]   candidates={t['candidates']} rejected={t['rejected']} dataset={t['approved_dataset']}")
    w = d["watch_loop"]
    state = "🟢 running" if w["running"] else "⚪ stopped"
    if w["stop_file_present"]:
        state += " · STOP file present"
    L.append(f"[watch]      {state}")
    if w.get("log_last_seen_human"):
        L.append(f"             last log: {w['log_last_seen_human']} ago")
    L.append("")
    for name, info in d["personas"].items():
        if info:
            L.append(f"[{name:13}] {info['size_bytes']:>6}B  mtime={info['mtime']}")
        else:
            L.append(f"[{name:13}] missing")
    L.append("")
    b = d["backup"]
    if b.get("latest"):
        L.append(f"[backup]     {b['count']} backups · latest {b['latest_age_human']} ago")
    else:
        L.append(f"[backup]     {b.get('note', 'none')}")
    if d.get("disk"):
        L.append(f"[disk]       {d['disk']['free_gb']} GB free at {d['disk']['where']}")
    L.append("───────────────────────────────────────────────")
    return "\n".join(L)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()
    d = collect()
    if args.json:
        print(json.dumps(d, ensure_ascii=False, indent=2, default=str))
    else:
        print(render_text(d))
    return 0


if __name__ == "__main__":
    sys.exit(main())
