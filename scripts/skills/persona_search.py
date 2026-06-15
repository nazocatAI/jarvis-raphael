#!/usr/bin/env python3
"""
《第二人格 — 全文検索》— Cross-source search over corpus + history.

Searches across:
  - persona_corpus.jsonl (style samples)
  - training_candidates.jsonl (captured turns awaiting review)
  - flashmoe/finetune/dataset.jsonl (approved training set)
  - .jarvis/pending_archive/*.draft (decided drafts, approved + rejected)
  - .jarvis/watch_processed/*.in (raw incoming messages)

Scoring is a stdlib BM25 approximation: tf-idf with length normalization.
Tokenization is character-bigram for Japanese / word-split for ascii.

Usage:
    persona search "ご飯"
    persona search "FlashMoE" --limit 20
    persona search "投資家" --sources corpus,pending_archive
    persona search "..." --json
"""
from __future__ import annotations

import argparse
import json
import math
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
CORPUS = ROOT / ".jarvis" / "persona_corpus.jsonl"
CANDIDATES = ROOT / ".jarvis" / "training_candidates.jsonl"
DATASET = Path("/Users/sou/flashmoe/finetune/dataset.jsonl")
PENDING_ARCHIVE = ROOT / ".jarvis" / "pending_archive"
WATCH_PROCESSED = ROOT / ".jarvis" / "watch_processed"

ALL_SOURCES = ("corpus", "candidates", "dataset", "pending_archive", "watch_processed")


def _is_japanese(c: str) -> bool:
    return ("一" <= c <= "鿿") or ("ぁ" <= c <= "ゟ") or ("゠" <= c <= "ヿ")


def tokenize(text: str) -> list[str]:
    """Mixed-language tokenizer: char-bigrams for Japanese, word-split for ascii."""
    tokens: list[str] = []
    s = text
    i = 0
    while i < len(s):
        c = s[i]
        if _is_japanese(c):
            if i + 1 < len(s):
                tokens.append(s[i:i+2])
            i += 1
        elif c.isalnum():
            j = i
            while j < len(s) and s[j].isalnum():
                j += 1
            tokens.append(s[i:j].lower())
            i = j
        else:
            i += 1
    return tokens


def _load_corpus() -> list[dict]:
    docs: list[dict] = []
    if CORPUS.exists():
        for i, line in enumerate(CORPUS.read_text(encoding="utf-8").splitlines()):
            line = line.strip()
            if not line:
                continue
            try:
                e = json.loads(line)
            except json.JSONDecodeError:
                continue
            t = e.get("text", "")
            if t:
                docs.append({"source": "corpus", "id": f"c#{i}", "text": t})
    return docs


def _load_jsonl_messages(path: Path, label: str) -> list[dict]:
    docs: list[dict] = []
    if not path.exists():
        return docs
    for i, line in enumerate(path.read_text(encoding="utf-8").splitlines()):
        line = line.strip()
        if not line:
            continue
        try:
            e = json.loads(line)
        except json.JSONDecodeError:
            continue
        for j, m in enumerate(e.get("messages", []) or []):
            if isinstance(m, dict) and m.get("content"):
                docs.append({
                    "source": label,
                    "id": f"{label[:3]}#{i}.{j}",
                    "text": str(m["content"]),
                    "role": m.get("role"),
                })
    return docs


def _load_drafts(dir_path: Path, label: str, glob: str) -> list[dict]:
    docs: list[dict] = []
    if not dir_path.exists():
        return docs
    for p in sorted(dir_path.glob(glob)):
        try:
            t = p.read_text(encoding="utf-8")
        except Exception:
            continue
        docs.append({
            "source": label,
            "id": p.name,
            "text": t,
        })
    return docs


def load(sources: list[str]) -> list[dict]:
    out: list[dict] = []
    if "corpus" in sources:
        out.extend(_load_corpus())
    if "candidates" in sources:
        out.extend(_load_jsonl_messages(CANDIDATES, "candidates"))
    if "dataset" in sources:
        out.extend(_load_jsonl_messages(DATASET, "dataset"))
    if "pending_archive" in sources:
        out.extend(_load_drafts(PENDING_ARCHIVE, "pending_archive", "*.draft"))
    if "watch_processed" in sources:
        out.extend(_load_drafts(WATCH_PROCESSED, "watch_processed", "*.in"))
    return out


def bm25_score(query: list[str], docs: list[dict],
               k1: float = 1.5, b: float = 0.75) -> list[tuple[float, dict]]:
    if not docs:
        return []
    tokenized = [tokenize(d["text"]) for d in docs]
    doc_lens = [len(t) for t in tokenized]
    avgdl = sum(doc_lens) / max(1, len(doc_lens))
    # Document frequency
    df: Counter[str] = Counter()
    for toks in tokenized:
        for t in set(toks):
            df[t] += 1
    N = len(docs)

    scored: list[tuple[float, dict]] = []
    for d, toks, dl in zip(docs, tokenized, doc_lens):
        if not toks:
            continue
        tf = Counter(toks)
        score = 0.0
        for q in query:
            f = tf.get(q, 0)
            if f == 0:
                continue
            n_q = df[q]
            idf = math.log(1 + (N - n_q + 0.5) / (n_q + 0.5))
            denom = f + k1 * (1 - b + b * dl / max(1, avgdl))
            score += idf * (f * (k1 + 1)) / denom
        if score > 0:
            scored.append((score, d))
    scored.sort(key=lambda r: -r[0])
    return scored


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("query")
    ap.add_argument("--sources", default=",".join(ALL_SOURCES),
                    help=f"Comma-separated subset of: {', '.join(ALL_SOURCES)}")
    ap.add_argument("--limit", type=int, default=10)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    sources = [s.strip() for s in args.sources.split(",") if s.strip()]
    bad = [s for s in sources if s not in ALL_SOURCES]
    if bad:
        print(f"[persona_search] unknown sources: {bad}", file=sys.stderr)
        return 2

    docs = load(sources)
    if not docs:
        print(f"[persona_search] no documents in sources={sources}")
        return 0

    q_tokens = tokenize(args.query)
    if not q_tokens:
        print(f"[persona_search] empty query after tokenization")
        return 0

    scored = bm25_score(q_tokens, docs)
    top = scored[:args.limit]

    if args.json:
        print(json.dumps([{
            "score": round(s, 3),
            "source": d["source"],
            "id": d["id"],
            "text": d["text"][:240],
        } for s, d in top], ensure_ascii=False, indent=2))
        return 0

    print(f"─ persona search · query: {args.query!r}  ({len(scored)}/{len(docs)} hits) ──")
    for s, d in top:
        body = d["text"].replace("\n", " ")
        if len(body) > 140:
            body = body[:137] + "…"
        print(f"  {s:5.2f}  [{d['source']:14}] {d['id']:30}  {body}")
    print(f"──────────────────────────────────────────")
    return 0


if __name__ == "__main__":
    sys.exit(main())
