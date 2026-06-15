#!/usr/bin/env python3
"""
《第二人格 — X (Twitter)》— Draft X posts / replies in master's voice via Raphael.

Like discord_persona.py, this is **draft-only**: it never posts.

Modes:
  --reply TEXT       Draft a reply to the given tweet body (master voice).
  --post  TOPIC      Draft a fresh post about TOPIC (master voice).
  --read  URL        Fetch an X status via fxtwitter (no auth) and summarize.

Usage:
    python x_persona.py --reply "GPT-5.5 Proすごい" --context "AI界隈の知人"
    python x_persona.py --post  "JARVIS第二人格モードの進捗"
    python x_persona.py --read  https://x.com/YoneRai12/status/2065718726276866134
"""
from __future__ import annotations

import argparse
import json
import random
import sys
import urllib.parse
import urllib.request
import re
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from agent import Agent  # noqa: E402

CORPUS_PATH = Path(__file__).resolve().parent.parent.parent / ".jarvis" / "persona_corpus.jsonl"
CORPUS_INJECT_DEFAULT = 5


def _load_corpus_samples(n: int, source: str | None = None) -> list[dict]:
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


PROMPT_REPLY = """[PERSONA_MODE: master]

《詠唱》《第二人格》発動。X 返信下書きを生成致します。

{corpus_block}■ 元ツイート: 「{text}」
■ 関係性/文脈: {context}
■ トーン: {tone}

■ 指示:
   1. マスター（向井地奏）の文体で返信案を1〜2案、各 140 文字以内で。
      文体サンプル（上記）が空でなければ、そちらに忠実に。
   2. 文体推定の根拠と確度を明示。
   3. 炎上リスク・誤読リスクが見えれば《警告》併記。
   4. ハッシュタグ・絵文字は元ツイートの密度に合わせる。
   5. **絶対に送信しない**。下書き提示のみ。
"""

PROMPT_POST = """[PERSONA_MODE: master]

《詠唱》《第二人格》発動。X 投稿下書きを生成致します。

{corpus_block}■ 題材: {topic}
■ トーン: {tone}

■ 指示:
   1. マスター（向井地奏）の文体で投稿案を2〜3案、各 280 文字以内で。
      文体サンプル（上記）が空でなければ、そちらに忠実に。
   2. リプ起点になりそうな問いかけ・要素を含めるかは案ごとに変化を。
   3. 炎上リスク・誤読リスクが見えれば《警告》併記。
   4. **絶対に投稿しない**。下書き提示のみ。
"""

PROMPT_SUMMARIZE = """《詠唱》X 投稿要約致します。

■ 元ツイート本文:
---
{text}
---

■ 指示:
   1. 主張・数値・固有名詞を抽出、構造化要約。
   2. マスターの活動・興味と関連あれば《提案》で行動案。
   3. 引用リプを書くべきと判断したら《草案》で1案。
"""


def fetch_via_fxtwitter(url: str) -> str:
    """Fetch a tweet body via fxtwitter (no auth, returns oembed-friendly HTML).

    We use the OEmbed endpoint because it's the most stable text extraction
    surface fxtwitter offers without authentication.
    """
    m = re.search(r"(?:x|twitter|fxtwitter|vxtwitter)\.com/([^/]+)/status/(\d+)",
                  url)
    if not m:
        return f"[x_persona] could not parse status URL: {url}"
    user, status_id = m.group(1), m.group(2)
    oembed = (
        "https://api.fxtwitter.com/"
        f"{urllib.parse.quote(user)}/status/{status_id}"
    )
    req = urllib.request.Request(
        oembed,
        headers={"User-Agent": "Mozilla/5.0 (JARVIS x_persona)"},
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            import json as _json
            data = _json.loads(resp.read().decode("utf-8", errors="replace"))
    except Exception as e:
        return f"[x_persona] fetch failed: {e}"
    tweet = data.get("tweet", {}) if isinstance(data, dict) else {}
    text = tweet.get("text") or data.get("text") or ""
    author = (tweet.get("author", {}) or {}).get("name") or user
    return f"@{author}: {text}".strip()


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--reply", metavar="TEXT",
                   help="Draft a reply to the given tweet body")
    g.add_argument("--post", metavar="TOPIC",
                   help="Draft a fresh post about the topic")
    g.add_argument("--read", metavar="URL",
                   help="Fetch a tweet via fxtwitter and summarize")
    p.add_argument("--context", default="(不明)")
    p.add_argument("--tone", default="auto")
    p.add_argument("--ultimate", action="store_true")
    p.add_argument("--fast", action="store_true")
    p.add_argument("--corpus-n", type=int, default=CORPUS_INJECT_DEFAULT,
                   help="How many corpus samples to inject (0 = none)")
    p.add_argument("--speak", action="store_true",
                   help="Read the draft aloud through voice_io.py after rendering")
    return p.parse_args()


def main() -> int:
    args = parse_args()

    if args.ultimate:
        model = "claude-opus-4-7"
    elif args.fast:
        model = "claude-haiku-4-5-20251001"
    else:
        model = "claude-sonnet-4-6"

    corpus_block = ""
    if args.corpus_n > 0 and (args.reply or args.post):
        corpus_block = _render_corpus_block(
            _load_corpus_samples(args.corpus_n, source="x")
            or _load_corpus_samples(args.corpus_n)
        )

    if args.reply:
        prompt = PROMPT_REPLY.format(text=args.reply, context=args.context,
                                     tone=args.tone, corpus_block=corpus_block)
    elif args.post:
        prompt = PROMPT_POST.format(topic=args.post, tone=args.tone,
                                    corpus_block=corpus_block)
    else:  # --read
        fetched = fetch_via_fxtwitter(args.read)
        sys.stderr.write(f"[x_persona] fetched: {fetched[:120]}\n")
        prompt = PROMPT_SUMMARIZE.format(text=fetched)

    agent = Agent(persona="raphael", model=model)
    draft = agent.send(prompt, stream=True)
    print()
    print("─" * 60)
    print("※ 草案のみ。投稿は手動で行ってください。")
    if args.speak:
        try:
            sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
            import voice_io  # type: ignore
            voice_io.speak(draft, persona="raphael")
        except Exception as e:
            sys.stderr.write(f"[x_persona] speak failed: {e}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
