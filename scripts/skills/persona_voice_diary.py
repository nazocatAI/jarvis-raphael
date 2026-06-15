#!/usr/bin/env python3
"""
《第二人格 — ボイスメモ》— Dictate a note via voice, save to Obsidian Vault.

A focused single-utterance mode (different from full conversation):
  1. Press Enter or speak immediately
  2. VAD captures one utterance up to --max-seconds
  3. Whisper transcribes
  4. Optional Raphael cleans up (removes filler, fixes punctuation)
  5. Save as Markdown to a configurable vault dir with frontmatter

Output filename format:
    <vault>/<YYYY>/<YYYY-MM-DD>/HHMMSS-<short-slug>.md

Frontmatter:
    ---
    date: 2026-06-15
    time: 10:35:22
    persona: raphael
    source: voice-diary
    duration_s: 8.2
    cleaned: true
    ---

Usage:
    persona voice-diary                                 # default vault path
    persona voice-diary --vault ~/Documents/Obsidian\\ Vault
    persona voice-diary --max-seconds 60
    persona voice-diary --no-cleanup                    # save raw transcription
    persona voice-diary --tag 思考/AI --tag fact        # adds to frontmatter

Default vault: ~/Documents/Obsidian Vault
"""
from __future__ import annotations

import argparse
import datetime as _dt
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
DEFAULT_VAULT = Path.home() / "Documents" / "Obsidian Vault"

try:
    import sounddevice as sd
    import numpy as np
    HAS_AUDIO = True
except ImportError:
    HAS_AUDIO = False
    sd = None  # type: ignore
    try:
        import numpy as np  # type: ignore
    except ImportError:
        np = None  # type: ignore

try:
    import whisper  # type: ignore
    HAS_WHISPER = True
except ImportError:
    HAS_WHISPER = False

sys.path.insert(0, str(ROOT / "scripts"))
from agent import Agent  # noqa: E402


SR = 16000
FRAME_SAMPLES = 800


def _rms(audio: np.ndarray) -> float:
    if audio.size == 0:
        return 0.0
    return float(np.sqrt(np.mean(audio.astype(np.float32) ** 2)))


def capture(max_seconds: float, rms_threshold: float, silence_ms: int) -> np.ndarray | None:
    """Wait for speech start, capture until silence_ms of quiet."""
    silence_frames = int(SR * silence_ms / 1000 / FRAME_SAMPLES)
    print(f"[diary] listening (max {max_seconds:.0f}s)…")
    frames: list[np.ndarray] = []
    silent = 0
    capturing = False
    start = time.time()
    import queue as _q
    bufq: _q.Queue = _q.Queue()

    def cb(indata, _f, _t, status):
        if status:
            pass
        chunk = indata[:, 0].copy() if indata.ndim > 1 else indata.copy()
        bufq.put(chunk)

    with sd.InputStream(samplerate=SR, channels=1, callback=cb, blocksize=FRAME_SAMPLES):
        while time.time() - start < max_seconds:
            try:
                frame = bufq.get(timeout=0.1)
            except _q.Empty:
                continue
            rms = _rms(frame)
            if not capturing:
                if rms > rms_threshold:
                    capturing = True
                    frames.append(frame)
                    print("[diary] capturing…")
            else:
                frames.append(frame)
                if rms < rms_threshold:
                    silent += 1
                    if silent >= silence_frames:
                        break
                else:
                    silent = 0
    if not frames:
        return None
    return np.concatenate(frames)


CLEANUP_PROMPT = """以下は音声書き起こしの生テキストです。マスター（向井地奏）の口述メモなので、
意味を変えず、フィラー語 (えー、あー、えーっと) と冗長な繰り返しを除去し、
句読点と改行を整えてください。元の語彙・敬語・タメ口はそのまま保つ。
要約はしない、追加情報を足さない。

──
{raw}
──

出力は整形後のメモ本文のみ。前置きや解説は不要。"""


def cleanup(raw: str, model: str) -> str:
    agent = Agent(persona="jarvis", model=model)
    return agent.send(CLEANUP_PROMPT.format(raw=raw), stream=False).strip()


def slugify(text: str) -> str:
    s = re.sub(r"[^\w一-龯ぁ-ヿァ-ヿ]+", "-", text)
    return s.strip("-")[:32] or "note"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--vault", default=str(DEFAULT_VAULT))
    ap.add_argument("--max-seconds", type=int, default=120)
    ap.add_argument("--rms-threshold", type=float, default=0.012)
    ap.add_argument("--silence-ms", type=int, default=900)
    ap.add_argument("--whisper", default="small",
                    choices=("tiny", "base", "small", "medium"))
    ap.add_argument("--no-cleanup", action="store_true",
                    help="Save raw Whisper output without Raphael clean-up pass")
    ap.add_argument("--tag", action="append", default=[],
                    help="Repeatable: add tags to frontmatter")
    ap.add_argument("--persona", default="raphael",
                    choices=("raphael", "jarvis"))
    ap.add_argument("--fast", action="store_true",
                    help="Use Haiku for cleanup (vs Sonnet default)")
    args = ap.parse_args()

    if not HAS_AUDIO:
        print("[diary] sounddevice / numpy missing", file=sys.stderr)
        return 2
    if not HAS_WHISPER:
        print("[diary] whisper missing — pip install openai-whisper", file=sys.stderr)
        return 2

    vault = Path(args.vault).expanduser()
    if not vault.exists():
        print(f"[diary] vault does not exist: {vault}", file=sys.stderr)
        return 2

    print(f"[diary] loading Whisper {args.whisper}…")
    wm = whisper.load_model(args.whisper)
    print("[diary] ready")

    audio = capture(args.max_seconds, args.rms_threshold, args.silence_ms)
    if audio is None or len(audio) < SR * 0.5:
        print("[diary] no speech captured")
        return 1

    duration = len(audio) / SR
    print(f"[diary] captured {duration:.1f}s, transcribing…")
    t0 = time.time()
    result = wm.transcribe(audio, language="ja", fp16=False)
    raw_text = (result.get("text") or "").strip()
    print(f"[diary] STT done in {time.time() - t0:.1f}s · {len(raw_text)} chars")
    if not raw_text:
        print("[diary] empty transcription")
        return 1

    if args.no_cleanup:
        body = raw_text
    else:
        print("[diary] cleaning up…")
        model = "claude-haiku-4-5-20251001" if args.fast else "claude-sonnet-4-6"
        body = cleanup(raw_text, model=model)

    # Build path
    now = _dt.datetime.now()
    rel = Path(f"{now.year}") / now.strftime("%Y-%m-%d")
    target_dir = vault / rel
    target_dir.mkdir(parents=True, exist_ok=True)
    slug = slugify(body[:40])
    fname = f"{now.strftime('%H%M%S')}-{slug}.md"
    path = target_dir / fname

    # Frontmatter
    tags = args.tag + ["voice-diary"]
    fm_lines = [
        "---",
        f"date: {now.strftime('%Y-%m-%d')}",
        f"time: {now.strftime('%H:%M:%S')}",
        f"persona: {args.persona}",
        f"source: voice-diary",
        f"duration_s: {duration:.1f}",
        f"cleaned: {str(not args.no_cleanup).lower()}",
        f"tags: [{', '.join(tags)}]",
        "---",
        "",
        body,
        "",
    ]
    path.write_text("\n".join(fm_lines), encoding="utf-8")
    print(f"[diary] saved → {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
