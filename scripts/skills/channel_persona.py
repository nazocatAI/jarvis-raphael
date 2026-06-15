#!/usr/bin/env python3
"""
《第二人格 — Generic Channel》— Draft replies for LINE / Slack / iMessage /
Instagram DM / Facebook Messenger / any text channel.

Channel-specific norms (length, tone, formatting) are encoded in
`_persona_base.CHANNEL_PROMPTS`. The same engine, different templates.

**Draft-only**. Never sends.

Usage:
    python channel_persona.py --channel line   --from Alice --text "今日空いてる？"
    python channel_persona.py --channel slack  --from Bob --text "プロジェクトのレビューお願いできます？"
    python channel_persona.py --channel imessage --from Mom --text "今夜ご飯一緒に食べる？"
    python channel_persona.py --channel instagram_dm --from Friend --text "..."

Channels: line / slack / imessage / instagram_dm / facebook_dm
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from agent import Agent  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parent))
from _persona_base import corpus_block_for, pick_model, channel_template, CHANNEL_PROMPTS  # noqa: E402


PROMPT_TEMPLATE = """[PERSONA_MODE: master]

《詠唱》《第二人格》発動。{label} 返信下書きを生成致します。

{corpus_block}■ 受信情報:
   - チャンネル: {label}
   - 送信者: {sender}
   - 関係性/文脈: {context}
   - 本文: 「{text}」

■ チャンネル特性:
   - 文字数目安: {char_limit} 字以内
   - トーン規範: {tone_hint}

■ 指示:
   1. マスター（向井地奏）の文体で返信を1〜2案、下書き致します。
      文体サンプル（上記）が空でなければ、そちらに忠実に。
   2. 文体推定の根拠と確度を明示。
   3. リスク（誤解・炎上・約束破り）が見えれば《警告》併記。
   4. 不明な事実（日程・場所等）はマスターに確認するため空欄表記。
   5. **絶対に送信しない**。下書き提示のみ。
   6. ユーザー指定トーン: {tone}
"""


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--channel", required=True,
                   choices=list(CHANNEL_PROMPTS.keys()),
                   help="Channel to model the reply against")
    p.add_argument("--from", dest="sender", default="")
    p.add_argument("--context", default="")
    p.add_argument("--text", default="")
    p.add_argument("--tone", default="auto")
    p.add_argument("--ultimate", action="store_true")
    p.add_argument("--fast", action="store_true")
    p.add_argument("--corpus-n", type=int, default=5)
    p.add_argument("--speak", action="store_true")
    return p.parse_args()


def main() -> int:
    args = parse_args()

    text = args.text.strip()
    if not text and not sys.stdin.isatty():
        text = sys.stdin.read().strip()
    if not text:
        print("[channel_persona] no text. pass --text or pipe via stdin.",
              file=sys.stderr)
        return 2

    tmpl = channel_template(args.channel)
    prompt = PROMPT_TEMPLATE.format(
        corpus_block=corpus_block_for(args.channel, args.corpus_n,
                                       tone=args.tone, incoming_text=text),
        label=tmpl["label"],
        char_limit=tmpl["char_limit"],
        tone_hint=tmpl["tone_hint"],
        sender=args.sender or "(不明)",
        context=args.context or "(不明)",
        text=text,
        tone=args.tone,
    )

    model = pick_model(args.fast, args.ultimate)
    agent = Agent(persona="raphael", model=model)
    sys.stderr.write(
        f"[channel_persona] channel={args.channel} model={model.split('-')[1]} "
        f"sender={args.sender or '?'}\n"
    )
    sys.stderr.flush()

    draft = agent.send(prompt, stream=True)
    print()
    print("─" * 60)
    print(f"※ 草案のみ ({tmpl['label']}). 送信は手動で行ってください。")

    if args.speak:
        try:
            sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
            import voice_io  # type: ignore
            voice_io.speak(draft, persona="raphael")
        except Exception as e:
            sys.stderr.write(f"[channel_persona] speak failed: {e}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
