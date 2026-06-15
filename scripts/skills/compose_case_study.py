#!/usr/bin/env python3
"""
《第二人格 — ケーススタディ》— Single-page customer / project case study.

Structure follows the canonical SaaS-style case study:
  - Challenge (元の課題)
  - Approach (解決アプローチ)
  - Result (定量結果)
  - Quote (関係者の声)
  - Lesson Learned (学び)

Usage:
    persona compose case-study \\
        --client "HACKJPN" --challenge "代筆コストが月100時間" \\
        --result "9/9 E2Eスモーク green、57 skill files, ¥0/月で運用"
    persona compose case-study --client "..." --lang en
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

《詠唱》《第二人格》発動。ケーススタディ下書きを生成致します。

{corpus_block}■ クライアント/プロジェクト名: {client}
■ 元の課題 (Challenge): {challenge}
■ 解決アプローチ (Approach): {approach}
■ 定量結果 (Result): {result}
■ 関係者引用 (Quote, 任意): {quote}
■ 言語: {lang}

■ 指示:
   1. マスター（向井地奏）の文体で、以下の構造で 1 枚に収まる長さに整形:

      ─ Case Study: {client} ─

      Challenge / 課題
      <1 段落、定性 + 定量>

      Approach / アプローチ
      <2 段落、選択肢の比較含む>

      Result / 結果
      <定量結果、Before/After 表があれば優先>

      Quote / 引用
      <1-2 文の関係者発言、無ければ省略>

      Lesson / 学び
      <1 段落、汎用化可能な教訓>

   2. AI 感のある抽象コピー禁則。具体的な数値・固有名詞を使う。
   3. 競合をけなさない、自己賞賛はしない、事実で勝負。
   4. **絶対に公開しない**。下書き提示のみ。
"""


def parse_args() -> argparse.Namespace:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--client", required=True)
    ap.add_argument("--challenge", default="(課題を指定)")
    ap.add_argument("--approach", default="(アプローチを指定)")
    ap.add_argument("--result", default="(結果を指定)")
    ap.add_argument("--quote", default="")
    ap.add_argument("--lang", default="ja", choices=["ja", "en", "mixed"])
    ap.add_argument("--ultimate", action="store_true")
    ap.add_argument("--fast", action="store_true")
    ap.add_argument("--corpus-n", type=int, default=5)
    return ap.parse_args()


def main() -> int:
    args = parse_args()
    prompt = PROMPT.format(
        corpus_block=corpus_block_for("blog", args.corpus_n,
                                       tone="business", incoming_text=args.client),
        client=args.client,
        challenge=args.challenge,
        approach=args.approach,
        result=args.result,
        quote=args.quote or "(任意)",
        lang=args.lang,
    )
    model = pick_model(args.fast, args.ultimate)
    agent = Agent(persona="raphael", model=model)
    sys.stderr.write(f"[case-study] client={args.client}\n")
    sys.stderr.flush()
    agent.send(prompt, stream=True)
    print()
    print("─" * 60)
    print("※ 草案のみ。公開は手動で行ってください。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
