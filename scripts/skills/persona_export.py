#!/usr/bin/env python3
"""
《第二人格 — 持ち出し》— Bundle the system into a portable archive.

Produces a single .tar.gz that contains everything needed to reproduce
this JARVIS_WORKSPACE on another machine:
  - bin/                 (jarvis, raphael, persona)
  - prompts/system/      (raphael.md, jarvis.md and their .bak)
  - scripts/             (agent.py, skills/, launchagent/, completions/)
  - docs/                (all design docs)
  - web/                 (landing pages)
  - .jarvis/persona_corpus.jsonl       (style samples)
  - .jarvis/memory.db                   (persistent memory)
  - .jarvis/training_candidates.jsonl   (LoRA queue)
  - .jarvis/feedback.jsonl              (quality signals)
  - README.md, CHANGELOG.md, VERSION
  - export-manifest.json (metadata: timestamp, host, version, sha256 per file)

What's NOT included (regenerate locally):
  - node_modules, .next, tsconfig.tsbuildinfo
  - .jarvis/sessions/*.uuid (will be re-created)
  - .jarvis/pending/, pending_archive/ (per-user state)
  - .git
  - watch.log, *.log

Usage:
    persona export                                  # → /Volumes/2/JARVIS_BACKUP/exports/jarvis-export-<ts>.tar.gz
    persona export --dst ~/desktop
    persona export --include-sessions               # also bundle session UUIDs
    persona export --include-pending                # also bundle in-flight drafts
    persona export --dry-run                        # print what would be bundled
"""
from __future__ import annotations

import argparse
import datetime as _dt
import hashlib
import json
import platform
import sys
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent

# Mandatory: paths relative to ROOT that get bundled.
CORE_INCLUDES = [
    "bin",
    "prompts/system",
    "scripts/agent.py",
    "scripts/voice_io.py",
    "scripts/wake_router.py",
    "scripts/skills",
    "scripts/launchagent",
    "scripts/completions",
    "docs",
    "web",
    "README.md",
    "CHANGELOG.md",
    "VERSION",
    "AGENTS.md",
    ".jarvis/persona_corpus.jsonl",
    ".jarvis/memory.db",
    ".jarvis/training_candidates.jsonl",
    ".jarvis/feedback.jsonl",
]

# Always excluded substrings (relative path contains)
EXCLUDE_GLOBS = (
    "node_modules", ".next", "__pycache__", ".pytest_cache",
    "tsconfig.tsbuildinfo", ".uuid", ".log", ".DS_Store",
)


def _ts() -> str:
    return _dt.datetime.now().strftime("%Y%m%d_%H%M%S")


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _should_skip(name: str) -> bool:
    return any(g in name for g in EXCLUDE_GLOBS)


def _gather(extra: list[str]) -> list[Path]:
    paths: list[Path] = []
    for rel in CORE_INCLUDES + extra:
        p = ROOT / rel
        if not p.exists():
            continue
        if p.is_file():
            paths.append(p)
        else:
            for child in p.rglob("*"):
                if child.is_file() and not _should_skip(str(child)):
                    paths.append(child)
    # Sort + dedupe
    seen: set[Path] = set()
    out: list[Path] = []
    for p in paths:
        if p in seen:
            continue
        seen.add(p)
        out.append(p)
    return sorted(out)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dst", default="/Volumes/2/JARVIS_BACKUP/exports",
                    help="Destination directory (default: /Volumes/2/JARVIS_BACKUP/exports)")
    ap.add_argument("--include-sessions", action="store_true",
                    help="Also bundle .jarvis/sessions/")
    ap.add_argument("--include-pending", action="store_true",
                    help="Also bundle pending/ and pending_archive/")
    ap.add_argument("--include-watch", action="store_true",
                    help="Also bundle watch_inbox/, watch_processed/")
    ap.add_argument("--dry-run", action="store_true",
                    help="Print manifest without writing the archive")
    args = ap.parse_args()

    extra: list[str] = []
    if args.include_sessions:
        extra.append(".jarvis/sessions")
    if args.include_pending:
        extra.append(".jarvis/pending")
        extra.append(".jarvis/pending_archive")
    if args.include_watch:
        extra.append(".jarvis/watch_inbox")
        extra.append(".jarvis/watch_processed")

    paths = _gather(extra)
    if not paths:
        print("[export] nothing to bundle", file=sys.stderr)
        return 2

    total_bytes = sum(p.stat().st_size for p in paths)
    version = (ROOT / "VERSION").read_text(encoding="utf-8").strip() if (ROOT / "VERSION").exists() else "?"

    if args.dry_run:
        print(f"[export] dry-run · {len(paths)} files · {total_bytes/1024/1024:.1f} MB")
        for p in paths[:30]:
            print(f"  {p.relative_to(ROOT)}")
        if len(paths) > 30:
            print(f"  …and {len(paths) - 30} more")
        return 0

    dst_dir = Path(args.dst).expanduser()
    dst_dir.mkdir(parents=True, exist_ok=True)
    archive_name = f"jarvis-export-{_ts()}-v{version}.tar.gz"
    archive_path = dst_dir / archive_name

    manifest = {
        "exported_at": _dt.datetime.now().isoformat(timespec="seconds"),
        "version": version,
        "host": platform.node(),
        "platform": platform.platform(),
        "file_count": len(paths),
        "total_bytes": total_bytes,
        "files": [],
    }

    print(f"[export] bundling {len(paths)} files into {archive_path}")
    with tarfile.open(archive_path, "w:gz") as tar:
        for p in paths:
            rel = p.relative_to(ROOT)
            arc_name = f"JARVIS_WORKSPACE/{rel}"
            tar.add(p, arcname=arc_name)
            manifest["files"].append({
                "path": str(rel),
                "size": p.stat().st_size,
                "sha256": _sha256(p),
            })

        # Manifest goes in last
        manifest_bytes = json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8")
        info = tarfile.TarInfo("JARVIS_WORKSPACE/export-manifest.json")
        info.size = len(manifest_bytes)
        info.mtime = int(_dt.datetime.now().timestamp())
        import io
        tar.addfile(info, io.BytesIO(manifest_bytes))

    size_mb = archive_path.stat().st_size / 1024 / 1024
    print(f"[export] ✓ {archive_path}  ({size_mb:.1f} MB compressed)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
