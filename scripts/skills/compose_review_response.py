#!/usr/bin/env python3
"""
《第二人格 — レビュー返信》— App Store / Google Play / 食べログ / Amazon
のレビューにマスター文体で返信する草案を生成。

入力レビューのレートに応じて返信戦略を切替:
  - ★5: 御礼 + さらなる関与 (re-engagement)
  - ★3-4: 感謝 + 改善ポイント言及
  - ★1-2: 謝罪 + 具体的アクション + DM 誘導

Usage:
    persona compose review-response --rating 5 --text "..."
    persona compose review-response --rating 2 --text "..." --platform appstore
    persona compose review-response --rating 1 --text "..." --product "Aegion"
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from agent import Agent  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parent))
from _persona_base import corpus_block_for, pick_model  # noqa: E402


STRATEGY = {
    "high": "御礼を伝え、追加の関与経路 (機能リクエスト、コミュニティ) を提示",
    "mid":  "感謝を伝え、レビューで言及された改善ポイントへの対応方針を 1 件示す",
    "low":  "謝罪と共感、根本原因への言及（推測でも誠実に）、DM 誘導で個別対応提案",
}

PLATFORMS = {
    "appstore":   "Apple App Store",
    "play":       "Google Play",
    "tabelog":    "食べログ",
    "google":     "Googleマップ",
    "amazon":     "Amazon",
    "yelp":       "Yelp",
    "other":      "(汎用)",
}


PROMPT = """[PERSONA_MODE: master]

《詠唱》《第二人格》発動。レビュー返信下書きを生成致します。

{corpus_block}■ プラットフォーム: {platform}
■ プロダクト/店舗: {product}
■ レビュー評価: {rating} / 5
■ 戦略: {strategy_hint}
■ レビュー本文:
---
{review_text}
---
■ 言語: {lang}

■ 指示:
   1. マスター（向井地奏）の文体で 1-2 案。
   2. プラットフォーム規範に合わせる (App Store 公式返信スタイル、Yelp の親しさ等)。
   3. 攻撃的レビューでも反論はせず、共感→事実→次アクションの順。
   4. ★1-2 では DM/問合せフォーム誘導を必ず含める。
   5. 200-400 字目安、長すぎず短すぎず。
   6. 炎上・差別表現のリスクが見えれば《警告》併記。
   7. **絶対に投稿しない**。下書き提示のみ。
"""


def parse_args() -> argparse.Namespace:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--rating", type=int, required=True, choices=[1, 2, 3, 4, 5])
    ap.add_argument("--text", default="", help="Review body; or pipe via stdin")
    ap.add_argument("--product", default="(プロダクト名)")
    ap.add_argument("--platform", default="other", choices=list(PLATFORMS))
    ap.add_argument("--lang", default="ja", choices=["ja", "en", "mixed"])
    ap.add_argument("--ultimate", action="store_true")
    ap.add_argument("--fast", action="store_true")
    ap.add_argument("--corpus-n", type=int, default=5)
    return ap.parse_args()


def main() -> int:
    args = parse_args()
    text = args.text.strip()
    if not text and not sys.stdin.isatty():
        text = sys.stdin.read().strip()
    if not text:
        print("[review-response] no review text", file=sys.stderr)
        return 2

    if args.rating >= 5:
        strategy = STRATEGY["high"]
    elif args.rating >= 3:
        strategy = STRATEGY["mid"]
    else:
        strategy = STRATEGY["low"]

    prompt = PROMPT.format(
        corpus_block=corpus_block_for("note", args.corpus_n,
                                       tone="business", incoming_text=text),
        platform=PLATFORMS[args.platform],
        product=args.product,
        rating=args.rating,
        strategy_hint=strategy,
        review_text=text,
        lang=args.lang,
    )
    model = pick_model(args.fast, args.ultimate)
    agent = Agent(persona="raphael", model=model)
    sys.stderr.write(f"[review-response] rating=★{args.rating} platform={args.platform}\n")
    sys.stderr.flush()
    agent.send(prompt, stream=True)
    print()
    print("─" * 60)
    print("※ 草案のみ。投稿は手動で行ってください。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
