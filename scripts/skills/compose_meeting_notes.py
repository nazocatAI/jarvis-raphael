#!/usr/bin/env python3
"""
《第二人格 — ミーティングノート整理》— Turn raw notes / transcripts into
structured meeting minutes in master's voice.

Input is messy real-world notes (bullets, half-sentences, abbreviations).
Output is:
  - Summary (1 paragraph)
  - Decisions (bulleted)
  - Action items (with owner + due date if inferable)
  - Open questions
  - Next meeting hooks

Usage:
    persona compose meeting-notes < transcript.txt
    persona compose meeting-notes --raw "10:00 開始. 田中: ..." --topic "週次定例"
    persona compose meeting-notes --raw "..." --owner-default "向井地"
    persona compose meeting-notes --raw "..." --lang en
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from agent import Agent  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parent))
from _persona_base import corpus_block_for, pick_model  # noqa: E402


PROMPT = """[PERSONA_MODE: master]

《詠唱》《第二人格》発動。ミーティングノート整理を実行致します。

{corpus_block}■ 議題/コンテキスト: {topic}
■ デフォルトオーナー (action item の責任者が不明な場合): {owner_default}
■ 言語: {lang}

■ 生ノート / 文字起こし:
---
{raw}
---

■ 指示:
   1. マスター（向井地奏）の文体で、以下の構造で出力:

      ─ Summary ──
      <1段落>

      ─ Decisions ──
      - <決定事項>
      - ...

      ─ Action Items ──
      | Owner | Action | Due |
      |---|---|---|
      | ... | ... | ... |

      ─ Open Questions ──
      - <未決事項>

      ─ Next Meeting Hooks ──
      - <次回までに確認すべき/持ち帰り事項>

   2. 不明・推測の項目は「(要確認)」と明示。
   3. 個人を特定可能な情報はマスキング不要、ただし機微情報は《警告》で別出し。
   4. **絶対に共有しない**。下書き提示のみ。
"""


def parse_args() -> argparse.Namespace:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--raw", default="", help="Raw notes; or pipe via stdin")
    ap.add_argument("--topic", default="(指定なし)")
    ap.add_argument("--owner-default", default="向井地")
    ap.add_argument("--lang", default="ja", choices=["ja", "en", "mixed"])
    ap.add_argument("--ultimate", action="store_true")
    ap.add_argument("--fast", action="store_true")
    ap.add_argument("--corpus-n", type=int, default=5)
    return ap.parse_args()


def main() -> int:
    args = parse_args()
    raw = args.raw.strip()
    if not raw and not sys.stdin.isatty():
        raw = sys.stdin.read().strip()
    if not raw:
        print("[meeting-notes] no input — pass --raw or pipe via stdin", file=sys.stderr)
        return 2

    prompt = PROMPT.format(
        corpus_block=corpus_block_for("note", args.corpus_n,
                                       tone="business", incoming_text=args.topic),
        topic=args.topic,
        owner_default=args.owner_default,
        lang=args.lang,
        raw=raw[:8000],
    )
    model = pick_model(args.fast, args.ultimate)
    agent = Agent(persona="raphael", model=model)
    sys.stderr.write(f"[meeting-notes] {len(raw)} chars in · "
                     f"model={model.split('-')[1]}\n")
    sys.stderr.flush()
    agent.send(prompt, stream=True)
    print()
    print("─" * 60)
    print("※ 草案のみ。共有は手動で行ってください。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
