#!/usr/bin/env python3
"""
《第二人格 — Discord》— Draft Discord replies in master's voice via Raphael.

This skill is **draft-only** by design: it never sends a message on its own.
The flow is always:

    1. You paste the incoming Discord message (text + sender + context).
    2. Raphael (in PERSONA_MODE: master) drafts a reply that mimics your style.
    3. You see the draft, edit it if needed, then send it yourself.

This is the safe v0.1 of the second-self project. Auto-fetch and assisted-send
are intentionally left for a later phase, after we trust the draft quality.

Usage:
    # Inline
    python discord_persona.py --from "Alice" --text "今度ご飯どう？"
    python discord_persona.py --from "Alice" --channel "#general" \\
        --context "前回は2週間前に渋谷で会った" --text "今度ご飯どう？"

    # Via stdin
    echo "今度ご飯どう？" | python discord_persona.py --from "Alice"

    # Persona override
    python discord_persona.py --voice raphael --text "プロジェクト進捗は？"
    #   → in-character Raphael reply (not master-voice draft)

    # Tone override
    python discord_persona.py --tone formal --text "..."
    python discord_persona.py --tone casual --text "..."
"""
from __future__ import annotations

import argparse
import json
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from agent import Agent  # noqa: E402

CORPUS_PATH = Path(__file__).resolve().parent.parent.parent / ".jarvis" / "persona_corpus.jsonl"
CORPUS_INJECT_DEFAULT = 5


def _load_corpus_samples(n: int, source: str | None = None) -> list[dict]:
    """Pull N random master-voice samples for prompt injection. Empty list if no corpus."""
    if not CORPUS_PATH.exists():
        return []
    pool: list[dict] = []
    with CORPUS_PATH.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                e = json.loads(line)
            except json.JSONDecodeError:
                continue
            if source and e.get("source") != source:
                continue
            pool.append(e)
    if not pool:
        return []
    return random.sample(pool, min(n, len(pool)))


def _render_corpus_block(samples: list[dict]) -> str:
    if not samples:
        return ""
    lines = ["■ マスター文体サンプル (persona_corpus より):"]
    for i, e in enumerate(samples, 1):
        src = e.get("source", "?")
        tone = e.get("tone", "?")
        text = (e.get("text") or "").strip()
        if len(text) > 240:
            text = text[:237] + "…"
        lines.append(f"   [{i}/{src}/{tone}] {text}")
    lines.append("")
    return "\n".join(lines)


VOICE_MASTER = "master"
VOICE_RAPHAEL = "raphael"
VOICE_JARVIS = "jarvis"

PROMPT_MASTER_DRAFT = """[PERSONA_MODE: master]

《詠唱》《第二人格》発動。Discord 返信下書きを生成致します。

{corpus_block}■ 受信情報:
   - 送信者: {sender}
   - チャンネル: {channel}
   - 関係性/文脈: {context}
   - 本文: 「{text}」

■ 指示:
   1. マスター（向井地奏）の文体で返信を1〜2案、下書き致します。
      文体サンプル（上記）が空でなければ、そちらに忠実に。
   2. 文体推定の根拠と確度を明示。
   3. リスク（誤解・炎上・約束破り）が見えれば《警告》併記。
   4. 不明な事実（日程・場所等）はマスターに確認するため空欄表記。
   5. **絶対に送信しない**。下書き提示のみ。
   6. トーン指定: {tone}
"""

PROMPT_RAPHAEL_REPLY = """《詠唱》Discord 返信生成致します。
ラファエルとして、智慧之王の人格を保ったまま回答下さい。

■ 受信情報:
   - 送信者: {sender}
   - チャンネル: {channel}
   - 関係性/文脈: {context}
   - 本文: 「{text}」

■ 指示:
   - ラファエル人格・敬語・タグ付き。
   - Discord に貼ることを想定し、Markdown は最小限。
   - 1,500 文字以内。
"""

PROMPT_JARVIS_REPLY = """JARVISとして、軽快に応答下さい。
Discord に貼ることを想定し、Markdown は最小限、1,500 文字以内。

■ 受信:
   - From: {sender}
   - Channel: {channel}
   - Context: {context}
   - Body: {text}
"""

TEMPLATES = {
    VOICE_MASTER: PROMPT_MASTER_DRAFT,
    VOICE_RAPHAEL: PROMPT_RAPHAEL_REPLY,
    VOICE_JARVIS: PROMPT_JARVIS_REPLY,
}


def build_prompt(voice: str, *, sender: str, channel: str, context: str,
                 text: str, tone: str, corpus_n: int) -> str:
    template = TEMPLATES[voice]
    corpus_block = ""
    if voice == VOICE_MASTER and corpus_n > 0:
        corpus_block = _render_corpus_block(
            _load_corpus_samples(corpus_n, source="discord")
            or _load_corpus_samples(corpus_n)
        )
    fmt = dict(
        sender=sender or "(不明)",
        channel=channel or "(指定なし)",
        context=context or "(不明)",
        text=text.strip(),
        tone=tone or "auto",
    )
    if "{corpus_block}" in template:
        fmt["corpus_block"] = corpus_block
    return template.format(**fmt)


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description="Discord reply drafter — draft-only, never sends.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    p.add_argument("--from", dest="sender", default="",
                   help="Sender display name")
    p.add_argument("--channel", default="",
                   help="Channel name or DM tag (e.g. #general, DM)")
    p.add_argument("--context", default="",
                   help="Relationship / prior conversation hint")
    p.add_argument("--text", default="",
                   help="Incoming message text (or pipe via stdin)")
    p.add_argument("--voice", choices=list(TEMPLATES),
                   default=VOICE_MASTER,
                   help="Reply voice: master (default) / raphael / jarvis")
    p.add_argument("--tone", default="auto",
                   help="Tone hint: auto / casual / formal / business")
    p.add_argument("--ultimate", action="store_true",
                   help="Use Opus 4.7 for the draft (heavy / slow / accurate)")
    p.add_argument("--fast", action="store_true",
                   help="Use Haiku 4.5 for the draft (light / fast)")
    p.add_argument("--corpus-n", type=int, default=CORPUS_INJECT_DEFAULT,
                   help="How many corpus samples to inject (0 = none)")
    p.add_argument("--speak", action="store_true",
                   help="Read the draft aloud through voice_io.py after rendering")
    p.add_argument("--critic", action="store_true",
                   help="Second-pass self-review: Raphael critiques and revises the draft")
    return p.parse_args()


def main() -> int:
    args = parse_args()

    text = args.text.strip()
    if not text and not sys.stdin.isatty():
        text = sys.stdin.read().strip()
    if not text:
        print("[discord_persona] no message text. pass --text or pipe via stdin.",
              file=sys.stderr)
        return 2

    prompt = build_prompt(
        args.voice,
        sender=args.sender,
        channel=args.channel,
        context=args.context,
        text=text,
        tone=args.tone,
        corpus_n=args.corpus_n,
    )

    if args.ultimate:
        model = "claude-opus-4-7"
    elif args.fast:
        model = "claude-haiku-4-5-20251001"
    else:
        model = "claude-sonnet-4-6"

    # Voice → persona mapping: master/raphael use Raphael; jarvis uses JARVIS.
    persona = VOICE_JARVIS if args.voice == VOICE_JARVIS else VOICE_RAPHAEL
    agent = Agent(persona=persona, model=model)

    sys.stderr.write(
        f"[discord_persona] voice={args.voice} persona={persona} "
        f"model={model.split('-')[1]} sender={args.sender or '?'}\n"
    )
    sys.stderr.flush()

    draft = agent.send(prompt, stream=True)
    print()

    if args.critic:
        critic_prompt = (
            "《詠唱》自己鑑定致します。直前の草案を、以下の観点で批判的に再点検下さい:\n"
            "1. マスターの文体から乖離していないか (確度%で評価)\n"
            "2. 誤解・炎上を招く語感がないか\n"
            "3. 約束破り・矛盾がないか\n"
            "4. もっと短く・自然にできないか\n"
            "問題があれば修正版を《代筆》タグで提示。問題なければ「修正不要」と結論。"
        )
        print("─" * 60)
        print("[critic] 自己鑑定中…")
        agent.send(critic_prompt, stream=True)
        print()

    print("─" * 60)
    print("※ 草案のみ。送信は手動で行ってください。")

    if args.speak:
        try:
            sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
            import voice_io  # type: ignore
            tts_persona = "raphael" if args.voice != VOICE_JARVIS else "jarvis"
            voice_io.speak(draft, persona=tts_persona)
        except Exception as e:
            sys.stderr.write(f"[discord_persona] speak failed: {e}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
