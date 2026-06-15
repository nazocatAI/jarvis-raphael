#!/usr/bin/env python3
"""
《第二人格 — 受け入れ》— Restore a persona_export bundle to a fresh
JARVIS_WORKSPACE on another machine.

Safe by default: refuses to overwrite an existing JARVIS_WORKSPACE unless
--force is given. Verifies sha256 against the manifest before extracting
each file.

Usage:
    persona import jarvis-export-20260614_233000-v1.3.0.tar.gz
    persona import <path> --dst ~/JARVIS_WORKSPACE_v2
    persona import <path> --verify-only      # check manifest hashes; don't write
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import sys
import tarfile
from pathlib import Path


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("archive", help="Path to .tar.gz produced by persona export")
    ap.add_argument("--dst", default=str(Path.home() / "JARVIS_WORKSPACE"),
                    help="Where to restore (default: ~/JARVIS_WORKSPACE)")
    ap.add_argument("--force", action="store_true",
                    help="Overwrite existing destination")
    ap.add_argument("--verify-only", action="store_true",
                    help="Verify all hashes match manifest, do not write")
    args = ap.parse_args()

    src = Path(args.archive).expanduser()
    if not src.exists():
        print(f"[import] no such archive: {src}", file=sys.stderr)
        return 2
    dst = Path(args.dst).expanduser()

    print(f"[import] reading {src}  ({src.stat().st_size/1024/1024:.1f} MB)")

    # Pass 1: read manifest
    manifest: dict | None = None
    with tarfile.open(src, "r:gz") as tar:
        for m in tar.getmembers():
            if m.name.endswith("export-manifest.json") and m.isfile():
                f = tar.extractfile(m)
                if f is None:
                    continue
                manifest = json.loads(f.read().decode("utf-8"))
                break

    if not manifest:
        print(f"[import] archive has no export-manifest.json — not a persona export", file=sys.stderr)
        return 2

    print(f"  exported_at: {manifest.get('exported_at', '?')}")
    print(f"  version:     {manifest.get('version', '?')}")
    print(f"  host:        {manifest.get('host', '?')}")
    print(f"  file_count:  {manifest.get('file_count', '?')}")

    by_path: dict[str, dict] = {f["path"]: f for f in manifest.get("files", [])}

    # Pass 2: verify
    print("[import] verifying hashes…")
    failed: list[str] = []
    with tarfile.open(src, "r:gz") as tar:
        for m in tar.getmembers():
            if not m.isfile():
                continue
            if m.name.endswith("export-manifest.json"):
                continue
            arc_rel = m.name
            for prefix in ("JARVIS_WORKSPACE/",):
                if arc_rel.startswith(prefix):
                    arc_rel = arc_rel[len(prefix):]
            expected = by_path.get(arc_rel)
            if not expected:
                continue
            f = tar.extractfile(m)
            if f is None:
                continue
            data = f.read()
            digest = _sha256_bytes(data)
            if digest != expected.get("sha256"):
                failed.append(arc_rel)
    if failed:
        print(f"[import] ✗ hash mismatch on {len(failed)} files:")
        for n in failed[:10]:
            print(f"    {n}")
        return 3
    print(f"[import] ✓ all {len(by_path)} files verified")

    if args.verify_only:
        return 0

    if dst.exists() and any(dst.iterdir()) and not args.force:
        print(f"[import] {dst} exists and is non-empty — pass --force to overwrite",
              file=sys.stderr)
        return 2
    dst.mkdir(parents=True, exist_ok=True)

    print(f"[import] extracting to {dst}")
    with tarfile.open(src, "r:gz") as tar:
        # Filter to strip the JARVIS_WORKSPACE/ prefix so extracting lands
        # files directly into --dst rather than dst/JARVIS_WORKSPACE/
        for m in tar.getmembers():
            if m.name.endswith("export-manifest.json"):
                continue
            arc_rel = m.name
            for prefix in ("JARVIS_WORKSPACE/",):
                if arc_rel.startswith(prefix):
                    arc_rel = arc_rel[len(prefix):]
            if not arc_rel:
                continue
            target = dst / arc_rel
            if m.isdir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            f = tar.extractfile(m)
            if f is None:
                continue
            target.write_bytes(f.read())
            target.chmod(m.mode if m.mode else 0o644)

    # Save manifest separately for reference
    (dst / "export-manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    print(f"[import] ✓ restored {len(by_path)} files")
    print(f"  next: cd {dst} && bin/persona init && bin/persona doctor")
    return 0


if __name__ == "__main__":
    sys.exit(main())
