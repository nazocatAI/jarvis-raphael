#!/usr/bin/env python3
"""
《第二人格 — プレスリリース》— 5W1H 順守の正式プレスリリース草案。

構成:
  - 報道機関各位 (宛先)
  - 日付・発信者
  - 見出し (主)
  - 副見出し
  - リード文 (5W1H、最重要)
  - 本文 (背景・詳細・引用)
  - 会社概要 (Boilerplate)
  - 連絡先

Usage:
    persona compose press-release \\
        --topic "JARVIS Second-Self v2.12 を公開" \\
        --who "向井地奏 (HACKJPN)" \\
        --when "2026-06-15" \\
        --where "東京" \\
        --why "Claude Max枠で動く代筆AIをリリース"
    persona compose press-release --topic "..." --lang en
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

《詠唱》《第二人格》発動。プレスリリース下書きを生成致します。

{corpus_block}■ 題材: {topic}
■ 5W1H:
   - WHO:   {who}
   - WHEN:  {when}
   - WHERE: {where}
   - WHAT:  {what}
   - WHY:   {why}
   - HOW:   {how}

■ 言語: {lang}
■ 連絡先 (boilerplate 末尾用): {contact}

■ 指示:
   1. マスター（向井地奏）の文体で、業界標準のプレスリリース形式に整形:

      [報道機関各位]                                  {when}
                                              {who}

      [見出し]
      <強い 1 行、結論ファースト>

      [副見出し]
      <数値や具体性を含む 1 行>

      [リード文]
      <5W1H をすべて含む 100-150 字>

      [本文]
      <段落 1: 背景>
      <段落 2: 詳細>
      <段落 3: 数値根拠 / 引用>

      [会社概要]
      <2-3 文>

      [連絡先]
      {contact}

   2. AI 感のある抽象コピー禁則。具体的事実と数値で勝負。
   3. メディア向けなので過度な誇張は避ける。
   4. **絶対に配信しない**。下書き提示のみ。
"""


def parse_args() -> argparse.Namespace:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--topic", required=True)
    ap.add_argument("--who", default="(発信者を指定)")
    ap.add_argument("--when", default="(日付)")
    ap.add_argument("--where", default="(発表場所)")
    ap.add_argument("--what", default="")
    ap.add_argument("--why", default="")
    ap.add_argument("--how", default="")
    ap.add_argument("--contact", default="press@example.com")
    ap.add_argument("--lang", default="ja", choices=["ja", "en", "mixed"])
    ap.add_argument("--ultimate", action="store_true")
    ap.add_argument("--fast", action="store_true")
    ap.add_argument("--corpus-n", type=int, default=5)
    args = ap.parse_args()
    if not args.what:
        args.what = args.topic
    return args


def main() -> int:
    args = parse_args()
    prompt = PROMPT.format(
        corpus_block=corpus_block_for("email", args.corpus_n,
                                       tone="business", incoming_text=args.topic),
        topic=args.topic,
        who=args.who,
        when=args.when,
        where=args.where,
        what=args.what,
        why=args.why or "(WHY を指定)",
        how=args.how or "(HOW を指定)",
        lang=args.lang,
        contact=args.contact,
    )
    model = pick_model(args.fast, args.ultimate)
    agent = Agent(persona="raphael", model=model)
    sys.stderr.write(f"[press-release] topic={args.topic[:40]}...\n")
    sys.stderr.flush()
    agent.send(prompt, stream=True)
    print()
    print("─" * 60)
    print("※ 草案のみ。配信は手動で行ってください。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
