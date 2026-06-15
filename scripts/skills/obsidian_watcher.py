#!/usr/bin/env python3
"""
《第二人格 — Obsidian 監視》— Watch an Obsidian Vault for new notes and
optionally feed them as candidates into persona_corpus (after review).

Behavior:
  - Polls the vault for .md files modified after the last seen mtime
  - For each new note, emits a candidate entry to .jarvis/obsidian_candidates.jsonl
  - Master reviews with `persona corpus obsidian-curate` (or by running
    `persona corpus seed-dir` on the same path manually)
  - State persisted in .jarvis/obsidian_state.json

This deliberately does NOT auto-add to corpus — Obsidian notes can contain
sensitive private content. Curation gate is mandatory.

Usage:
    persona obsidian-watch                            # default vault, 60s poll
    persona obsidian-watch --vault ~/notes
    persona obsidian-watch --interval 300             # 5 min
    persona obsidian-watch --once
    persona obsidian-watch --since 7d                 # first-run lookback
    persona obsidian-watch --include-subdirs Brain,Daily   # only these folders
    persona obsidian-watch --exclude-subdirs Templates     # skip these
"""
from __future__ import annotations

import argparse
import datetime as _dt
import json
import re
import signal
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
JARVIS = ROOT / ".jarvis"
CANDIDATES = JARVIS / "obsidian_candidates.jsonl"
STATE = JARVIS / "obsidian_state.json"
STOP = JARVIS / "STOP"
DEFAULT_VAULT = Path.home() / "Documents" / "Obsidian Vault"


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


def load_state() -> dict:
    if not STATE.exists():
        return {"last_mtime": 0.0}
    try:
        return json.loads(STATE.read_text(encoding="utf-8"))
    except Exception:
        return {"last_mtime": 0.0}


def save_state(d: dict) -> None:
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")


def list_new_notes(vault: Path, since_mtime: float,
                    include_subdirs: list[str], exclude_subdirs: list[str]) -> list[Path]:
    new: list[Path] = []
    for p in vault.rglob("*.md"):
        if not p.is_file():
            continue
        mtime = p.stat().st_mtime
        if mtime <= since_mtime:
            continue
        rel = p.relative_to(vault)
        first_part = rel.parts[0] if rel.parts else ""
        if include_subdirs and first_part not in include_subdirs:
            continue
        if exclude_subdirs and first_part in exclude_subdirs:
            continue
        new.append(p)
    new.sort(key=lambda x: x.stat().st_mtime)
    return new


def queue_candidate(note: Path, vault: Path) -> None:
    """Append note metadata to candidates.jsonl for later curation."""
    CANDIDATES.parent.mkdir(parents=True, exist_ok=True)
    try:
        text = note.read_text(encoding="utf-8", errors="replace")
    except Exception:
        text = ""
    entry = {
        "ts": _dt.datetime.now().replace(microsecond=0).isoformat(),
        "path": str(note.relative_to(vault)),
        "abs_path": str(note),
        "mtime": note.stat().st_mtime,
        "size": note.stat().st_size,
        "head": text[:400],
    }
    with CANDIDATES.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--vault", default=str(DEFAULT_VAULT))
    ap.add_argument("--interval", type=int, default=60)
    ap.add_argument("--once", action="store_true")
    ap.add_argument("--since", default="",
                    help="On first run, look back e.g. 7d / 24h")
    ap.add_argument("--include-subdirs", default="",
                    help="Comma-separated top-level subdirs to include (empty = all)")
    ap.add_argument("--exclude-subdirs", default="Templates,_attachments",
                    help="Comma-separated top-level subdirs to skip")
    ap.add_argument("--reset-state", action="store_true")
    args = ap.parse_args()

    vault = Path(args.vault).expanduser()
    if not vault.exists():
        print(f"[obsidian] vault not found: {vault}", file=sys.stderr)
        return 2

    include = [s.strip() for s in args.include_subdirs.split(",") if s.strip()]
    exclude = [s.strip() for s in args.exclude_subdirs.split(",") if s.strip()]

    state = {} if args.reset_state else load_state()
    last_mtime = float(state.get("last_mtime", 0.0))

    if args.since and last_mtime == 0.0:
        cutoff = _dt.datetime.now() - _parse_duration(args.since)
        last_mtime = cutoff.timestamp()

    print(f"[obsidian] watching {vault} · interval={args.interval}s · "
          f"last_mtime={last_mtime:.0f} · include={include or '(all)'} "
          f"· exclude={exclude}")

    def _sigterm(_a, _b):
        print("\n[obsidian] received SIGTERM, exiting")
        sys.exit(0)
    # Only register signal handlers when running in the main thread; running
    # under persona poll-all means we're in a worker thread and this errors.
    if threading.current_thread() is threading.main_thread():
        signal.signal(signal.SIGTERM, _sigterm)

    while True:
        if STOP.exists():
            print("[obsidian] STOP file present — exiting")
            return 0
        try:
            new = list_new_notes(vault, last_mtime, include, exclude)
        except Exception as e:
            print(f"[obsidian] scan failed: {e}", file=sys.stderr)
            if args.once:
                return 2
            time.sleep(args.interval)
            continue

        for note in new:
            queue_candidate(note, vault)
            rel = note.relative_to(vault)
            print(f"[obsidian] queued · {rel}")
            last_mtime = max(last_mtime, note.stat().st_mtime)

        if new:
            save_state({"last_mtime": last_mtime})

        if args.once:
            return 0
        try:
            time.sleep(args.interval)
        except KeyboardInterrupt:
            print("\n[obsidian] interrupted")
            return 0


if __name__ == "__main__":
    sys.exit(main())
