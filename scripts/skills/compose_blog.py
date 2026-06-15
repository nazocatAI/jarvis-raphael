#!/usr/bin/env python3
"""
《第二人格 — ブログ記事生成》— Long-form blog post draft in master's voice.

Outputs: title candidates + outline + 1 full draft (or 2-paragraph teaser).

Usage:
    persona compose blog --topic "ローカル AI 開発のリアル"
    persona compose blog --topic "..." --length short  # ~600字
    persona compose blog --topic "..." --length long   # ~3000字
    persona compose blog --topic "..." --teaser-only   # 200字 hook のみ
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from agent import Agent  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parent))
from _persona_base import corpus_block_for, pick_model  # noqa: E402

LENGTHS = {
    "short": "約 600 字",
    "medium": "約 1500 字",
    "long": "約 3000 字",
}

PROMPT = """[PERSONA_MODE: master]

《詠唱》《第二人格》発動。ブログ記事下書きを生成致します。

{corpus_block}■ 題材: {topic}
■ 想定読者: {audience}
■ 言語: {lang}
■ トーン: {tone}
■ 目安字数: {length}

■ 指示:
   1. タイトル案を 3 個 (フック狙い・要点狙い・問いかけ狙い)。
   2. 見出し付きアウトライン（4〜7セクション）。
   3. 各セクション一文サマリ。
   4. 推奨タイトルで本文を執筆 (目安字数: {length})。
   5. 出力先頭で簡潔に文体推定根拠を添える。
   6. 炎上・誤情報リスクが見えれば《警告》併記。
   7. **絶対に投稿しない**。下書き提示のみ。
"""

PROMPT_TEASER = """[PERSONA_MODE: master]

《詠唱》《第二人格》発動。ブログ teaser (200字以内) を 3 案、生成致します。

{corpus_block}■ 題材: {topic}
■ 言語: {lang}

■ 指示:
   1. クリックさせるフック 3 案 (タイトル + 1〜2文の本文 hook、各 200 字以内)。
   2. それぞれ狙い (希少性/権威/物語/数値/疑問) を 1 行コメント。
   3. **絶対に投稿しない**。下書き提示のみ。
"""


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--topic", required=True)
    p.add_argument("--audience", default="技術系の読者")
    p.add_argument("--lang", default="ja", choices=["ja", "en", "mixed"])
    p.add_argument("--tone", default="auto",
                   choices=["auto", "casual", "formal", "tech"])
    p.add_argument("--length", default="medium", choices=list(LENGTHS))
    p.add_argument("--teaser-only", action="store_true")
    p.add_argument("--ultimate", action="store_true")
    p.add_argument("--fast", action="store_true")
    p.add_argument("--corpus-n", type=int, default=5)
    return p.parse_args()


def main() -> int:
    args = parse_args()
    cb = corpus_block_for("blog", args.corpus_n,
                           tone=args.tone, incoming_text=args.topic)
    if args.teaser_only:
        prompt = PROMPT_TEASER.format(corpus_block=cb, topic=args.topic, lang=args.lang)
    else:
        prompt = PROMPT.format(
            corpus_block=cb,
            topic=args.topic,
            audience=args.audience,
            lang=args.lang,
            tone=args.tone,
            length=LENGTHS[args.length],
        )
    model = pick_model(args.fast, args.ultimate)
    agent = Agent(persona="raphael", model=model)
    sys.stderr.write(f"[compose_blog] length={args.length} teaser={args.teaser_only}\n")
    sys.stderr.flush()
    agent.send(prompt, stream=True)
    print()
    print("─" * 60)
    print("※ 草案のみ。投稿は手動で行ってください。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
