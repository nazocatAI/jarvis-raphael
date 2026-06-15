#!/usr/bin/env python3
"""
《第二人格 — セッション抜粋》— Extract master's actual messages from Claude
Code session transcripts.

Claude Code writes per-session JSONL transcripts under:
    ~/.claude/projects/<encoded-cwd>/<session-id>.jsonl

Each transcript line is a JSON event. We mine "type: user" entries and
extract their text content — those are real master messages.

Filters:
  - Skip messages shorter than --min-chars
  - Skip messages longer than --max-chars (probably pasted content, not voice)
  - Skip messages that look like commands ("/slash", just "y", "n", "ok")
  - Skip messages that contain mostly code blocks
  - Dedupe against persona_corpus.jsonl by SHA-1

Usage:
    persona session-harvest --limit 500 --dry-run
    persona session-harvest --limit 500
    persona session-harvest --since 7d
"""
from __future__ import annotations

import argparse
import datetime as _dt
import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
CORPUS = ROOT / ".jarvis" / "persona_corpus.jsonl"
CORPUS.parent.mkdir(parents=True, exist_ok=True)

PROJECTS_ROOT = Path.home() / ".claude" / "projects"

SHORT_BORING = {"y", "n", "ok", "yes", "no", "はい", "いいえ", "了解"}
SLASH_RE = re.compile(r"^/\w")
CODE_FENCE_RE = re.compile(r"```")

# Filter out anything that smells like a tool result or assistant-injected content
NOISE_FRAGMENTS = (
    "<system-reminder>",
    "<tool-notification>",
    "<task-notification>",
    "<command-name>",
    "<command-message>",
    "<command-args>",
    "<local-command-stdout>",
    "<persisted-output>",
    "HTTP 4", "HTTP 5",
    "Background command",
    "Command running in background",
    "completed (exit",
    "Monitor started",
    "exit code",
    "stderr",
    "stdout",
    "Tool loaded",
    "Bash completed",
    "Payment Required",
    "Forbidden",
    "Not Found",
    "Server returned",
    "Internal Server Error",
    "/Users/sou/",
    "/tmp/",
    "/Volumes/",
    "node_modules",
    ".tsx",
    ".jsx",
)
# JSON / XML / markdown heading shapes
STRUCT_RE = re.compile(r"(?:\"[a-z_]+\":\s)|(?:^[<>{]\w)|(?:^# )", re.MULTILINE)


def _now() -> str:
    return _dt.datetime.now().replace(microsecond=0).isoformat()


def _parse_duration(s: str) -> _dt.timedelta:
    m = re.match(r"^(\d+)([dhmw])$", s.strip())
    if not m:
        raise ValueError(f"bad duration: {s}")
    n = int(m.group(1))
    return {
        "d": _dt.timedelta(days=n),
        "h": _dt.timedelta(hours=n),
        "m": _dt.timedelta(minutes=n),
        "w": _dt.timedelta(weeks=n),
    }[m.group(2)]


def _existing_hashes() -> set[str]:
    hashes: set[str] = set()
    if not CORPUS.exists():
        return hashes
    with CORPUS.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                e = json.loads(line)
            except json.JSONDecodeError:
                continue
            t = e.get("text", "")
            if t:
                hashes.add(hashlib.sha1(t.encode("utf-8")).hexdigest())
    return hashes


def _is_master_voice(text: str, min_chars: int, max_chars: int) -> bool:
    if len(text) < min_chars or len(text) > max_chars:
        return False
    t = text.strip().lower()
    if t in SHORT_BORING:
        return False
    if SLASH_RE.match(t):
        return False
    # Reject mostly-code messages
    fences = CODE_FENCE_RE.findall(text)
    if len(fences) >= 2 and text.count("```") * 50 > len(text):
        return False
    # Has at least one Japanese or alphabetic word character
    if not re.search(r"[぀-ヿ一-龯a-zA-Z]", text):
        return False
    # Reject tool-result / system-reminder shapes
    if any(frag in text for frag in NOISE_FRAGMENTS):
        return False
    if STRUCT_RE.search(text):
        return False
    # Heuristic: if more than 25% of tokens look like file extensions / paths, reject
    suspicious = len(re.findall(r"\.[a-z]{2,4}(?:[/ ]|$)", text, flags=re.I))
    words = len(text.split())
    if words and suspicious / max(1, words) > 0.25:
        return False
    return True


def _extract_from_line(line: str) -> str | None:
    """Try multiple shapes of transcript JSON."""
    try:
        obj = json.loads(line)
    except json.JSONDecodeError:
        return None
    if not isinstance(obj, dict):
        return None
    # Common Claude Code transcript shapes:
    #   {"type": "user", "message": {"role": "user", "content": [...]}}
    #   {"type": "user_message", "text": "..."}
    #   {"role": "user", "content": "..."}
    t = obj.get("type") or obj.get("role")
    if t not in ("user", "user_message"):
        return None
    msg = obj.get("message") or obj
    content = msg.get("content") if isinstance(msg, dict) else None
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, list):
        parts: list[str] = []
        for c in content:
            if isinstance(c, dict):
                if c.get("type") == "text" and isinstance(c.get("text"), str):
                    parts.append(c["text"])
                elif isinstance(c.get("content"), str):
                    parts.append(c["content"])
        if parts:
            return "\n".join(parts).strip()
    text = msg.get("text") if isinstance(msg, dict) else None
    if isinstance(text, str):
        return text.strip()
    return None


def _walk_transcripts(since: _dt.datetime | None) -> list[Path]:
    if not PROJECTS_ROOT.exists():
        return []
    paths = list(PROJECTS_ROOT.rglob("*.jsonl"))
    if since:
        ts = since.timestamp()
        paths = [p for p in paths if p.stat().st_mtime >= ts]
    paths.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    return paths


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--limit", type=int, default=500)
    ap.add_argument("--min-chars", type=int, default=10)
    ap.add_argument("--max-chars", type=int, default=400)
    ap.add_argument("--since", default="", help="e.g. 7d / 24h / 2w")
    ap.add_argument("--commit", action="store_true",
                    help="Actually write to persona_corpus.jsonl. Without this, dry-run only.")
    ap.add_argument("--dry-run", action="store_true",
                    help="(implied by default) print candidates without writing")
    args = ap.parse_args()
    # Default to dry-run; only --commit writes. Heuristic filters are imperfect
    # and false-positives can pollute the corpus, so we require an explicit signal.
    if not args.commit:
        args.dry_run = True

    since = None
    if args.since:
        since = _dt.datetime.now() - _parse_duration(args.since)

    paths = _walk_transcripts(since)
    if not paths:
        print(f"[session_harvest] no transcripts under {PROJECTS_ROOT}", file=sys.stderr)
        return 2
    print(f"[session_harvest] scanning {len(paths)} session transcripts…")

    seen = _existing_hashes()
    added: list[dict] = []
    skipped = 0
    for p in paths:
        try:
            for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
                if not line.strip():
                    continue
                text = _extract_from_line(line)
                if not text:
                    continue
                if not _is_master_voice(text, args.min_chars, args.max_chars):
                    skipped += 1
                    continue
                h = hashlib.sha1(text.encode("utf-8")).hexdigest()
                if h in seen:
                    skipped += 1
                    continue
                seen.add(h)
                added.append({
                    "source": "note",
                    "text": text,
                    "tone": "auto",
                    "notes": f"session:{p.name}",
                    "ts": _now(),
                })
                if args.limit and len(added) >= args.limit:
                    break
        except Exception:
            continue
        if args.limit and len(added) >= args.limit:
            break

    if args.dry_run:
        print(f"[session_harvest] dry-run: would add {len(added)} (skipped {skipped})")
        for e in added[:5]:
            head = e["text"][:80].replace("\n", " ")
            print(f"  + {head}")
        if len(added) > 5:
            print(f"  …and {len(added) - 5} more")
        return 0

    if not added:
        print(f"[session_harvest] nothing to add (skipped {skipped})")
        return 0
    with CORPUS.open("a", encoding="utf-8") as f:
        for e in added:
            f.write(json.dumps(e, ensure_ascii=False) + "\n")
    print(f"[session_harvest] +{len(added)} entries ({skipped} skipped) → {CORPUS}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
