#!/usr/bin/env python3
"""
《第二人格 — プレゼン下書き》— Pitch deck / presentation outline generator.

Produces a slide-by-slide outline in master's voice for:
  - 投資家ピッチ
  - 社内提案
  - 技術カンファレンス LT
  - 顧客向けデモ
  - 共同創業者リクルーティング

Output形式は pitch-video skill とほぼ互換 (slide title + bullets + speaker
notes)、そのまま reveal.js 用に流せる。

Usage:
    persona compose presentation --topic "JARVIS Second-Self" \\
        --audience 投資家 --slides 10 --duration "5min"
    persona compose presentation --topic "..." --style "minimal" --teaser
    persona compose presentation --topic "..." --audience 技術カンファ --lang en
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from agent import Agent  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parent))
from _persona_base import corpus_block_for, pick_model  # noqa: E402


AUDIENCE_HINTS = {
    "投資家": "ストーリー → 課題 → 解 → トラクション → 資金使途 → ASK の構造",
    "社内提案": "現状認識 → 課題定義 → 提案 → コスト/リスク → 次アクション",
    "技術カンファ": "技術的好奇心を刺激、コード/デモ重視、Q&A 想定",
    "顧客デモ": "ベネフィット先行、価格と導入手順を明確に",
    "共同創業者": "ビジョン共有、強み補完、ステークの整理",
    "学会発表": "問題設定 → 関連研究 → 手法 → 評価 → 議論",
}

STYLE_HINTS = {
    "minimal": "1スライド1メッセージ。装飾なし。文字少なめ。",
    "story": "オープニング・ナラティブ・転換点・着地、物語性重視。",
    "data": "数値・図表・ベンチマーク中心。引用元明示。",
    "vision": "未来像 → 現状とのギャップ → 道筋。詩的なコピー許容。",
}

PROMPT = """[PERSONA_MODE: master]

《詠唱》《第二人格》発動。プレゼンテーション・アウトライン下書き。

{corpus_block}■ 題材: {topic}
■ 対象聴衆: {audience}（{audience_hint}）
■ スタイル: {style}（{style_hint}）
■ 言語: {lang}
■ スライド数の目安: {slides} 枚
■ 想定尺: {duration}
■ 追加メモ: {notes}

■ 指示:
   1. マスター（向井地奏）の文体でアウトラインを作成。
   2. 各スライドを以下の形式で:

      ─ Slide N ──
      Title: <タイトル>
      Bullets:
        - <要点 1>
        - <要点 2>
      Speaker Notes: <話す内容、120 字以内>
      Visual: <推奨ビジュアル、ASCII で粗くスケッチ可>
      ────────────

   3. 開始 2 枚はフック、中盤はエビデンス、終盤は ASK / 次アクション。
   4. AI 感のある抽象コピーは禁則。具体・数値・固有名詞を使う。
   5. 炎上・倫理リスクが見えれば《警告》併記。
   6. **絶対に対外発表しない**。下書き提示のみ。
"""

PROMPT_TEASER = """[PERSONA_MODE: master]

《詠唱》プレゼン teaser (3 枚以内の予告編) を生成致します。

{corpus_block}■ 題材: {topic}
■ 対象聴衆: {audience}
■ 言語: {lang}

■ 指示:
   1. 興味を引く 3 枚のアウトライン。フック・1枚で核を伝える・ASK。
   2. 各 1 枚で完結。文字最小限。
   3. **絶対に対外発表しない**。下書き提示のみ。
"""


def parse_args() -> argparse.Namespace:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--topic", required=True)
    ap.add_argument("--audience", default="投資家", choices=list(AUDIENCE_HINTS))
    ap.add_argument("--style", default="story", choices=list(STYLE_HINTS))
    ap.add_argument("--slides", type=int, default=10)
    ap.add_argument("--duration", default="5min")
    ap.add_argument("--lang", default="ja", choices=["ja", "en", "mixed"])
    ap.add_argument("--notes", default="")
    ap.add_argument("--teaser", action="store_true")
    ap.add_argument("--ultimate", action="store_true")
    ap.add_argument("--fast", action="store_true")
    ap.add_argument("--corpus-n", type=int, default=5)
    return ap.parse_args()


def main() -> int:
    args = parse_args()
    cb = corpus_block_for("blog", args.corpus_n,
                           tone=args.style, incoming_text=args.topic)
    if args.teaser:
        prompt = PROMPT_TEASER.format(
            corpus_block=cb,
            topic=args.topic,
            audience=args.audience,
            lang=args.lang,
        )
    else:
        prompt = PROMPT.format(
            corpus_block=cb,
            topic=args.topic,
            audience=args.audience,
            audience_hint=AUDIENCE_HINTS[args.audience],
            style=args.style,
            style_hint=STYLE_HINTS[args.style],
            slides=args.slides,
            duration=args.duration,
            lang=args.lang,
            notes=args.notes or "(なし)",
        )
    model = pick_model(args.fast, args.ultimate)
    agent = Agent(persona="raphael", model=model)
    sys.stderr.write(f"[compose_presentation] audience={args.audience} "
                     f"style={args.style} slides={args.slides}\n")
    sys.stderr.flush()
    agent.send(prompt, stream=True)
    print()
    print("─" * 60)
    print("※ 草案のみ。発表は手動で行ってください。")
    print("※ そのまま pitch-video skill に流せばスライド HTML が生成可。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
