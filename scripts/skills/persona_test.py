#!/usr/bin/env python3
"""
《第二人格 — スモークテスト》— Exercise the persona skill prompt builders
without spending Claude tokens. Verifies the prompt strings render correctly
and the corpus is injectable.

Usage:
    python persona_test.py
    python persona_test.py --verbose
"""
from __future__ import annotations

import argparse
import importlib.util
import sys
from pathlib import Path

SKILLS_DIR = Path(__file__).resolve().parent
ROOT = SKILLS_DIR.parent.parent


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot spec {path}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def run(verbose: bool) -> int:
    failures: list[str] = []
    discord = _load("discord_persona_mod", SKILLS_DIR / "discord_persona.py")
    xmod = _load("x_persona_mod", SKILLS_DIR / "x_persona.py")
    corpus = _load("persona_corpus_mod", SKILLS_DIR / "persona_corpus.py")
    base = _load("_persona_base_mod", SKILLS_DIR / "_persona_base.py")
    channel = _load("channel_persona_mod", SKILLS_DIR / "channel_persona.py")
    seed = _load("persona_seed_mod", SKILLS_DIR / "persona_seed.py")
    status = _load("persona_status_mod", SKILLS_DIR / "persona_status.py")

    # 1. discord_persona master-voice prompt should contain corpus block
    p = discord.build_prompt(
        discord.VOICE_MASTER,
        sender="Alice", channel="#general", context="bestie",
        text="今度ご飯どう？", tone="casual",
        corpus_n=3,
    )
    if "[PERSONA_MODE: master]" not in p:
        failures.append("discord master prompt missing PERSONA_MODE tag")
    if "今度ご飯どう？" not in p:
        failures.append("discord master prompt missing user text")
    if "絶対に送信しない" not in p:
        failures.append("discord master prompt missing send-block clause")

    # 2. raphael voice should NOT have PERSONA_MODE
    pr = discord.build_prompt(
        discord.VOICE_RAPHAEL,
        sender="Bob", channel="DM", context="",
        text="進捗どう？", tone="auto",
        corpus_n=0,
    )
    if "[PERSONA_MODE: master]" in pr:
        failures.append("raphael prompt should not leak PERSONA_MODE")
    if "智慧之王" not in pr:
        failures.append("raphael prompt missing identity anchor")

    # 3. jarvis voice
    pj = discord.build_prompt(
        discord.VOICE_JARVIS,
        sender="Carol", channel="#general", context="coworker",
        text="status?", tone="auto",
        corpus_n=0,
    )
    if "JARVIS" not in pj:
        failures.append("jarvis prompt missing identity anchor")

    # 4. x_persona reply prompt
    xr_corpus = xmod._render_corpus_block(xmod._load_corpus_samples(3))
    px = xmod.PROMPT_REPLY.format(text="GPT-5.5 Proすごい", context="知人",
                                  tone="casual", corpus_block=xr_corpus)
    if "X 返信下書き" not in px:
        failures.append("x reply prompt missing title")
    if "140 文字以内" not in px:
        failures.append("x reply prompt missing char limit")

    # 5. x_persona post prompt
    xp = xmod.PROMPT_POST.format(topic="JARVIS進捗", tone="auto",
                                 corpus_block=xr_corpus)
    if "280 文字以内" not in xp:
        failures.append("x post prompt missing char limit")

    # 6. fxtwitter URL parser (no network)
    bad = xmod.fetch_via_fxtwitter("not-a-url")
    if not bad.startswith("[x_persona]"):
        failures.append("x_persona should warn on bad URL")

    # 7. corpus iter doesn't crash on empty/missing
    samples = corpus._iter_entries()
    list(samples)  # consume

    # 8. base.pick_model returns expected tiers
    if base.pick_model(False, False) != "claude-sonnet-4-6":
        failures.append("pick_model default should be sonnet-4-6")
    if base.pick_model(True, False) != "claude-haiku-4-5-20251001":
        failures.append("pick_model --fast should be haiku-4-5")
    if base.pick_model(False, True) != "claude-opus-4-7":
        failures.append("pick_model --ultimate should be opus-4-7")
    if base.pick_model(True, True) != "claude-opus-4-7":
        failures.append("pick_model --ultimate should win over --fast")

    # 9. channel_persona template renders for every registered channel
    for ch_name, ch_tmpl in base.CHANNEL_PROMPTS.items():
        rendered = channel.PROMPT_TEMPLATE.format(
            corpus_block="",
            label=ch_tmpl["label"],
            char_limit=ch_tmpl["char_limit"],
            tone_hint=ch_tmpl["tone_hint"],
            sender="X",
            context="Y",
            text="hello",
            tone="auto",
        )
        if "[PERSONA_MODE: master]" not in rendered:
            failures.append(f"channel {ch_name} prompt missing PERSONA_MODE")
        if "絶対に送信しない" not in rendered:
            failures.append(f"channel {ch_name} prompt missing send-block clause")
        if ch_tmpl["label"] not in rendered:
            failures.append(f"channel {ch_name} prompt missing label")

    # 10. seed filters out skip-pattern lines and short lines
    skip_cases = [
        ("```python", True),     # code fence
        ("# Heading", True),      # markdown heading
        ("https://example.com", True),  # url-only
        ("---", True),            # rule
        ("ok", True),             # too short
        ("これは日本語のサンプル文章です。", False),
    ]
    for text, should_skip in skip_cases:
        skips = [p for p in seed.SKIP_PATTERNS if p.match(text)]
        too_short = len(text) < 8
        skipped = bool(skips) or too_short or not seed._looks_like_master_voice(text)
        if should_skip != skipped:
            failures.append(f"seed filter mismatch: {text!r} expected skip={should_skip}, got {skipped}")

    # 11. status.collect returns expected top-level keys
    info = status.collect()
    for k in ("corpus", "pending", "training", "watch_loop", "personas"):
        if k not in info:
            failures.append(f"status.collect missing key '{k}'")

    # 12. corpus_score scoring is monotonic on length within sane range
    cs = _load("corpus_score_mod", SKILLS_DIR / "persona_corpus_score.py")
    entries = [
        {"text": "短い", "source": "x", "tone": "casual", "_line": 1},
        {"text": "中くらいの文章サンプル、複数の語句を含む。" * 1, "source": "x", "tone": "casual", "_line": 2},
        {"text": "やや長めの文章サンプルで、多様な漢字とひらがなを含む。" * 2, "source": "x", "tone": "casual", "_line": 3},
    ]
    scored = cs.score(entries)
    if not (scored[0]["len_score"] <= scored[1]["len_score"]):
        failures.append("corpus_score: longer should score >= shorter (within range)")

    # 13. timeline parser extracts version + date
    tl = _load("timeline_mod", SKILLS_DIR / "persona_timeline.py")
    items = tl.parse()
    if items:
        if "version" not in items[0] or "date" not in items[0]:
            failures.append("timeline.parse() entries missing version/date")

    # 14. metrics.collect returns expected keys at minimum
    mm = _load("metrics_mod", SKILLS_DIR / "persona_metrics.py")
    m_pairs = mm.collect()
    names = {n for n, _, _ in m_pairs}
    for required in ("jarvis_corpus_entries", "jarvis_version"):
        if required not in names:
            failures.append(f"metrics.collect missing {required}")

    # 15. dedupe finds zero pairs on a tiny diverse corpus
    dd = _load("dedupe_mod", SKILLS_DIR / "persona_corpus_dedupe.py")
    pairs = dd.find_pairs([
        {"text": "おはよう"},
        {"text": "こんにちは"},
        {"text": "ありがとう"},
    ], threshold=0.6)
    if pairs:
        failures.append(f"dedupe found unexpected pairs on diverse corpus: {len(pairs)}")

    if verbose:
        print("--- discord master prompt head ---")
        print(p[:400])
        print("--- raphael prompt head ---")
        print(pr[:400])
        print("--- x reply prompt head ---")
        print(px[:400])

    if failures:
        print(f"FAIL: {len(failures)} assertion(s)")
        for f in failures:
            print(f"  - {f}")
        return 1
    print(f"OK: persona test pass (7 prompt builders + 4 model tiers + "
          f"{len(base.CHANNEL_PROMPTS)} channels + {len(skip_cases)} seed filters + "
          f"status + score + timeline + metrics + dedupe)")
    return 0


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--verbose", "-v", action="store_true")
    args = p.parse_args()
    return run(args.verbose)


if __name__ == "__main__":
    sys.exit(main())
