#!/usr/bin/env python3
"""
《第二人格 — シェル》— Python REPL with persona modules pre-imported.

For interactive exploration: hit `persona shell`, get a `>>>` prompt
where `Agent`, `corpus`, `voice_io`, `base`, channel templates, and the
persona dirs are already loaded.

Usage:
    persona shell
    persona shell --no-color
    persona shell -c "code; print(stats())"   # one-shot

Pre-loaded:
    ROOT          — JARVIS_WORKSPACE Path
    JARVIS_DIR    — .jarvis Path
    CORPUS_PATH   — persona_corpus.jsonl
    Agent         — agent.Agent class
    voice_io      — full module
    base          — _persona_base module
    samples(n=5)  — pull n random corpus samples
    stats()       — corpus + pending + training counts
"""
from __future__ import annotations

import argparse
import code
import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
SKILLS = ROOT / "scripts" / "skills"
JARVIS_DIR = ROOT / ".jarvis"
CORPUS_PATH = JARVIS_DIR / "persona_corpus.jsonl"


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        return None
    m = importlib.util.module_from_spec(spec)
    sys.modules[name] = m
    spec.loader.exec_module(m)
    return m


def _build_namespace() -> dict:
    sys.path.insert(0, str(ROOT / "scripts"))

    ns = {
        "__name__": "__persona_shell__",
        "ROOT": ROOT,
        "JARVIS_DIR": JARVIS_DIR,
        "CORPUS_PATH": CORPUS_PATH,
        "Path": Path,
        "json": json,
    }

    try:
        agent_mod = _load("agent", ROOT / "scripts" / "agent.py")
        ns["Agent"] = agent_mod.Agent  # type: ignore[union-attr]
        ns["agent"] = agent_mod
    except Exception as e:
        print(f"[shell] could not load Agent: {e}", file=sys.stderr)

    try:
        import voice_io  # type: ignore
        ns["voice_io"] = voice_io
    except Exception:
        pass

    try:
        base = _load("_persona_base", SKILLS / "_persona_base.py")
        if base:
            ns["base"] = base
    except Exception:
        pass

    # Convenience helpers
    def samples(n: int = 5):
        if not CORPUS_PATH.exists():
            return []
        import random as _r
        pool = []
        for line in CORPUS_PATH.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                pool.append(json.loads(line))
            except Exception:
                pass
        return _r.sample(pool, min(n, len(pool)))

    def stats() -> dict:
        n_corpus = sum(1 for line in CORPUS_PATH.read_text(encoding="utf-8").splitlines()
                       if line.strip()) if CORPUS_PATH.exists() else 0
        n_pending = len(list((JARVIS_DIR / "pending").glob("*.draft"))) \
            if (JARVIS_DIR / "pending").exists() else 0
        cand = JARVIS_DIR / "training_candidates.jsonl"
        n_cand = sum(1 for line in cand.read_text(encoding="utf-8").splitlines()
                     if line.strip()) if cand.exists() else 0
        return {"corpus": n_corpus, "pending": n_pending, "candidates": n_cand}

    ns["samples"] = samples
    ns["stats"] = stats

    return ns


def banner(no_color: bool) -> str:
    py = f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
    if no_color:
        return (f"persona shell · Python {py}\n"
                f"  ROOT={ROOT}\n"
                f"  pre-loaded: Agent, voice_io, base, samples(), stats()\n"
                f"  exit with Ctrl-D or quit()")
    return (f"\033[33mpersona shell\033[0m · Python {py}\n"
            f"  ROOT={ROOT}\n"
            f"  pre-loaded: \033[36mAgent\033[0m, \033[36mvoice_io\033[0m, "
            f"\033[36mbase\033[0m, \033[36msamples()\033[0m, \033[36mstats()\033[0m\n"
            f"  exit with Ctrl-D or quit()")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("-c", default="", metavar="CODE",
                    help="Execute CODE non-interactively and exit")
    ap.add_argument("--no-color", action="store_true")
    args = ap.parse_args()

    ns = _build_namespace()

    if args.c:
        try:
            exec(args.c, ns)
        except SystemExit:
            raise
        except Exception:
            import traceback
            traceback.print_exc()
            return 1
        return 0

    print(banner(args.no_color))
    code.interact(local=ns, banner="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
