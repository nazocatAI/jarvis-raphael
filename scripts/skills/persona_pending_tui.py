#!/usr/bin/env python3
"""
《第二人格 — pending TUI》— Interactive review of pending drafts in the terminal.

Walks each .jarvis/pending/*.draft, shows it, asks (a)pprove / (e)dit /
(r)eject / (s)kip / (c)opy / (q)uit. Approval / rejection mirrors the
Next.js UI behavior: archives the file to .jarvis/pending_archive/.

Voice mode (`--voice`): JARVIS reads each draft aloud through voice_io.speak,
then Whisper STT listens for verbal commands.

Voice command vocabulary (Japanese / English; case- and punctuation-insensitive):
    「送信」「OK」「いいね」「承認」 / "approve" "ok" → approve
    「却下」「ダメ」「やめて」「reject」     → reject
    「編集」「直して」「edit」              → edit (falls back to $EDITOR)
    「次」「スキップ」「skip」              → skip
    「終了」「stop」「quit」                → quit

Usage:
    persona pending-tui
    persona pending-tui --oldest-first
    persona pending-tui --voice            # JARVIS reads + listens
"""
from __future__ import annotations

import argparse
import datetime as _dt
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
PENDING = ROOT / ".jarvis" / "pending"
ARCHIVE = ROOT / ".jarvis" / "pending_archive"


def _ts() -> str:
    return _dt.datetime.now().isoformat(timespec="seconds").replace(":", "-")


def _archive(path: Path, decision: str, edited: str | None = None) -> Path:
    ARCHIVE.mkdir(parents=True, exist_ok=True)
    dst = ARCHIVE / f"{_ts()}.{decision}.{path.name}"
    if edited is not None:
        dst.write_text(edited, encoding="utf-8")
        path.unlink(missing_ok=True)
    else:
        path.rename(dst)
    return dst


def _edit(text: str) -> str:
    editor = "vi"
    import os
    editor = os.environ.get("EDITOR", editor)
    with tempfile.NamedTemporaryFile(suffix=".draft", delete=False) as tf:
        tf.write(text.encode("utf-8"))
        tf.flush()
        tmp = tf.name
    try:
        subprocess.call([editor, tmp])
        return Path(tmp).read_text(encoding="utf-8")
    finally:
        try:
            Path(tmp).unlink()
        except Exception:
            pass


def _copy(text: str) -> bool:
    pb = shutil.which("pbcopy")
    if pb:
        try:
            subprocess.run([pb], input=text.encode("utf-8"), check=True)
            return True
        except Exception:
            return False
    return False


VOICE_APPROVE = {"送信", "ok", "オーケー", "いいね", "承認", "送って", "approve", "yes"}
VOICE_REJECT = {"却下", "ダメ", "だめ", "やめて", "却下して", "reject", "no"}
VOICE_EDIT = {"編集", "直して", "edit"}
VOICE_SKIP = {"次", "スキップ", "あとで", "skip", "later"}
VOICE_QUIT = {"終了", "止めて", "おしまい", "quit", "stop", "exit"}


def _normalize_voice(text: str) -> str:
    """Strip punctuation/whitespace, normalize case for lookup."""
    return "".join(ch for ch in text.strip() if not ch.isspace()).rstrip("。、.,!?！？").lower()


def _voice_choice(text: str) -> str | None:
    norm = _normalize_voice(text)
    if not norm:
        return None
    # Check membership against any whitelist
    for vocab, code in (
        (VOICE_APPROVE, "a"),
        (VOICE_REJECT, "r"),
        (VOICE_EDIT, "e"),
        (VOICE_SKIP, "s"),
        (VOICE_QUIT, "q"),
    ):
        if norm in (v.lower() for v in vocab):
            return code
        # Fuzzy: substring match
        if any(v.lower() in norm for v in vocab):
            return code
    return None


def _voice_capture() -> str | None:
    """One-shot capture via voice_io.listen. None on failure."""
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
        import voice_io  # type: ignore
    except Exception as e:
        sys.stderr.write(f"[tui] voice unavailable: {e}\n")
        return None
    return voice_io.listen(model_size="small", max_seconds=8)


def _voice_speak(text: str, persona: str = "jarvis") -> None:
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
        import voice_io  # type: ignore
        voice_io.speak(text, persona=persona)
    except Exception as e:
        sys.stderr.write(f"[tui] speak failed: {e}\n")


def review_one(path: Path, voice: bool = False) -> str:
    body = path.read_text(encoding="utf-8")
    print()
    print("═" * 70)
    print(f"  {path.name}    {body.count(chr(10))} lines    {len(body)} chars")
    print("═" * 70)
    print(body)
    print("─" * 70)
    print("(a)pprove  (e)dit  (r)eject  (c)opy  (s)kip  (q)uit ")

    if voice:
        # Read just the draft body, not the header noise
        # Strip the leading "# DRAFT" header lines for cleaner narration
        narration_lines = [ln for ln in body.splitlines() if not ln.startswith("#")]
        narration = "\n".join(narration_lines).strip()
        intro = f"草案を読み上げます。承認は『送信』、却下は『却下』、編集は『編集』、後でなら『次』。"
        _voice_speak(intro + " " + narration[:600], persona="jarvis")
        heard = _voice_capture()
        if heard:
            print(f"[voice heard] {heard}")
            choice = _voice_choice(heard)
            if choice:
                _voice_speak({"a": "承認致しました。", "r": "却下致しました。",
                              "e": "編集モードに入ります。", "s": "次に進みます。",
                              "q": "終了致します。"}.get(choice, "了解致しました。"),
                             persona="jarvis")
                return choice
            print(f"  (voice: '{heard}' unrecognized — falling back to keyboard)")

    while True:
        try:
            choice = input("> ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            return "q"
        if choice in ("a", "approve"):
            dst = _archive(path, "approved")
            print(f"  → approved → {dst}")
            return "a"
        if choice in ("r", "reject"):
            dst = _archive(path, "rejected")
            print(f"  → rejected → {dst}")
            return "r"
        if choice in ("c", "copy"):
            ok = _copy(body)
            print("  → copied to clipboard" if ok else "  (pbcopy not found)")
            continue
        if choice in ("e", "edit"):
            edited = _edit(body)
            dst = _archive(path, "approved", edited=edited)
            print(f"  → edited & approved → {dst}")
            return "e"
        if choice in ("s", "skip"):
            return "s"
        if choice in ("q", "quit", "exit"):
            return "q"
        print("(a/e/r/c/s/q)")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--oldest-first", action="store_true")
    ap.add_argument("--voice", action="store_true",
                    help="Voice mode — JARVIS narrates each draft and listens for verbal commands")
    args = ap.parse_args()

    PENDING.mkdir(parents=True, exist_ok=True)
    drafts = list(PENDING.glob("*.draft"))
    if not drafts:
        print("(no pending drafts)")
        return 0
    drafts.sort(key=lambda p: p.stat().st_mtime,
                reverse=not args.oldest_first)
    print(f"{len(drafts)} drafts queued{'  (voice mode)' if args.voice else ''}")

    handled = 0
    for d in drafts:
        verdict = review_one(d, voice=args.voice)
        if verdict == "q":
            print(f"\nstopped — {handled}/{len(drafts)} reviewed")
            return 0
        if verdict != "s":
            handled += 1
    print(f"\ndone — {handled}/{len(drafts)} reviewed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
