#!/usr/bin/env python3
"""
《第二人格 — 自己紹介》— Generate a 1-paragraph pitch of the system itself.

Reads the live status (version, skill count, backup count, current metrics),
feeds it to Raphael, and produces a master-voice paragraph suitable for:
  - X thread opener
  - Discord channel post
  - Blog announcement
  - Email signature line

Usage:
    persona pitch                          # 1 paragraph, master voice, JP
    persona pitch --lang en                # English variant
    persona pitch --form tweet             # ≤ 140 char hook
    persona pitch --form bullets           # bulleted feature list
    persona pitch --form blurb             # 50-word elevator
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
SKILLS = ROOT / "scripts" / "skills"
VERSION_FILE = ROOT / "VERSION"

sys.path.insert(0, str(ROOT / "scripts"))
from agent import Agent  # noqa: E402
sys.path.insert(0, str(SKILLS))
from _persona_base import corpus_block_for, pick_model  # noqa: E402


def _load_metrics():
    spec = importlib.util.spec_from_file_location(
        "persona_metrics", SKILLS / "persona_metrics.py"
    )
    m = importlib.util.module_from_spec(spec)
    sys.modules["persona_metrics"] = m
    spec.loader.exec_module(m)
    return m.collect()


def _stats_snapshot() -> dict:
    out: dict = {
        "version": VERSION_FILE.read_text(encoding="utf-8").strip() if VERSION_FILE.exists() else "?",
        "skill_files": len(list(SKILLS.glob("*.py"))),
    }
    for name, value, labels in _load_metrics():
        key = name + ("[" + json.dumps(labels, ensure_ascii=False) + "]" if labels else "")
        out[key] = value
    return out


FORMS = {
    "paragraph": "1 paragraph, around 200 characters",
    "tweet":     "≤ 140 characters Japanese / ≤ 280 mixed, hook-style",
    "bullets":   "4-6 bulleted features, no preamble",
    "blurb":     "50-word elevator paragraph",
}


PROMPT = """[PERSONA_MODE: master]

《詠唱》《第二人格》発動。JARVIS Second-Self プロジェクトの自己紹介を、マスター（向井地奏）の文体で生成致します。

{corpus_block}■ 形式: {form_label} ({form_hint})
■ 言語: {lang}
■ 用途: {purpose}

■ システムの実数値（このまま事実として使う）:
{stats_block}

■ システムの要点:
   - マスター専属の代筆 AI。Discord / X / Gmail / LINE / Slack / iMessage / Instagram DM / Facebook Messenger / 整形メール / ブログ / 手紙 / プレゼン下書きを生成。
   - 智慧之王《ラファエル》と JARVIS の 2 人格。Claude Code Max 枠で動作、月 $0。
   - 絶対制約: 自動送信なし。Privacy filter で秘密検出。kill switch (.jarvis/STOP)。
   - Prometheus メトリクス、端末ダッシュボード、launchd 常駐、.tar.gz 移植、SHA-256 manifest。
   - すべて手元の MacBook で完結。AivisSpeech / VOICEVOX / Whisper / FlashMoE はローカル。

■ 指示:
   1. AI 感のある抽象コピー (「次世代」「シームレス」等) は禁則。具体・数値で勝負。
   2. マスターの文体に忠実 (corpus サンプル参照)。
   3. 数字を恥ずかしがらない、ただし誇張しない。
   4. 出力本文のみ。前置きや解説は不要。
"""


def parse_args() -> argparse.Namespace:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--lang", default="ja", choices=["ja", "en", "mixed"])
    ap.add_argument("--form", default="paragraph", choices=list(FORMS))
    ap.add_argument("--purpose", default="チャンネル投稿の自己紹介")
    ap.add_argument("--ultimate", action="store_true")
    ap.add_argument("--fast", action="store_true")
    ap.add_argument("--corpus-n", type=int, default=5)
    return ap.parse_args()


def main() -> int:
    args = parse_args()

    stats = _stats_snapshot()
    stats_block = "\n".join(f"   - {k}: {v}" for k, v in stats.items())

    prompt = PROMPT.format(
        corpus_block=corpus_block_for("x", args.corpus_n,
                                       tone="casual", incoming_text="JARVIS"),
        form_label=args.form,
        form_hint=FORMS[args.form],
        lang=args.lang,
        purpose=args.purpose,
        stats_block=stats_block,
    )

    model = pick_model(args.fast, args.ultimate)
    agent = Agent(persona="raphael", model=model)
    sys.stderr.write(f"[pitch] form={args.form} lang={args.lang} "
                     f"model={model.split('-')[1]}\n")
    sys.stderr.flush()
    agent.send(prompt, stream=True)
    print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
