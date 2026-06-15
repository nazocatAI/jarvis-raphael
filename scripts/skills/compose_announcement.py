#!/usr/bin/env python3
"""
《第二人格 — リリースアナウンス》— Generate release announcement copy from CHANGELOG.

Reads the most recent CHANGELOG entry (or a specific version), feeds it to
Raphael, and asks for master-voice copy in the requested form.

Useful for:
  - X release tweet
  - Discord channel post
  - Blog announcement
  - Email to subscribers

Usage:
    persona compose announcement                    # latest version
    persona compose announcement --version 2.0.0    # specific
    persona compose announcement --form tweet       # short
    persona compose announcement --form blog        # paragraph
    persona compose announcement --form bullets     # list
    persona compose announcement --lang en
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from agent import Agent  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parent))
from _persona_base import corpus_block_for, pick_model  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent.parent
CHANGELOG = ROOT / "CHANGELOG.md"


def latest_version(target: str | None = None) -> tuple[str, str, str]:
    """Returns (version, date, body) of the requested (or latest) section."""
    if not CHANGELOG.exists():
        return ("?", "?", "")
    lines = CHANGELOG.read_text(encoding="utf-8").splitlines()
    version_re = re.compile(r"^## \[(\d+\.\d+\.\d+)\] — (\d{4}-\d{2}-\d{2})")

    sections: list[tuple[str, str, list[str]]] = []
    cur: tuple[str, str, list[str]] | None = None
    for line in lines:
        m = version_re.match(line)
        if m:
            if cur:
                sections.append(cur)
            cur = (m.group(1), m.group(2), [])
            continue
        if cur is not None:
            cur[2].append(line)
    if cur:
        sections.append(cur)

    if not sections:
        return ("?", "?", "")
    if target:
        for v, d, body in sections:
            if v == target:
                return (v, d, "\n".join(body).strip())
        return (target, "?", "(version not found)")
    v, d, body = sections[0]
    return (v, d, "\n".join(body).strip())


FORM_HINTS = {
    "tweet":   "≤ 140 chars (ja) / 280 (mixed). 1 hook + 1 link/handle.",
    "blog":    "200-400 char paragraph. Suitable as a blog post intro.",
    "bullets": "3-6 short bullets. Highlight what's new vs why it matters.",
    "discord": "1-2 short paragraphs casual; optionally pin to channel.",
    "email":   "Subject line + 3 paragraphs (what / why / how to update).",
}

PROMPT = """[PERSONA_MODE: master]

《詠唱》《第二人格》発動。リリースアナウンス下書きを生成致します。

{corpus_block}■ バージョン: v{version} ({date})
■ 形式: {form} — {form_hint}
■ 言語: {lang}

■ CHANGELOG 抜粋（事実として使う）:
---
{body}
---

■ 指示:
   1. マスター（向井地奏）の文体。AI 感のある抽象コピー (「次世代」等) は禁則。
   2. 具体的な変更点と、それがマスターにとってなぜ意味があるかを明示。
   3. 数字（バージョン番号、件数等）を恥ずかしがらない。
   4. 出力本文のみ。前置きや解説は不要。
   5. 自動投稿しない（下書きのみ）。
"""


def parse_args() -> argparse.Namespace:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--version", default="", help="Target a specific version (default: latest)")
    ap.add_argument("--form", default="blog", choices=list(FORM_HINTS))
    ap.add_argument("--lang", default="ja", choices=["ja", "en", "mixed"])
    ap.add_argument("--ultimate", action="store_true")
    ap.add_argument("--fast", action="store_true")
    ap.add_argument("--corpus-n", type=int, default=5)
    return ap.parse_args()


def main() -> int:
    args = parse_args()
    version, date, body = latest_version(args.version or None)
    if not body:
        print(f"[announcement] no body for v{version}", file=sys.stderr)
        return 2

    prompt = PROMPT.format(
        corpus_block=corpus_block_for("x", args.corpus_n,
                                       tone="casual",
                                       incoming_text=f"v{version} release"),
        version=version,
        date=date,
        form=args.form,
        form_hint=FORM_HINTS[args.form],
        lang=args.lang,
        body=body,
    )
    model = pick_model(args.fast, args.ultimate)
    agent = Agent(persona="raphael", model=model)
    sys.stderr.write(f"[announcement] v{version} · form={args.form} · "
                     f"model={model.split('-')[1]}\n")
    sys.stderr.flush()
    agent.send(prompt, stream=True)
    print()
    print("─" * 60)
    print("※ 草案のみ。配信は手動で行ってください。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
