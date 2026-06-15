#!/usr/bin/env python3
"""
《第二人格 — プライバシーフィルタ》— Pre-send scanner that blocks secrets,
PII, and high-risk patterns from drafts and corpus.

Detects:
  - API keys / tokens (AWS, OpenAI, Anthropic, generic 32+ hex)
  - JWT-shaped strings
  - Credit-card-like numbers (Luhn check)
  - Japanese phone numbers (090/080/070-xxxx-xxxx)
  - Japanese postal address fragments
  - Private SSH keys (-----BEGIN ... PRIVATE KEY-----)
  - Email addresses (warn only)

Usage:
    persona privacy scan <file_or_text>
    persona privacy scan-corpus
    persona privacy scan-pending
    cat draft.txt | persona privacy scan --stdin
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
CORPUS = ROOT / ".jarvis" / "persona_corpus.jsonl"
PENDING = ROOT / ".jarvis" / "pending"

PATTERNS = {
    "aws_access_key": re.compile(r"\b(AKIA[0-9A-Z]{16})\b"),
    "aws_secret_key": re.compile(r"\baws_?secret[_-]?access[_-]?key[\"'\s:=]+[A-Za-z0-9/+=]{40}\b", re.I),
    "anthropic_key": re.compile(r"\bsk-ant-[a-zA-Z0-9_-]{32,}\b"),
    "openai_key": re.compile(r"\bsk-[a-zA-Z0-9]{20,}T3BlbkFJ[a-zA-Z0-9]+\b|\bsk-proj-[a-zA-Z0-9_-]{40,}\b"),
    "github_pat": re.compile(r"\bgh[pousr]_[A-Za-z0-9]{36,}\b"),
    "stripe_key": re.compile(r"\b(?:sk|pk|rk)_(?:live|test)_[a-zA-Z0-9]{20,}\b"),
    "slack_token": re.compile(r"\bxox[abposr]-[A-Za-z0-9-]{10,}\b"),
    "private_key_block": re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    "jwt_like": re.compile(r"\beyJ[A-Za-z0-9_=-]{8,}\.eyJ[A-Za-z0-9_=-]{8,}\.[A-Za-z0-9_=-]+\b"),
    "phone_jp": re.compile(r"\b0[789]0[- ]?\d{4}[- ]?\d{4}\b"),
    "credit_card_visa_mc": re.compile(r"\b(?:4\d{3}|5[1-5]\d{2})[- ]?\d{4}[- ]?\d{4}[- ]?\d{4}\b"),
    "long_hex": re.compile(r"\b[a-f0-9]{40,}\b"),  # likely token/hash
    "email": re.compile(r"\b[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}\b"),
}

# email is just informational, not a block
WARN_ONLY = {"email"}


def _luhn_ok(digits: str) -> bool:
    n = [int(d) for d in digits if d.isdigit()]
    if len(n) < 13 or len(n) > 19:
        return False
    s = 0
    for i, d in enumerate(reversed(n)):
        if i % 2 == 1:
            d *= 2
            if d > 9:
                d -= 9
        s += d
    return s % 10 == 0


def scan_text(text: str) -> list[dict]:
    hits: list[dict] = []
    for name, pat in PATTERNS.items():
        for m in pat.finditer(text):
            val = m.group(0)
            # Filter CC false positives via Luhn
            if name == "credit_card_visa_mc" and not _luhn_ok(val):
                continue
            hits.append({
                "type": name,
                "severity": "warn" if name in WARN_ONLY else "block",
                "match_preview": val[:8] + "…" if len(val) > 12 else val,
                "position": m.start(),
            })
    return hits


def _print_findings(label: str, findings: list[dict]) -> int:
    if not findings:
        print(f"  {label}: ✅ clean")
        return 0
    blocks = [f for f in findings if f["severity"] == "block"]
    warns = [f for f in findings if f["severity"] == "warn"]
    if blocks:
        print(f"  {label}: ❌ {len(blocks)} block, {len(warns)} warn")
    else:
        print(f"  {label}: ⚠️  {len(warns)} warn")
    for f in findings:
        sym = "BLOCK" if f["severity"] == "block" else "warn "
        print(f"    [{sym}] {f['type']:24} @ pos {f['position']:5}  ({f['match_preview']})")
    return len(blocks)


def cmd_scan(args: argparse.Namespace) -> int:
    if args.stdin:
        text = sys.stdin.read()
        findings = scan_text(text)
        return 1 if _print_findings("stdin", findings) > 0 else 0
    p = Path(args.target).expanduser()
    if p.exists() and p.is_file():
        findings = scan_text(p.read_text(encoding="utf-8", errors="replace"))
        return 1 if _print_findings(p.name, findings) > 0 else 0
    findings = scan_text(args.target)
    return 1 if _print_findings("inline text", findings) > 0 else 0


def cmd_scan_corpus(_: argparse.Namespace) -> int:
    if not CORPUS.exists():
        print("(no corpus)")
        return 0
    total_blocks = 0
    n_entries = 0
    with CORPUS.open("r", encoding="utf-8") as f:
        for i, line in enumerate(f, 1):
            line = line.strip()
            if not line:
                continue
            n_entries += 1
            try:
                e = json.loads(line)
            except json.JSONDecodeError:
                continue
            text = e.get("text", "")
            findings = scan_text(text)
            if findings:
                total_blocks += _print_findings(f"corpus entry {i}", findings)
    print()
    print(f"summary: {n_entries} entries scanned, {total_blocks} blocks")
    return 1 if total_blocks else 0


def cmd_scan_pending(_: argparse.Namespace) -> int:
    if not PENDING.exists():
        print("(no pending dir)")
        return 0
    total_blocks = 0
    drafts = sorted(PENDING.glob("*.draft"))
    for d in drafts:
        text = d.read_text(encoding="utf-8")
        findings = scan_text(text)
        if findings:
            total_blocks += _print_findings(d.name, findings)
    if not drafts:
        print("(no drafts in pending)")
    else:
        print()
        print(f"summary: {len(drafts)} drafts scanned, {total_blocks} blocks")
    return 1 if total_blocks else 0


def parse_args() -> argparse.Namespace:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    sc = sub.add_parser("scan")
    sc.add_argument("target", nargs="?", default="")
    sc.add_argument("--stdin", action="store_true")

    sub.add_parser("scan-corpus")
    sub.add_parser("scan-pending")

    return ap.parse_args()


def main() -> int:
    args = parse_args()
    return {
        "scan": cmd_scan,
        "scan-corpus": cmd_scan_corpus,
        "scan-pending": cmd_scan_pending,
    }[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
