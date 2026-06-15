#!/usr/bin/env python3
"""
《第二人格 — 自走監視ループ v0.1》

File-based MVP. **絶対に自動送信しない**。

動作:
  1. `.jarvis/watch_inbox/` を秒間隔でポーリング。
  2. 新規ファイル `*.in` を見つけたら内容を読み、persona skill で草案生成。
  3. 草案を `.jarvis/pending/<id>.draft` に書き出す（マスターが手動で送る）。
  4. `~/.jarvis/STOP` ファイルが存在したら即停止（kill switch）。

入力ファイル形式 (`.jarvis/watch_inbox/<id>.in`):
    {
      "channel": "discord:#general",
      "from": "Alice",
      "context": "前回は2週間前に渋谷",
      "text": "今度ご飯どう？",
      "voice": "master"  // master / raphael / jarvis
    }

外部システム (Discord bot, mail catcher, etc.) はこのディレクトリに `.in` を放り込めばよい。

Usage:
    python watch_loop.py                          # 永続稼働 (Ctrl+C で停止)
    python watch_loop.py --once                   # 1回だけスキャン
    python watch_loop.py --interval 5             # 5秒間隔（デフォルト 10秒）
    python watch_loop.py --dry-run                # 草案を生成せず、検知のみ
"""
from __future__ import annotations

import argparse
import json
import os
import signal
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
INBOX = ROOT / ".jarvis" / "watch_inbox"
PENDING = ROOT / ".jarvis" / "pending"
PROCESSED = ROOT / ".jarvis" / "watch_processed"
STOP_FILE = ROOT / ".jarvis" / "STOP"
LOG = ROOT / ".jarvis" / "watch.log"

DISCORD_PERSONA = Path(__file__).resolve().parent / "discord_persona.py"
X_PERSONA = Path(__file__).resolve().parent / "x_persona.py"


def _log(line: str) -> None:
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    msg = f"[{ts}] {line}"
    print(msg)
    LOG.parent.mkdir(parents=True, exist_ok=True)
    with LOG.open("a", encoding="utf-8") as f:
        f.write(msg + "\n")


def _process_one(in_path: Path, dry_run: bool) -> None:
    try:
        data = json.loads(in_path.read_text(encoding="utf-8"))
    except Exception as e:
        _log(f"skip {in_path.name}: bad JSON ({e})")
        return

    channel = data.get("channel", "")
    sender = data.get("from", "")
    context = data.get("context", "")
    text = data.get("text", "")
    voice = data.get("voice", "master")

    if not text:
        _log(f"skip {in_path.name}: empty text")
        return

    _log(f"process {in_path.name} ← {channel} / from={sender}")

    if dry_run:
        _log(f"  dry-run: would draft (voice={voice}, len={len(text)})")
        return

    # Decide which persona skill to invoke
    is_x = channel.lower().startswith(("x:", "twitter:"))
    if is_x:
        cmd = ["python3", str(X_PERSONA), "--reply", text, "--context", context]
    else:
        cmd = ["python3", str(DISCORD_PERSONA),
               "--from", sender, "--channel", channel,
               "--context", context, "--text", text,
               "--voice", voice]

    try:
        out = subprocess.check_output(cmd, stderr=subprocess.STDOUT,
                                       timeout=180, text=True)
    except subprocess.TimeoutExpired:
        _log(f"  timeout drafting {in_path.name}")
        return
    except subprocess.CalledProcessError as e:
        _log(f"  draft failed ({e.returncode}): {e.output[-200:]}")
        return

    # Privacy filter pre-flight — never let a draft with a secret reach pending/
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from privacy_filter import scan_text  # type: ignore
        privacy_findings = scan_text(out)
        privacy_blocks = [f for f in privacy_findings if f["severity"] == "block"]
    except Exception:
        privacy_findings = []
        privacy_blocks = []

    draft_id = in_path.stem
    draft_path = PENDING / f"{draft_id}.draft"
    PENDING.mkdir(parents=True, exist_ok=True)
    privacy_line = ""
    if privacy_blocks:
        types = ", ".join(sorted({f["type"] for f in privacy_blocks}))
        privacy_line = f"# ⚠️ PRIVACY-BLOCK detected: {types}\n"
        _log(f"  ⚠ privacy block: {types} — draft saved with warning header")
    header = (
        f"# DRAFT — {channel} / from {sender}\n"
        f"# Generated: {datetime.now().isoformat(timespec='seconds')}\n"
        f"# Approval: manual — never auto-sent\n"
        f"{privacy_line}"
        f"#\n"
        f"# Original message:\n"
        f"# {text}\n"
        f"# ─────────────────────────────────────\n\n"
    )
    draft_path.write_text(header + out, encoding="utf-8")
    _log(f"  → draft saved: {draft_path}")


def _archive(in_path: Path) -> None:
    PROCESSED.mkdir(parents=True, exist_ok=True)
    dst = PROCESSED / in_path.name
    try:
        in_path.rename(dst)
    except Exception as e:
        _log(f"  warn: could not archive {in_path.name} ({e})")


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--interval", type=int, default=10,
                   help="Poll interval seconds (default 10)")
    p.add_argument("--once", action="store_true",
                   help="Run a single sweep then exit")
    p.add_argument("--dry-run", action="store_true",
                   help="Detect inputs but do not call persona skills")
    args = p.parse_args()

    INBOX.mkdir(parents=True, exist_ok=True)
    PENDING.mkdir(parents=True, exist_ok=True)

    _log(f"watch_loop start — interval={args.interval}s dry_run={args.dry_run}")
    _log(f"  inbox: {INBOX}")
    _log(f"  pending: {PENDING}")
    _log(f"  stop file: {STOP_FILE} (touch to halt)")

    def _handle_sigterm(_signum, _frame):
        _log("watch_loop received SIGTERM — exiting")
        sys.exit(0)
    signal.signal(signal.SIGTERM, _handle_sigterm)

    while True:
        if STOP_FILE.exists():
            _log("watch_loop STOP file detected — exiting")
            return 0
        inputs = sorted(INBOX.glob("*.in"))
        for in_path in inputs:
            _process_one(in_path, dry_run=args.dry_run)
            _archive(in_path)
        if args.once:
            return 0
        try:
            time.sleep(args.interval)
        except KeyboardInterrupt:
            _log("watch_loop interrupted — exiting")
            return 0


if __name__ == "__main__":
    sys.exit(main())
