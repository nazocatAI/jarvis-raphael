#!/usr/bin/env python3
"""
《第二人格 — お断り》— Polite decline / refusal letter composer.

For:
  - 営業を断る
  - 登壇依頼を断る
  - 共同創業/採用オファーを断る
  - 取材依頼を断る
  - 投資オファーを断る

戦略:
  - 感謝 → 簡潔な理由 → 関係維持の意図 → 代替案 (可能なら)

Usage:
    persona compose decline --kind sales --topic "SaaS 営業" --reason "ニーズ合わず"
    persona compose decline --kind speaking --topic "技術カンファ登壇" \\
        --reason "スケジュール不能" --bridge "来年は前向き"
    persona compose decline --kind job-offer --topic "..." --tone warm
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from agent import Agent  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parent))
from _persona_base import corpus_block_for, pick_model  # noqa: E402


KINDS = {
    "sales":       "営業/商談オファー",
    "speaking":    "登壇/講演依頼",
    "job-offer":   "採用オファー/共同創業",
    "press":       "取材/インタビュー依頼",
    "investment":  "投資オファー (vc, angel)",
    "collab":      "コラボ/提携の打診",
    "general":     "(汎用)",
}

TONES = {
    "warm":    "親しみのこもった、関係維持を強調",
    "neutral": "業務的で簡潔",
    "firm":    "明確で、後の交渉余地を残さない",
}


PROMPT = """[PERSONA_MODE: master]

《詠唱》《第二人格》発動。お断り文下書きを生成致します。

{corpus_block}■ 依頼の種類: {kind_hint}
■ 依頼内容: {topic}
■ お断り理由: {reason}
■ 関係維持の意図 / 代替案 (任意): {bridge}
■ トーン: {tone_hint}
■ 言語: {lang}

■ 指示:
   1. マスター（向井地奏）の文体で 1 通完結。
   2. 構造:

      <挨拶 + 御礼 (相手の労を認める)>
      <断る旨を明確に、ただし簡潔に>
      <理由 — 一言、相手を否定しない>
      <関係維持 / 代替提案 (あれば)>
      <結びの挨拶>

   3. 言い訳がましくしない、長くしない、しかし冷たくしない。
   4. 嘘の理由は使わない (「予算がない」など事実でないなら避ける)。
   5. **絶対に送信しない**。下書き提示のみ。
"""


def parse_args() -> argparse.Namespace:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--kind", default="general", choices=list(KINDS))
    ap.add_argument("--topic", required=True)
    ap.add_argument("--reason", required=True)
    ap.add_argument("--bridge", default="")
    ap.add_argument("--tone", default="neutral", choices=list(TONES))
    ap.add_argument("--lang", default="ja", choices=["ja", "en", "mixed"])
    ap.add_argument("--ultimate", action="store_true")
    ap.add_argument("--fast", action="store_true")
    ap.add_argument("--corpus-n", type=int, default=5)
    return ap.parse_args()


def main() -> int:
    args = parse_args()
    prompt = PROMPT.format(
        corpus_block=corpus_block_for("email", args.corpus_n,
                                       tone="formal", incoming_text=args.topic),
        kind_hint=KINDS[args.kind],
        topic=args.topic,
        reason=args.reason,
        bridge=args.bridge or "(なし)",
        tone_hint=TONES[args.tone],
        lang=args.lang,
    )
    model = pick_model(args.fast, args.ultimate)
    agent = Agent(persona="raphael", model=model)
    sys.stderr.write(f"[decline] kind={args.kind} tone={args.tone}\n")
    sys.stderr.flush()
    agent.send(prompt, stream=True)
    print()
    print("─" * 60)
    print("※ 草案のみ。送信は手動で行ってください。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
