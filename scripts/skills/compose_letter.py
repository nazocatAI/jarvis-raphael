#!/usr/bin/env python3
"""
《第二人格 — 手紙生成》— Formal Japanese letter (拝啓 — 敬具) drafter.

This is for the kind of correspondence that should arrive on paper:
  - 取引先・恩師・年上への礼状
  - お悔やみ・お祝い・お礼
  - 改まった依頼

The structure is fixed by 拝啓 / 時候の挨拶 / 安否伺い / 主文 / 結語 / 敬具 — the
composer fills each slot in master's voice but honors the form.

For casual email use `persona compose email`. For pitch posts use
`persona x thread` or `persona compose blog`.

Usage:
    persona compose letter --to 恩師 --intent "近況報告と御礼"
    persona compose letter --to 取引先 --intent "プロジェクト完了の御礼" --season summer
    persona compose letter --to 恩師 --intent "..." --formality 最敬礼
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from agent import Agent  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parent))
from _persona_base import corpus_block_for, pick_model  # noqa: E402

SEASON_HINTS = {
    "auto": "時候は現時刻 (今日: 2026-06-14、初夏) を反映",
    "spring": "桜・新緑・春の気配",
    "early_summer": "梅雨明け前、若葉、紫陽花",
    "summer": "盛夏、暑中、向暑の候",
    "autumn": "秋晴れ、紅葉、爽涼の候",
    "winter": "寒さ、年の瀬、向寒の候",
    "new_year": "新春、初春の候、賀正",
}

FORMALITY_HINTS = {
    "礼儀": "丁寧体ベース、過度な格式は避ける",
    "敬意": "敬語＋慣用句しっかり",
    "最敬礼": "謹啓〜謹言。極めて改まる。式典・年配・要職向け",
}

PROMPT = """[PERSONA_MODE: master]

《詠唱》《第二人格》発動。日本語の手紙を下書き致します。

{corpus_block}■ 受信者: {to}
■ 関係性: {relationship}
■ 目的・状況: {intent}
■ 季節感: {season_hint}
■ 格式: {formality_hint}
■ 追加制約: {constraints}

■ 構造（必ず以下の順序）:
   1. 頭語 (拝啓 / 謹啓 / 前略 等)
   2. 時候の挨拶 (季節感に応じて)
   3. 安否伺い (相手・自分)
   4. 主文 — 目的を端的に
   5. 結びの挨拶 (今後の祈り or 御礼の重ねがけ)
   6. 結語 (敬具 / 謹言 等、頭語と対応)
   7. 日付・差出人・宛先 (改行配置)

■ 指示:
   1. 上記構造を保ちつつ、マスター（向井地奏）の文体で 1〜2 案。
   2. 各案を以下のフォーマットで出力:

      ─ Draft A ──────────────────
      <本文 — 改行と段下げを明示>
      ────────────────────────

   3. 慣用句は形骸化させず、主旨と整合させる。
   4. 不適切な省略はしない。最敬礼指定なら謹啓〜謹言ペア厳守。
   5. 炎上・誤解リスクが見えれば《警告》併記。
   6. **絶対に投函・送信しない**。下書き提示のみ。
"""


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--to", required=True, help="Recipient label")
    p.add_argument("--intent", required=True, help="Purpose of the letter")
    p.add_argument("--relationship", default="",
                   help="How master knows the recipient")
    p.add_argument("--season", default="auto", choices=list(SEASON_HINTS))
    p.add_argument("--formality", default="敬意", choices=list(FORMALITY_HINTS))
    p.add_argument("--constraints", default="", help="Anything material to include")
    p.add_argument("--ultimate", action="store_true")
    p.add_argument("--fast", action="store_true")
    p.add_argument("--corpus-n", type=int, default=5)
    return p.parse_args()


def main() -> int:
    args = parse_args()
    prompt = PROMPT.format(
        corpus_block=corpus_block_for("note", args.corpus_n,
                                       tone="formal", incoming_text=args.intent),
        to=args.to,
        relationship=args.relationship or "(指定なし)",
        intent=args.intent,
        season_hint=SEASON_HINTS[args.season],
        formality_hint=FORMALITY_HINTS[args.formality],
        constraints=args.constraints or "(なし)",
    )
    model = pick_model(args.fast, args.ultimate)
    agent = Agent(persona="raphael", model=model)
    sys.stderr.write(f"[compose_letter] formality={args.formality} season={args.season} "
                     f"model={model.split('-')[1]}\n")
    sys.stderr.flush()
    agent.send(prompt, stream=True)
    print()
    print("─" * 60)
    print("※ 草案のみ。投函は手動で行ってください。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
