#!/usr/bin/env python3
"""
《第二人格 — LinkedIn 投稿》— Professional-tone LinkedIn post composer.

Different from X (Twitter) in:
  - Long-form OK (1300 char default)
  - Professional tone, but personable
  - Story arc preferred
  - Hashtags at the end, sparingly
  - First-person past tense for case studies

Usage:
    persona compose linkedin-post --topic "JARVIS Second-Self を 30 時間で 53 skill files に育てた話"
    persona compose linkedin-post --topic "..." --form case-study
    persona compose linkedin-post --topic "..." --form announcement
    persona compose linkedin-post --topic "..." --form question  # 問いかけ起点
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
    "case-study":  "I → did X → got Y の物語、過去形ベース、800-1300 字",
    "announcement": "プロダクト/節目の告知、5W1H + コール to アクション",
    "question":     "問いかけ→自分の答え→読者への投げかけ、500-800 字",
    "lesson":       "学び → 失敗 → 教訓、過去形メイン、800-1200 字",
    "list":         "番号付き / 箇条書きで複数ポイント、ヘッダー強調",
}


PROMPT = """[PERSONA_MODE: master]

《詠唱》《第二人格》発動。LinkedIn 投稿下書きを生成致します。

{corpus_block}■ 題材: {topic}
■ 投稿形式: {form} — {form_hint}
■ 言語: {lang}

■ 指示:
   1. マスター（向井地奏）の文体で 1 案。LinkedIn の professional norm を守る。
   2. 最初の 2 行で読者を引き込む (「もっと見る」前で核心を出す)。
   3. AI 感のある抽象コピーは禁則。具体的なエピソード・数値を入れる。
   4. ハッシュタグは末尾に 3-5 個、業界タグを優先。
   5. 改行で読みやすく。一段落 2-3 文。
   6. **絶対に投稿しない**。下書き提示のみ。
"""


def parse_args() -> argparse.Namespace:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--topic", required=True)
    ap.add_argument("--form", default="case-study", choices=list(FORMS))
    ap.add_argument("--lang", default="ja", choices=["ja", "en", "mixed"])
    ap.add_argument("--ultimate", action="store_true")
    ap.add_argument("--fast", action="store_true")
    ap.add_argument("--corpus-n", type=int, default=5)
    return ap.parse_args()


def main() -> int:
    args = parse_args()
    prompt = PROMPT.format(
        corpus_block=corpus_block_for("blog", args.corpus_n,
                                       tone="business", incoming_text=args.topic),
        topic=args.topic,
        form=args.form,
        form_hint=FORMS[args.form],
        lang=args.lang,
    )
    model = pick_model(args.fast, args.ultimate)
    agent = Agent(persona="raphael", model=model)
    sys.stderr.write(f"[linkedin-post] form={args.form} lang={args.lang}\n")
    sys.stderr.flush()
    agent.send(prompt, stream=True)
    print()
    print("─" * 60)
    print("※ 草案のみ。投稿は手動で行ってください。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
