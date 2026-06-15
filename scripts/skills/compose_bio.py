#!/usr/bin/env python3
"""
《第二人格 — 自己紹介》— Compose a short bio in master's voice.

For:
  - X profile description (160 chars)
  - LinkedIn-style summary
  - Speaker intro before a talk
  - Email signature line
  - GitHub README bio

Usage:
    persona compose bio                                # default: x profile
    persona compose bio --form linkedin
    persona compose bio --form speaker --topic "FlashMoE"
    persona compose bio --form signature --lang en
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from agent import Agent  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parent))
from _persona_base import corpus_block_for, pick_model  # noqa: E402


FORMS = {
    "x":         "X (Twitter) プロフィール、160字以内、肩書 + 何やってる + 1要素のひっかかり",
    "linkedin":  "ビジネス系プロフィール、3-4文、職務 + 強み + 関心領域",
    "speaker":   "登壇前の他者紹介、2-3文、発表内容と関連する経歴を強調",
    "signature": "メール署名の1行、職務 + 連絡先プレースホルダ",
    "readme":    "GitHub README の About 欄、2-3文、技術スタックと興味分野",
}

PROMPT = """[PERSONA_MODE: master]

《詠唱》《第二人格》発動。自己紹介下書きを生成致します。

{corpus_block}■ 形式: {form} — {form_hint}
■ 言語: {lang}
■ 追加情報: {extra}
■ 強調したいトピック: {topic}

■ 指示:
   1. マスター（向井地奏）の文体で 2 案。
   2. AI 感のある抽象コピー (「次世代」等) は禁則。
   3. 抽象すぎる肩書を避け、具体的に何をやってるかを書く。
   4. 出力本文のみ。
   5. 自動公開しない（下書きのみ）。
"""


def parse_args() -> argparse.Namespace:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--form", default="x", choices=list(FORMS))
    ap.add_argument("--lang", default="ja", choices=["ja", "en", "mixed"])
    ap.add_argument("--topic", default="(指定なし)")
    ap.add_argument("--extra", default="(なし)", help="Additional context — projects, role")
    ap.add_argument("--ultimate", action="store_true")
    ap.add_argument("--fast", action="store_true")
    ap.add_argument("--corpus-n", type=int, default=5)
    return ap.parse_args()


def main() -> int:
    args = parse_args()
    prompt = PROMPT.format(
        corpus_block=corpus_block_for("x", args.corpus_n,
                                       tone="casual", incoming_text=args.topic),
        form=args.form,
        form_hint=FORMS[args.form],
        lang=args.lang,
        topic=args.topic,
        extra=args.extra,
    )
    model = pick_model(args.fast, args.ultimate)
    agent = Agent(persona="raphael", model=model)
    sys.stderr.write(f"[compose_bio] form={args.form} lang={args.lang}\n")
    sys.stderr.flush()
    agent.send(prompt, stream=True)
    print()
    print("─" * 60)
    print("※ 草案のみ。公開は手動で行ってください。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
