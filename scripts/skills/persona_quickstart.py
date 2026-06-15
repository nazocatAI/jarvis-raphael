#!/usr/bin/env python3
"""
《第二人格 — クイックスタート》— 60-second interactive first-run walkthrough.

For someone new to the system. Walks through:
  1. init (ensures dirs / memory.db / chmod)
  2. doctor (settings sanity check)
  3. corpus seed sampler (offers to add a few master-voice samples now)
  4. first draft (offers a sample channel draft — uses --fast for cost)
  5. summary of next steps

Each step shows what's about to happen and asks for consent. Skippable
with --yes for non-interactive runs.

Usage:
    persona quickstart
    persona quickstart --yes        # accept all prompts
    persona quickstart --no-draft   # skip the live draft (saves Claude tokens)
"""
from __future__ import annotations

import argparse
import subprocess
import sys
import textwrap
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
BIN = ROOT / "bin" / "persona"
CORPUS = ROOT / ".jarvis" / "persona_corpus.jsonl"


def ask(prompt: str, default_yes: bool, auto_yes: bool) -> bool:
    if auto_yes:
        print(f"  → {prompt}  [auto-yes]")
        return True
    suffix = " (Y/n)" if default_yes else " (y/N)"
    try:
        ans = input(f"  → {prompt}{suffix} ").strip().lower()
    except EOFError:
        return default_yes
    if not ans:
        return default_yes
    return ans in ("y", "yes", "はい", "うん")


def banner(text: str, color: str = "amber") -> None:
    bar = "═" * 70
    print()
    print(f"\033[2m{bar}\033[0m")
    print(f"  \033[1m{text}\033[0m")
    print(f"\033[2m{bar}\033[0m")


def step(n: int, title: str, desc: str) -> None:
    print()
    print(f"  \033[33m[{n}/5]\033[0m  \033[1m{title}\033[0m")
    for line in textwrap.wrap(desc, width=64):
        print(f"        \033[2m{line}\033[0m")


def run_cmd(args: list[str], capture: bool = False) -> tuple[int, str]:
    try:
        proc = subprocess.run(args, capture_output=capture, text=capture, timeout=180)
        return proc.returncode, (proc.stdout if capture and proc.stdout else "")
    except subprocess.TimeoutExpired:
        return 124, ""
    except FileNotFoundError as e:
        return 127, str(e)


SAMPLE_SEEDS = [
    ("discord", "casual", "おつかれー、今夜ご飯どうする？"),
    ("discord", "casual", "ちょっと確認したいんだけど、明日の予定空いてる？"),
    ("x", "casual", "ローカルAIで全部完結する世界、もうすぐ来そう。"),
    ("x", "casual", "JARVISっぽい音声会話、低レイテンシで動かしたい。"),
    ("note", "casual", "考えてた件、たぶん前提から見直したほうがいい。"),
]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--yes", action="store_true", help="Accept all prompts")
    ap.add_argument("--no-draft", action="store_true",
                    help="Skip the live draft step (saves Claude tokens)")
    args = ap.parse_args()

    banner("JARVIS Second-Self · Quickstart")
    print()
    print("  60秒で初期セットアップを完了し、初回ドラフトまで通します。")
    print("  各ステップで止まるので、嫌なら n でスキップ可能。")

    # 1. init
    step(1, "init — 必要なディレクトリと memory.db を確保",
         "存在しないものだけ作成。既存ファイルは触らない。")
    if ask("実行しますか?", True, args.yes):
        run_cmd([str(BIN), "init", "--quiet"])
        print("        \033[32m✓ initialized\033[0m")
    else:
        print("        skipped")

    # 2. doctor
    step(2, "doctor — claude CLI / Python / プロンプトファイルの診断",
         "失敗があれば赤、注意は黄、健全は緑。")
    if ask("実行しますか?", True, args.yes):
        rc, out = run_cmd([str(BIN), "doctor"], capture=True)
        # Indent and color result for cleanliness
        for line in out.splitlines():
            print(f"        {line}")
        if rc == 0:
            print(f"        \033[32m✓ doctor green\033[0m")
        else:
            print(f"        \033[31m! doctor reported issues — fix before continuing\033[0m")

    # 3. corpus seed
    step(3, "corpus — 文体サンプルを5件、雛形として追加",
         "後でマスターご自身のサンプルに差し替え推奨。雛形のままでは品質限定的。")
    if CORPUS.exists():
        existing = sum(1 for line in CORPUS.read_text(encoding="utf-8").splitlines() if line.strip())
    else:
        existing = 0
    print(f"        現在のコーパス: {existing} entries")
    if ask("雛形5件を追加しますか?", existing < 20, args.yes):
        added = 0
        for source, tone, text in SAMPLE_SEEDS:
            rc, _ = run_cmd([
                str(BIN), "corpus", "add",
                "--source", source,
                "--tone", tone,
                "--text", text,
            ])
            if rc == 0:
                added += 1
        print(f"        \033[32m✓ +{added} seed entries\033[0m")
        print("        次の一手: \033[2mpersona corpus seed-dir ~/notes --source note\033[0m")

    # 4. first draft
    step(4, "first draft — 試しに1件、master voice で Discord 返信を生成",
         "--fast (Haiku 4.5) で軽く。コストは小さい。"
         " --no-draft で本ステップは省略可。")
    if args.no_draft:
        print("        skipped (--no-draft)")
    elif ask("実行しますか?", True, args.yes):
        print("\033[2m" + "─" * 70 + "\033[0m")
        run_cmd([
            str(BIN), "discord",
            "--from", "Alice",
            "--context", "lunch この前は楽しかった",
            "--text", "今度ご飯どう？",
            "--fast",
        ])
        print("\033[2m" + "─" * 70 + "\033[0m")
        print(f"        \033[32m✓ first draft complete\033[0m")

    # 5. summary
    step(5, "完了 — 次の一手",
         "実運用に入る前に corpus を 20+ に育てるのを強く推奨。")
    print()
    print("        \033[1mNext steps\033[0m")
    print("          1. corpus 育成      → persona corpus seed-dir <your-dir>")
    print("          2. 自走ループ起動    → persona watch  &  または")
    print("                              bash scripts/launchagent/install-all.sh")
    print("          3. Web 承認画面     → projects/jarvis で npm run dev")
    print("                              http://localhost:3000/persona-pending")
    print("          4. 状態確認        → persona status / persona doctor")
    print("          5. 全体ツアー      → persona demo")
    print()
    print("        \033[2m絶対制約: 自動送信なし · シークレットコードなし · kill switch (.jarvis/STOP)\033[0m")
    banner("完了。マスターのご裁可を待ちます。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
