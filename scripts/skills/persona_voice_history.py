#!/usr/bin/env python3
"""
《第二人格 — 音声会話履歴》— View saved voice conversation transcripts.

Each `persona voice` session writes a JSONL file to
.jarvis/voice_transcripts/YYYY-MM-DD/HHMMSS_<rand>.jsonl
with one entry per turn (user, assistant, interrupted).

Usage:
    persona voice-history                    # last 5 sessions
    persona voice-history --sessions 20
    persona voice-history --date 2026-06-15
    persona voice-history --search "FlashMoE"
    persona voice-history --json
    persona voice-history --last              # only the most recent session, full
"""
from __future__ import annotations

import argparse
import datetime as _dt
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
TRANSCRIPTS = ROOT / ".jarvis" / "voice_transcripts"


def load_sessions(date: str | None = None) -> list[tuple[Path, list[dict]]]:
    if not TRANSCRIPTS.exists():
        return []
    dirs = []
    if date:
        d = TRANSCRIPTS / date
        if d.exists():
            dirs = [d]
    else:
        dirs = sorted([d for d in TRANSCRIPTS.iterdir() if d.is_dir()], reverse=True)
    sessions: list[tuple[Path, list[dict]]] = []
    for d in dirs:
        for f in sorted(d.glob("*.jsonl"), reverse=True):
            entries = []
            for line in f.read_text(encoding="utf-8", errors="replace").splitlines():
                line = line.strip()
                if not line:
                    continue
                try:
                    entries.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
            if entries:
                sessions.append((f, entries))
    return sessions


def render_session(path: Path, entries: list[dict], color_on: bool, max_chars: int = 200) -> str:
    AMBER = "\033[33m" if color_on else ""
    BOLD = "\033[1m" if color_on else ""
    DIM = "\033[2m" if color_on else ""
    OFF = "\033[0m" if color_on else ""
    L = []
    rel = path.relative_to(TRANSCRIPTS)
    first_ts = (entries[0].get("ts") or "")[:19]
    L.append(f"{AMBER}─ {rel} · {first_ts} · {len(entries)} turns ─{OFF}")
    for e in entries:
        persona = e.get("persona", "?")
        user = (e.get("user") or "").replace("\n", " ")
        asst = (e.get("assistant") or "").replace("\n", " ")
        if len(user) > max_chars:
            user = user[:max_chars - 1] + "…"
        if len(asst) > max_chars:
            asst = asst[:max_chars - 1] + "…"
        flag = " ★ interrupted" if e.get("interrupted") else ""
        L.append(f"  {DIM}master{OFF}> {user}")
        L.append(f"  {BOLD}{persona}{OFF}> {asst}{flag}")
    return "\n".join(L)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sessions", type=int, default=5)
    ap.add_argument("--date", default="")
    ap.add_argument("--search", default="")
    ap.add_argument("--last", action="store_true", help="Show only the most recent session")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--curate", action="store_true",
                    help="Walk each turn, ask whether to add the master utterance to persona_corpus")
    args = ap.parse_args()

    sessions = load_sessions(date=args.date or None)
    if not sessions:
        print("(no voice transcripts yet)")
        return 0

    if args.search:
        q = args.search.lower()
        filtered = []
        for path, entries in sessions:
            keep = [e for e in entries
                    if q in (e.get("user", "") + " " + e.get("assistant", "")).lower()]
            if keep:
                filtered.append((path, keep))
        sessions = filtered
        if not sessions:
            print(f"(no transcripts match '{args.search}')")
            return 0

    if args.last:
        sessions = sessions[:1]
    else:
        sessions = sessions[:args.sessions]

    if args.json:
        out = []
        for path, entries in sessions:
            out.append({"file": str(path.relative_to(TRANSCRIPTS)),
                        "entries": entries})
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return 0

    if args.curate:
        return curate(sessions)

    color_on = sys.stdout.isatty()
    for path, entries in sessions:
        print(render_session(path, entries, color_on))
        print()
    total_turns = sum(len(e) for _, e in sessions)
    print(f"{len(sessions)} session(s) · {total_turns} total turns")
    return 0


CORPUS = ROOT / ".jarvis" / "persona_corpus.jsonl"


def _existing_corpus_hashes() -> set[str]:
    import hashlib
    seen: set[str] = set()
    if not CORPUS.exists():
        return seen
    for line in CORPUS.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            e = json.loads(line)
        except json.JSONDecodeError:
            continue
        t = e.get("text", "")
        if t:
            seen.add(hashlib.sha1(t.encode("utf-8")).hexdigest())
    return seen


def curate(sessions: list[tuple[Path, list[dict]]]) -> int:
    """Interactive walk: for each master utterance, ask whether to add to corpus."""
    import hashlib
    seen = _existing_corpus_hashes()
    added = 0
    skipped = 0
    quit_flag = False

    # Flatten into turn list (newest first)
    turns: list[dict] = []
    for path, entries in sessions:
        for e in entries:
            turns.append(e)
    turns.reverse()  # oldest → newest reads more naturally

    print(f"{len(turns)} turn(s) to walk. (a) add / (s) skip / (q) quit\n")
    for i, t in enumerate(turns, 1):
        user = (t.get("user") or "").strip()
        asst = (t.get("assistant") or "").strip()
        if not user:
            continue
        if len(user) < 5:
            skipped += 1
            continue
        h = hashlib.sha1(user.encode("utf-8")).hexdigest()
        if h in seen:
            skipped += 1
            continue
        print(f"─ turn {i}/{len(turns)} ─" + "─" * 40)
        print(f"  master   > {user[:200]}")
        print(f"  {t.get('persona', '?')[:7]:7} > {asst[:200]}")
        try:
            ans = input("  add to corpus? (a/s/q) > ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            quit_flag = True
            break
        if ans in ("q", "quit"):
            quit_flag = True
            break
        if ans not in ("a", "add", "yes", "y"):
            skipped += 1
            continue
        # Append to corpus
        import datetime as _dt
        entry = {
            "source": "voice",
            "text": user,
            "tone": "casual",
            "notes": f"voice-curated · persona={t.get('persona', '?')}",
            "ts": _dt.datetime.now().replace(microsecond=0).isoformat(),
        }
        CORPUS.parent.mkdir(parents=True, exist_ok=True)
        with CORPUS.open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
        seen.add(h)
        added += 1
        print(f"  → +1 corpus (total added this session: {added})")

    print()
    print(f"summary: +{added} added · {skipped} skipped"
          + (" · quit early" if quit_flag else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
