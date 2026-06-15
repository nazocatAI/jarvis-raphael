#!/usr/bin/env python3
"""
《第二人格 — メール作文》— Formal email composer in master's voice.

Generates a complete email (subject + body) given:
  - the recipient relationship
  - the intent / situation
  - any constraints (deadline, attachments, refs)

Outputs in `Subject: ...\\n\\nBody:` format ready to paste into any mail client.

Use cases:
  - Cold outreach
  - Apology / damage control
  - Status update to client
  - Decline / postpone
  - Thank-you note

Usage:
    persona compose email --to "客様" --intent "プロジェクト遅延の謝罪と新スケジュール提案"
    persona compose email --to "投資家" --intent "月次進捗" --tone formal --lang ja
    persona compose email --to "Reviewer" --intent "Cold pitch for the second-self project" --lang en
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

《詠唱》《第二人格》発動。メール下書きを生成致します。

{corpus_block}■ 受信者像: {to}
■ 関係性: {relationship}
■ 目的・状況: {intent}
■ 言語: {lang}
■ トーン: {tone}
■ 追加制約: {constraints}

■ 規範:
   1. マスター（向井地奏）の文体で1〜2案、メールを下書き。
   2. 各案を以下のフォーマットで出力:

      ─ Draft A ──
      Subject: <件名>
      To: {to}

      <本文>

      署名:
      ────────────

   3. 件名は内容を端的に。クリック率より誤読回避を優先。
   4. 本文冒頭は宛先 + 一言。本文末尾は明確な next action または期日。
   5. 約束は事実のみ。推測は「現時点では...」と前置く。
   6. 炎上・法務リスクが見えれば《警告》併記。
   7. **絶対に送信しない**。下書き提示のみ。
"""


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--to", required=True, help="Recipient label (name or role)")
    p.add_argument("--intent", required=True, help="What this email is for")
    p.add_argument("--relationship", default="",
                   help="Hint about your prior relationship with them")
    p.add_argument("--constraints", default="",
                   help="Deadline, attachments, prior threads — anything material")
    p.add_argument("--lang", default="ja", choices=["ja", "en", "mixed"])
    p.add_argument("--tone", default="formal",
                   choices=["formal", "business", "warm", "casual"])
    p.add_argument("--ultimate", action="store_true")
    p.add_argument("--fast", action="store_true")
    p.add_argument("--corpus-n", type=int, default=5)
    return p.parse_args()


def main() -> int:
    args = parse_args()
    prompt = PROMPT.format(
        corpus_block=corpus_block_for("email", args.corpus_n,
                                       tone=args.tone, incoming_text=args.intent),
        to=args.to,
        relationship=args.relationship or "(指定なし)",
        intent=args.intent,
        constraints=args.constraints or "(なし)",
        lang=args.lang,
        tone=args.tone,
    )
    model = pick_model(args.fast, args.ultimate)
    agent = Agent(persona="raphael", model=model)
    sys.stderr.write(f"[compose_email] lang={args.lang} tone={args.tone} "
                     f"model={model.split('-')[1]}\n")
    sys.stderr.flush()
    agent.send(prompt, stream=True)
    print()
    print("─" * 60)
    print("※ 草案のみ。送信は手動で行ってください。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
