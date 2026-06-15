#!/usr/bin/env python3
"""
《第二人格 — X スレッド生成》— Draft a multi-tweet X thread in master's voice.

Takes a topic / argument / story seed and produces N connected tweets:
  - tweet 1: hook (must stand alone, beats a teaser)
  - tweet 2..N-1: build / examples / evidence
  - tweet N: takeaway or call-to-action

Each tweet ≤ 140 characters (Japanese) / 280 (English mixed). Smooth carryover
between consecutive tweets is essential. Threading numbering optional.

Draft-only. Never posts.

Usage:
    persona x thread "FlashMoE 20B プロジェクト" --tweets 5
    persona x thread "Local AI development on M1" --tweets 7 --lang en
    persona x thread "..." --tweets 5 --tone casual --no-numbering
    persona x thread "..." --tweets 5 --include-cta "詳細はリプで"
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

《詠唱》《第二人格》発動。X スレッド ({n_tweets} 本) 下書きを生成致します。

{corpus_block}■ 題材: {topic}
■ 言語: {lang}
■ トーン: {tone}
■ ナンバリング: {numbering}
■ CTA(任意): {cta}

■ 規範:
   - 各ツイート単独でも意味が通る。ただし連続で読むと flow が立ち上がる。
   - 1本目はフック (teaser ではなく結論 or 強い問いかけ)。
   - 中盤は具体例・データ・脇道のショート小ネタ。
   - 最終本は takeaway か CTA。CTA 指定があればそれを使う。
   - 日本語: 140 字以内/本。英語/混在: 280 字以内/本。
   - マスター文体に忠実 (corpus サンプル参照)。
   - ハッシュタグは1〜2個程度、終端付近に。

■ 出力フォーマット:

   ─ Thread 案 1 ───
   1/{n_tweets}: <本文>
   2/{n_tweets}: <本文>
   ...
   {n_tweets}/{n_tweets}: <本文>
   ──────────────

■ 指示:
   1. 案 A と案 B、 2 案を生成。
   2. 各案の冒頭ツイートに、フック狙いの根拠を1行コメント (「→ 数字でフックする狙い」等)。
   3. 炎上リスクが見えれば《警告》併記。
   4. **絶対に投稿しない**。下書き提示のみ。
"""


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("topic")
    p.add_argument("--tweets", type=int, default=5)
    p.add_argument("--lang", default="ja", choices=["ja", "en", "mixed"])
    p.add_argument("--tone", default="auto")
    p.add_argument("--numbering", default="1/N",
                   choices=["1/N", "1.", "none"])
    p.add_argument("--include-cta", dest="cta", default="")
    p.add_argument("--ultimate", action="store_true")
    p.add_argument("--fast", action="store_true")
    p.add_argument("--corpus-n", type=int, default=8)
    return p.parse_args()


def main() -> int:
    args = parse_args()
    prompt = PROMPT.format(
        corpus_block=corpus_block_for("x", args.corpus_n,
                                       tone=args.tone, incoming_text=args.topic),
        topic=args.topic,
        lang=args.lang,
        tone=args.tone,
        numbering={"1/N": "1/N 形式", "1.": "1. 形式", "none": "なし"}[args.numbering],
        cta=args.cta or "(なし)",
        n_tweets=args.tweets,
    )
    model = pick_model(args.fast, args.ultimate)
    agent = Agent(persona="raphael", model=model)
    sys.stderr.write(f"[x_thread] tweets={args.tweets} lang={args.lang} "
                     f"model={model.split('-')[1]}\n")
    sys.stderr.flush()
    agent.send(prompt, stream=True)
    print()
    print("─" * 60)
    print("※ 草案のみ。投稿は手動で行ってください。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
