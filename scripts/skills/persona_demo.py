#!/usr/bin/env python3
"""
《第二人格 — デモ》— 60-second self-tour of the second-self system.

Runs without spending Claude tokens. Demonstrates:
  - Where every piece lives
  - What each subcommand does
  - A synthetic end-to-end flow: simulated incoming message → file in
    watch_inbox → would be drafted by watch_loop → would appear in /pending
    → reviewable via TUI or Next.js

Usage:
    persona demo                    # full tour, ~60s reading time
    persona demo --quick            # one-screen summary
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import uuid
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
JARVIS = ROOT / ".jarvis"


def banner(text: str) -> None:
    print()
    print("─" * 60)
    print(f"  {text}")
    print("─" * 60)


def step(label: str, body: str, pause: float = 0.0) -> None:
    print()
    print(f"▸ {label}")
    for line in body.splitlines():
        print(f"    {line}")
    if pause > 0:
        time.sleep(pause)


def demo_quick() -> None:
    print("─── JARVIS Second-Self · Quick Map ────────────────────")
    print("  bin/persona  ──┬──> discord / x / gmail / line / slack / imessage / ...")
    print("                 ├──> corpus  (add / seed-dir / harvest / stats)")
    print("                 ├──> watch + inbox-http  (autonomous draft pipeline)")
    print("                 ├──> pending-tui (terminal review, --voice for JARVIS narration)")
    print("                 ├──> status / doctor / test / init / version")
    print("                 ├──> daily (activity report)")
    print("                 └──> backup (to /Volumes/2)")
    print()
    print("  bin/jarvis    ──> JARVIS persona (--memory / --no-capture / --fast / --ultimate)")
    print("  bin/raphael   ──> 智慧之王《ラファエル》persona (same flags)")
    print()
    print("  All drafting is SEND-FREE by design. Manual approval required.")
    print("───────────────────────────────────────────────────────")


def demo_full(pause_factor: float = 1.0) -> None:
    banner("JARVIS Second-Self · Tour")
    step("1) The personas",
         "raphael.md  — 智慧之王。解析・鑑定・第二人格モード。タグ付き応答。\n"
         "jarvis.md   — 日常常駐。軽快・先読み。\n"
         "両人格とも persona_corpus.jsonl からマスター文体を学習。",
         0.6 * pause_factor)

    step("2) Channels (channel_persona)",
         "discord  / x      / gmail / line / slack /\n"
         "imessage / instagram_dm / facebook_dm\n"
         "それぞれ文字数・トーンの規範を反映した草案を生成。",
         0.6 * pause_factor)

    step("3) Corpus pipeline",
         "persona corpus add --source x --text \"...\"\n"
         "persona corpus seed-dir ~/notes --source note  # 一括取り込み\n"
         "persona harvest --limit 200   # claude-mem から実発話を抽出",
         0.6 * pause_factor)

    step("4) Autonomous loop",
         "外部システム → POST /draft → watch_inbox/*.in\n"
         "    └── persona watch (10s 間隔)\n"
         "        └── Raphael が下書き生成 → pending/*.draft\n"
         "            └── persona pending-tui or Next.js UI で承認\n"
         "                └── pending_archive/<ts>.{approved|rejected}.<id>.draft\n"
         "kill switch: touch .jarvis/STOP",
         0.6 * pause_factor)

    step("5) Training capture (auto)",
         "agent.py の毎回応答が .jarvis/training_candidates.jsonl に蓄積。\n"
         "persona training-capture review → approve/reject で\n"
         "flashmoe/finetune/dataset.jsonl に流す → 将来 LoRA で再学習。",
         0.6 * pause_factor)

    step("6) Memory injection",
         "jarvis --memory \"前回の決定どうだっけ\"\n"
         "  → memory.db から関連エントリを引いて先頭に注入してから応答。",
         0.6 * pause_factor)

    step("7) Voice (optional)",
         "persona discord ... --speak     # 草案を AivisSpeech / VOICEVOX で読み上げ\n"
         "persona pending-tui --voice      # 草案を JARVIS が読む → 声で承認/却下",
         0.6 * pause_factor)

    step("8) Persistence",
         "scripts/launchagent/install.sh で persona watch を Mac 起動時から常駐化。\n"
         "/Volumes/2/JARVIS_BACKUP/ に時刻スタンプ付き rsync バックアップ。",
         0.6 * pause_factor)

    step("9) FlashMoE (local model)",
         "/Users/sou/flashmoe/ — 自社製 20B (active 3B) MoE モデル。\n"
         "calibrate_v2.sh (48 prompts) → expert 使用統計 →\n"
         "prune_experts.py --threshold 0 で未使用 expert を削除して 5% 縮小。\n"
         "目標: Claude 依存をローカルに置き換える。",
         0.6 * pause_factor)

    banner("Demo file flow — synthetic")
    sample = {
        "channel": "discord:#demo",
        "from": "DemoUser",
        "context": "demo tour",
        "text": "（デモ用のサンプルメッセージ）",
        "voice": "master",
    }
    print(f"  以下のような .in を watch_inbox/ に投げ込むと:")
    print()
    for line in json.dumps(sample, ensure_ascii=False, indent=2).splitlines():
        print(f"    {line}")
    print()
    print(f"  watch_loop が拾って、Raphael が PERSONA_MODE: master で")
    print(f"  下書きを生成し pending/*.draft に保存します。")
    print(f"  あとは pending-tui か /persona-pending で承認するだけ。")
    print()

    banner("Status snapshot")
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from persona_status import collect, render_text  # type: ignore
        print(render_text(collect()))
    except Exception as e:
        print(f"  (status unavailable: {e})")

    print()
    print("Tour complete. Next:")
    print("  persona doctor                   # 設定診断")
    print("  persona corpus stats             # コーパス状態")
    print("  persona watch &                  # autonomous loop 起動")
    print("  persona pending-tui              # 承認画面")
    print()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("--no-pause", action="store_true")
    args = ap.parse_args()
    if args.quick:
        demo_quick()
    else:
        demo_full(pause_factor=0.0 if args.no_pause else 1.0)
    return 0


if __name__ == "__main__":
    sys.exit(main())
