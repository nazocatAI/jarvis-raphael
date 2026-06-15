"""Shared helpers for persona skills.

Use this for corpus loading + master-voice prompt construction so each
channel-specific skill stays thin.
"""
from __future__ import annotations

import json
import random
from pathlib import Path
from typing import Optional

CORPUS_PATH = Path(__file__).resolve().parent.parent.parent / ".jarvis" / "persona_corpus.jsonl"


def load_corpus_samples(n: int, source: Optional[str] = None) -> list[dict]:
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


def render_corpus_block(samples: list[dict]) -> str:
    if not samples:
        return ""
    lines = ["■ マスター文体サンプル (persona_corpus より):"]
    for i, e in enumerate(samples, 1):
        text = (e.get("text") or "").strip()
        if len(text) > 240:
            text = text[:237] + "…"
        lines.append(f"   [{i}/{e.get('source','?')}/{e.get('tone','?')}] {text}")
    lines.append("")
    return "\n".join(lines)


def corpus_block_for(source_pref: str, n: int = 5,
                     tone: Optional[str] = None,
                     incoming_text: Optional[str] = None) -> str:
    """Smart sampler.

    Priority:
      1. Same source AND same tone → strongest signal
      2. Same source, any tone
      3. Any source, same tone
      4. Random fallback

    If incoming_text is provided, prefer corpus entries that share a kanji or
    katakana token with the incoming message (cheap topical match).
    """
    if n <= 0:
        return ""

    def _by_overlap(pool: list[dict], query: str, k: int) -> list[dict]:
        """Re-rank a pool by character-overlap with a query, then take k."""
        if not query:
            return pool[:k]
        # Take 2-char windows of kanji/katakana (skip ascii)
        q_grams = set()
        for i in range(len(query) - 1):
            ch = query[i]
            if ('一' <= ch <= '鿿') or ('゠' <= ch <= 'ヿ'):
                q_grams.add(query[i:i+2])
        if not q_grams:
            return pool[:k]
        scored = []
        for e in pool:
            text = e.get("text", "")
            score = sum(1 for g in q_grams if g in text)
            scored.append((score, e))
        scored.sort(key=lambda r: -r[0])
        # Keep some randomness — if top-scored is tied at 0, just shuffle
        if scored[0][0] == 0:
            return pool[:k]
        return [e for _, e in scored[:k]]

    # Round 1: same source + same tone
    if tone and tone != "auto":
        same = [e for e in load_corpus_samples(100, source=source_pref)
                if e.get("tone") == tone]
        if same:
            picked = _by_overlap(same, incoming_text or "", n)
            if len(picked) >= n:
                return render_corpus_block(picked)

    # Round 2: same source any tone
    same_src = load_corpus_samples(100, source=source_pref)
    if same_src:
        picked = _by_overlap(same_src, incoming_text or "", n)
        if len(picked) >= n:
            return render_corpus_block(picked)

    # Round 3: any source same tone
    if tone and tone != "auto":
        all_samples = load_corpus_samples(200)
        same_tone = [e for e in all_samples if e.get("tone") == tone]
        if same_tone:
            picked = _by_overlap(same_tone, incoming_text or "", n)
            if len(picked) >= n:
                return render_corpus_block(picked)

    # Fallback: random
    samples = load_corpus_samples(n)
    return render_corpus_block(samples)


def pick_model(fast: bool, ultimate: bool) -> str:
    if ultimate:
        return "claude-opus-4-7"
    if fast:
        return "claude-haiku-4-5-20251001"
    return "claude-sonnet-4-6"


CHANNEL_PROMPTS = {
    "line": {
        "label": "LINE",
        "char_limit": 1000,
        "tone_hint": "親しい間柄ベース。スタンプ感覚の短文。改行多め。",
    },
    "slack": {
        "label": "Slack",
        "char_limit": 800,
        "tone_hint": "業務寄り敬語。要点→詳細の順。スレッド前提。",
    },
    "imessage": {
        "label": "iMessage / SMS",
        "char_limit": 400,
        "tone_hint": "極短。1〜2文。絵文字は元メッセージに合わせる。",
    },
    "instagram_dm": {
        "label": "Instagram DM",
        "char_limit": 500,
        "tone_hint": "くだけ・若年層向け。1〜2文。",
    },
    "facebook_dm": {
        "label": "Facebook Messenger",
        "char_limit": 600,
        "tone_hint": "敬語ベース。改行少なめ。",
    },
}


def channel_template(channel: str) -> dict:
    return CHANNEL_PROMPTS.get(channel, CHANNEL_PROMPTS["line"])
