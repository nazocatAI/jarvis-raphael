#!/usr/bin/env python3
"""
《第二人格 — Gmail》— Summarize unread mail and draft replies in master voice.

**Draft-only**. Never sends. The skill spawns Raphael with the gmail MCP
tools enabled (inherited from global Claude config) and asks it to:
  1. Fetch the latest N unread (via mcp__gmail__gmail_list_unread).
  2. For each, pull the thread (mcp__gmail__gmail_get_thread) if context needed.
  3. Summarize each in 1-2 lines.
  4. Draft master-voice replies for those that need one.
  5. Surface low-priority ones as "skip" suggestions.

Usage:
    python gmail_persona.py                  # default: 5 unread, summary + drafts
    python gmail_persona.py --n 10           # 10 unread
    python gmail_persona.py --search "from:noreply"  # specific search instead of unread
    python gmail_persona.py --no-drafts       # summarize only, no drafts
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


def _load_corpus_samples(n: int) -> list[dict]:
    if not CORPUS_PATH.exists():
        return []
    pool: list[dict] = []
    with CORPUS_PATH.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                pool.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    if not pool:
        return []
    return random.sample(pool, min(n, len(pool)))


def _corpus_block() -> str:
    samples = _load_corpus_samples(5)
    if not samples:
        return ""
    lines = ["■ マスター文体サンプル (persona_corpus より):"]
    for i, e in enumerate(samples, 1):
        text = (e.get("text") or "").strip()
        if len(text) > 240:
            text = text[:237] + "…"
        lines.append(f"   [{i}/{e.get('source','?')}] {text}")
    lines.append("")
    return "\n".join(lines)


PROMPT_TEMPLATE = """[PERSONA_MODE: master]

《詠唱》《第二人格》発動。Gmail 受信箱を捌きます。

{corpus_block}■ 指示:
   1. 利用可能な mcp__gmail__* ツールを使って、以下の条件で最新メールを取得:
      - 検索クエリ: {query}
      - 件数: {n}
   2. 各メールに対して:
      a. 1〜2行の要点要約
      b. 重要度の判定 (high / medium / low / skip)
      c. high/medium の場合のみ、マスターの文体で返信下書きを作成
      d. skip 判定したメールは「処理不要」と短く理由を付ける
   3. 出力形式:

      ─ メール #1 ─────────────
      from: <sender>
      subject: <subject>
      summary: <1-2行要約>
      priority: high / medium / low / skip
      [priority=high|medium のみ]
      ■ 下書き返信:
      <マスター文体の返信>
      [/priority]
      ─────────────────────

   4. **絶対に送信しない**。下書き提示のみ。
   5. mcp__gmail__* ツールが利用できなければ《警告》で報告。
   6. 不明な事実（日程・要件等）はマスターに確認するため空欄。

トーン: {tone}
"""


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--n", type=int, default=5)
    p.add_argument("--search", default="",
                   help="Gmail search query (default: is:unread)")
    p.add_argument("--no-drafts", action="store_true",
                   help="Summary only, no reply drafts")
    p.add_argument("--tone", default="auto")
    p.add_argument("--ultimate", action="store_true")
    p.add_argument("--fast", action="store_true")
    return p.parse_args()


def main() -> int:
    args = parse_args()
    query = args.search.strip() or "is:unread"

    prompt = PROMPT_TEMPLATE.format(
        query=query,
        n=args.n,
        tone=args.tone,
        corpus_block=_corpus_block(),
    )
    if args.no_drafts:
        prompt += "\n■ 追加指示: 下書き返信は省略し、要約と優先度のみ。"

    if args.ultimate:
        model = "claude-opus-4-7"
    elif args.fast:
        model = "claude-haiku-4-5-20251001"
    else:
        model = "claude-sonnet-4-6"

    agent = Agent(persona="raphael", model=model)
    sys.stderr.write(f"[gmail_persona] model={model.split('-')[1]} query={query!r} n={args.n}\n")
    sys.stderr.flush()
    agent.send(prompt, stream=True)
    print()
    print("─" * 60)
    print("※ 草案のみ。送信は手動で行ってください。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
