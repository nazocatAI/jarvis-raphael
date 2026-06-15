#!/usr/bin/env python3
"""
《第二人格 — 推薦状》— Recommendation letter composer.

For:
  - 採用推薦 (元同僚を別企業へ)
  - 大学院/MBA 出願推薦
  - 研究助成金推薦
  - 業界アワード推薦

Structure:
  - 関係性の説明 (どう知り合ったか、期間)
  - 候補者の強み (具体例 2-3 件)
  - 数値化された成果
  - 推薦の度合いの明示
  - 連絡先

Usage:
    persona compose recommendation-letter \\
        --candidate "田中太郎" --relation "前職で 3 年間直接マネージ" \\
        --strengths "技術力, リーダーシップ, 学習速度"
    persona compose recommendation-letter --candidate "..." --purpose graduate-school
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from agent import Agent  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parent))
from _persona_base import corpus_block_for, pick_model  # noqa: E402


PURPOSES = {
    "hire":            "他企業への採用推薦",
    "graduate-school": "大学院/MBA 出願推薦",
    "grant":           "研究助成金/補助金推薦",
    "award":           "業界アワード推薦",
    "general":         "汎用",
}

LEVELS = {
    "strong":   "強く推薦 (Top 5% 相当の候補に使う)",
    "warm":     "確信を持って推薦",
    "qualified": "条件付き推薦 (要件を満たすが特筆すべき強みは限定的)",
}


PROMPT = """[PERSONA_MODE: master]

《詠唱》《第二人格》発動。推薦状下書きを生成致します。

{corpus_block}■ 候補者: {candidate}
■ 推薦目的: {purpose_hint}
■ 関係性: {relation}
■ 強み (キーワード): {strengths}
■ 具体エピソード (任意): {anecdote}
■ 数値根拠 (任意): {numbers}
■ 推薦の度合い: {level_hint}
■ 言語: {lang}

■ 指示:
   1. マスター（向井地奏）の文体で 1 通完結。
   2. 構造:

      [日付]
      [宛先 — 指定なければ "選考担当者各位"]

      <段落 1: 自己紹介 + 候補者との関係>
      <段落 2: 候補者の強み (具体例 2-3 件)>
      <段落 3: 数値化された成果>
      <段落 4: 推薦の度合いと推薦理由のまとめ>

      [署名 + 連絡先プレースホルダ]

   3. 抽象的な賛辞 (「素晴らしい人物」等) は禁則。具体行動で示す。
   4. 候補者が苦手な領域も正直に短く言及 (信頼性のため)。
   5. **絶対に送付しない**。下書き提示のみ。
"""


def parse_args() -> argparse.Namespace:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--candidate", required=True)
    ap.add_argument("--purpose", default="hire", choices=list(PURPOSES))
    ap.add_argument("--relation", default="(関係性を指定)")
    ap.add_argument("--strengths", default="")
    ap.add_argument("--anecdote", default="")
    ap.add_argument("--numbers", default="")
    ap.add_argument("--level", default="warm", choices=list(LEVELS))
    ap.add_argument("--lang", default="ja", choices=["ja", "en", "mixed"])
    ap.add_argument("--ultimate", action="store_true")
    ap.add_argument("--fast", action="store_true")
    ap.add_argument("--corpus-n", type=int, default=5)
    return ap.parse_args()


def main() -> int:
    args = parse_args()
    prompt = PROMPT.format(
        corpus_block=corpus_block_for("note", args.corpus_n,
                                       tone="formal", incoming_text=args.candidate),
        candidate=args.candidate,
        purpose_hint=PURPOSES[args.purpose],
        relation=args.relation,
        strengths=args.strengths or "(指定なし)",
        anecdote=args.anecdote or "(任意)",
        numbers=args.numbers or "(任意)",
        level_hint=LEVELS[args.level],
        lang=args.lang,
    )
    model = pick_model(args.fast, args.ultimate)
    agent = Agent(persona="raphael", model=model)
    sys.stderr.write(f"[recommendation] candidate={args.candidate} level={args.level}\n")
    sys.stderr.flush()
    agent.send(prompt, stream=True)
    print()
    print("─" * 60)
    print("※ 草案のみ。送付は手動で行ってください。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
