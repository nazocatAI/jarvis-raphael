#!/usr/bin/env python3
"""
《第二人格 — 発声》— Pipe any text through TTS with a chosen persona voice.

This is a thin wrapper around voice_io.speak so you can compose any persona
command output into the spoken channel:

    persona status         | persona speak
    persona daily          | persona speak --persona raphael
    persona changelog      | persona speak --skip-headings
    echo "おはよう"          | persona speak

Or pass text directly:

    persona speak "おはようございます、マスター。"
    persona speak --persona raphael --text "..."

Smart input cleanup:
    --skip-headings   skip lines starting with `#` or `─` (markdown headings / rules)
    --strip-md        remove markdown emphasis markers and code fences
    --max-chars 800   truncate to first N chars (default 1500)
    --intro           prepend a persona-appropriate intro
"""
from __future__ import annotations

import argparse
import importlib.util
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
VOICE_IO = ROOT / "scripts" / "voice_io.py"

try:
    spec = importlib.util.spec_from_file_location("voice_io", VOICE_IO)
    voice_io = importlib.util.module_from_spec(spec)  # type: ignore
    spec.loader.exec_module(voice_io)  # type: ignore[union-attr]
except Exception as e:
    print(f"[speak] voice_io load failed: {e}", file=sys.stderr)
    sys.exit(2)


def clean_text(text: str, skip_headings: bool, strip_md: bool,
               max_chars: int) -> str:
    lines = text.splitlines()
    if skip_headings:
        lines = [l for l in lines if not l.lstrip().startswith(("#", "─", "═"))]
    cleaned = "\n".join(lines)
    if strip_md:
        # Remove **bold** / *italic* markers, code fences, inline backticks
        cleaned = re.sub(r"```[^\n]*\n?", "", cleaned)
        cleaned = re.sub(r"`([^`]+)`", r"\1", cleaned)
        cleaned = re.sub(r"\*{1,3}([^*]+)\*{1,3}", r"\1", cleaned)
        cleaned = re.sub(r"_{1,3}([^_]+)_{1,3}", r"\1", cleaned)
        # Strip markdown list markers
        cleaned = re.sub(r"^\s*[-*+]\s+", "", cleaned, flags=re.MULTILINE)
    if len(cleaned) > max_chars:
        cleaned = cleaned[:max_chars - 1] + "…"
    return cleaned.strip()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("text", nargs="*", help="Text to speak (or pipe via stdin)")
    ap.add_argument("--text", default="",
                    help="Alternative way to pass text")
    ap.add_argument("--persona", default="raphael",
                    choices=("raphael", "jarvis"))
    ap.add_argument("--engine", default="auto",
                    choices=("auto", "aivis", "voicevox", "say"))
    ap.add_argument("--skip-headings", action="store_true")
    ap.add_argument("--strip-md", action="store_true")
    ap.add_argument("--max-chars", type=int, default=1500)
    ap.add_argument("--intro", action="store_true",
                    help="Prepend persona-appropriate intro line")
    args = ap.parse_args()

    text = args.text.strip()
    if not text:
        text = " ".join(args.text).strip()
    if not text and not sys.stdin.isatty():
        text = sys.stdin.read().strip()
    if not text:
        print("[speak] no text — pass argument, --text, or pipe via stdin",
              file=sys.stderr)
        return 2

    text = clean_text(text, args.skip_headings, args.strip_md, args.max_chars)
    if not text:
        print("[speak] nothing left after cleanup", file=sys.stderr)
        return 1

    if args.intro:
        intro = ("《告》 マスター。"
                 if args.persona == "raphael"
                 else "Sir, ")
        text = intro + text

    sys.stderr.write(f"[speak] persona={args.persona} engine={args.engine} "
                     f"chars={len(text)}\n")
    sys.stderr.flush()

    try:
        voice_io.speak(text, persona=args.persona, engine=args.engine)
    except Exception as e:
        print(f"[speak] error: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
