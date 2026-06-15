#!/usr/bin/env python3
"""
《第二人格 — 投資家アップデート》— Monthly investor update email composer.

Pulls live system metrics (corpus size, version, recent CHANGELOG, backups)
plus user-provided KPIs and writes a 3-paragraph investor update in master's
voice. Structure follows the "Highlights / Lowlights / Asks" convention.

Usage:
    persona compose investor-update --period "2026年6月"
    persona compose investor-update --period "..." --kpi "MAU 1200 (+18%)" --kpi "ARR ¥3.2M"
    persona compose investor-update --period "..." --asks "Series A の壁打ち相手"
    persona compose investor-update --lang en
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
VERSION_FILE = ROOT / "VERSION"
CHANGELOG = ROOT / "CHANGELOG.md"


def recent_versions(n: int = 5) -> list[tuple[str, str, str]]:
    if not CHANGELOG.exists():
        return []
    out: list[tuple[str, str, str]] = []
    version_re = re.compile(r"^## \[(\d+\.\d+\.\d+)\] — (\d{4}-\d{2}-\d{2})")
    section_re = re.compile(r"^### (.+)$")
    current_v: tuple[str, str] | None = None
    headline = ""
    for line in CHANGELOG.read_text(encoding="utf-8").splitlines():
        m = version_re.match(line)
        if m:
            if current_v:
                out.append((current_v[0], current_v[1], headline))
            current_v = (m.group(1), m.group(2))
            headline = ""
            if len(out) >= n:
                break
            continue
        if current_v and not headline:
            sm = section_re.match(line)
            if sm:
                headline = sm.group(1)
    if current_v and len(out) < n:
        out.append((current_v[0], current_v[1], headline))
    return out


PROMPT = """[PERSONA_MODE: master]

《詠唱》《第二人格》発動。投資家向けアップデートを生成致します。

{corpus_block}■ 期間: {period}
■ 言語: {lang}
■ 現バージョン: {version}
■ KPI (マスター入力):
{kpi_block}
■ Asks (依頼事項):
{asks_block}
■ 直近のプロダクト変更:
{changelog_block}

■ 指示:
   1. マスター（向井地奏）の文体で、以下の構造で 1 通のメール本文を生成:

      Subject: <投資家アップデート — {period}>

      <宛先呼びかけ>

      ── Highlights ──
      <定量+定性、3-4 文>

      ── Lowlights ──
      <正直に書く、2-3 文>

      ── Asks ──
      <短く明確に>

      <署名>

   2. 数値を恥ずかしがらない、ただし誇張なし。
   3. AI 感の抽象コピー禁則 (「シームレスに」「次世代」等)。
   4. 1 通として完結。Subject 含む。
   5. **絶対に送信しない**。下書き提示のみ。
"""


def parse_args() -> argparse.Namespace:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--period", required=True,
                    help='e.g. "2026年6月" or "Q2 2026"')
    ap.add_argument("--kpi", action="append", default=[],
                    help="Repeatable. e.g. --kpi 'MAU 1200 (+18%)'")
    ap.add_argument("--asks", action="append", default=[],
                    help="Repeatable")
    ap.add_argument("--lang", default="ja", choices=["ja", "en", "mixed"])
    ap.add_argument("--ultimate", action="store_true")
    ap.add_argument("--fast", action="store_true")
    ap.add_argument("--corpus-n", type=int, default=5)
    return ap.parse_args()


def main() -> int:
    args = parse_args()
    version = VERSION_FILE.read_text(encoding="utf-8").strip() if VERSION_FILE.exists() else "?"
    versions = recent_versions(5)
    changelog_block = "\n".join(f"   - v{v} ({d}) {h}" for v, d, h in versions) or "   - (CHANGELOG なし)"
    kpi_block = "\n".join(f"   - {k}" for k in args.kpi) or "   - (KPI 入力なし、マスターが追記)"
    asks_block = "\n".join(f"   - {a}" for a in args.asks) or "   - (Asks 入力なし、マスターが追記)"

    prompt = PROMPT.format(
        corpus_block=corpus_block_for("email", args.corpus_n,
                                       tone="business", incoming_text=args.period),
        period=args.period,
        lang=args.lang,
        version=version,
        kpi_block=kpi_block,
        asks_block=asks_block,
        changelog_block=changelog_block,
    )
    model = pick_model(args.fast, args.ultimate)
    agent = Agent(persona="raphael", model=model)
    sys.stderr.write(f"[investor-update] period={args.period} "
                     f"kpis={len(args.kpi)} asks={len(args.asks)}\n")
    sys.stderr.flush()
    agent.send(prompt, stream=True)
    print()
    print("─" * 60)
    print("※ 草案のみ。送信は手動で行ってください。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
