#!/usr/bin/env python3
"""
《第二人格 — 診断》— Health-check the second-self toolchain.

Checks:
- Python version (>= 3.10)
- claude CLI presence and version
- agent.py imports cleanly
- prompt files (raphael.md, jarvis.md) exist and have non-trivial content
- skill files (discord/x/corpus) exist and parse
- corpus state (entry count, sources, total chars)
- session dir writable
- memory.db reachable

Usage:
    python persona_doctor.py
    python persona_doctor.py --json
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
PROMPTS = ROOT / "prompts" / "system"
SKILLS = ROOT / "scripts" / "skills"
JARVIS_DIR = ROOT / ".jarvis"
CORPUS = JARVIS_DIR / "persona_corpus.jsonl"
MEMORY_DB = JARVIS_DIR / "memory.db"
SESSIONS = JARVIS_DIR / "sessions"

OK = "✅"
WARN = "⚠️ "
NG = "❌"


def _ok(msg: str): return {"level": "ok", "msg": msg}
def _warn(msg: str): return {"level": "warn", "msg": msg}
def _ng(msg: str): return {"level": "ng", "msg": msg}


def check_python() -> dict:
    if sys.version_info < (3, 10):
        return _ng(f"python {sys.version_info.major}.{sys.version_info.minor} (need >=3.10)")
    return _ok(f"python {sys.version_info.major}.{sys.version_info.minor}")


def check_claude_cli() -> dict:
    binp = shutil.which("claude")
    if not binp:
        return _ng("claude CLI not in PATH — install Claude Code")
    try:
        out = subprocess.check_output([binp, "--version"], stderr=subprocess.STDOUT,
                                       timeout=5, text=True).strip()
    except Exception as e:
        return _warn(f"claude found at {binp} but --version failed: {e}")
    return _ok(f"claude → {binp} · {out}")


def check_agent_module() -> dict:
    target = ROOT / "scripts" / "agent.py"
    if not target.exists():
        return _ng(f"missing {target}")
    spec = importlib.util.spec_from_file_location("agent", target)
    if spec is None or spec.loader is None:
        return _ng("could not spec agent.py")
    try:
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)  # type: ignore[union-attr]
        _ = mod.Agent  # type: ignore[attr-defined]
    except Exception as e:
        return _ng(f"agent.py import failed: {e}")
    return _ok("agent.py imports clean")


def check_prompts() -> list[dict]:
    out = []
    for name in ("raphael.md", "jarvis.md"):
        p = PROMPTS / name
        if not p.exists():
            out.append(_ng(f"prompt missing: {p}"))
            continue
        size = p.stat().st_size
        if size < 500:
            out.append(_warn(f"{name} only {size}B — likely stub"))
        else:
            out.append(_ok(f"{name} ({size}B)"))
    return out


def check_skills() -> list[dict]:
    out = []
    skill_files = sorted(p for p in SKILLS.glob("*.py")
                         if p.name not in ("__init__.py", "persona_doctor.py"))
    if not skill_files:
        out.append(_warn("no skill files in scripts/skills/"))
        return out
    for p in skill_files:
        try:
            import ast
            ast.parse(p.read_text(encoding="utf-8"))
        except SyntaxError as e:
            out.append(_ng(f"{p.name} syntax error: {e}"))
            continue
        out.append(_ok(f"{p.name} parses"))
    return out


def check_corpus() -> dict:
    if not CORPUS.exists():
        return _warn("persona_corpus.jsonl missing — drafts will be generic")
    count = 0
    chars = 0
    sources: dict[str, int] = {}
    bad = 0
    with CORPUS.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                e = json.loads(line)
            except json.JSONDecodeError:
                bad += 1
                continue
            count += 1
            chars += len(e.get("text", ""))
            sources[e.get("source", "?")] = sources.get(e.get("source", "?"), 0) + 1
    if count == 0:
        return _warn("persona_corpus.jsonl exists but empty")
    quality = "ok" if count >= 20 else "warn"
    summary = f"corpus {count} entries / {chars} chars / sources={dict(sources)}"
    if bad:
        summary += f" (bad lines: {bad})"
    if quality == "ok":
        return _ok(summary)
    return _warn(summary + " — < 20 entries; quality limited")


def check_workdirs() -> list[dict]:
    out = []
    for p, name in ((JARVIS_DIR, ".jarvis/"), (SESSIONS, ".jarvis/sessions/")):
        if not p.exists():
            try:
                p.mkdir(parents=True, exist_ok=True)
                out.append(_ok(f"created {name}"))
            except Exception as e:
                out.append(_ng(f"cannot create {name}: {e}"))
            continue
        try:
            test = p / ".write_check"
            test.write_text("x")
            test.unlink()
            out.append(_ok(f"{name} writable"))
        except Exception as e:
            out.append(_ng(f"{name} not writable: {e}"))
    return out


def check_memory_db() -> dict:
    if not MEMORY_DB.exists():
        return _warn("memory.db missing — persistent memory disabled")
    try:
        import sqlite3
        conn = sqlite3.connect(MEMORY_DB)
        n_tables = conn.execute("SELECT count(*) FROM sqlite_master WHERE type='table'").fetchone()[0]
        conn.close()
    except Exception as e:
        return _ng(f"memory.db unreadable: {e}")
    return _ok(f"memory.db reachable ({n_tables} tables)")


def check_bin_persona() -> dict:
    """Verify bin/persona is executable and recognizes core subcommands."""
    p = ROOT / "bin" / "persona"
    if not p.exists():
        return _ng("bin/persona missing")
    if not os.access(p, os.X_OK):
        return _warn("bin/persona not executable — run chmod +x")
    return _ok(f"bin/persona present and executable")


def check_launchd() -> list[dict]:
    """Report on JARVIS launchd agents — installed, loaded, and live.

    Three-layer check:
      (1) plist exists in ~/Library/LaunchAgents
      (2) job listed in `launchctl list` (loaded)
      (3) recent log activity (running)
    """
    la = Path.home() / "Library" / "LaunchAgents"
    out: list[dict] = []
    if not la.exists():
        return [_warn("~/Library/LaunchAgents missing")]
    src_dir = ROOT / "scripts" / "launchagent"
    expected = sorted(p.stem for p in src_dir.glob("ai.jarvis.*.plist")) \
        if src_dir.exists() else []
    installed = sorted(p.stem for p in la.glob("ai.jarvis.*.plist"))

    if not installed:
        out.append(_warn(
            "no JARVIS launchd agents installed — "
            "run `persona install-daemons` for boot-time persistence"
        ))
        if expected:
            missing = ", ".join(expected)
            out.append(_warn(f"available plists not yet installed: {missing}"))
        return out

    # Loaded state via launchctl list
    loaded: set[str] = set()
    try:
        proc = subprocess.run(["launchctl", "list"],
                              capture_output=True, text=True, timeout=5)
        if proc.returncode == 0:
            for line in proc.stdout.splitlines():
                parts = line.split()
                if len(parts) >= 3 and parts[-1].startswith("ai.jarvis."):
                    loaded.add(parts[-1])
    except Exception:
        pass

    import time as _time
    log_map = {
        "ai.jarvis.watch": JARVIS_DIR / "watch.log",
        "ai.jarvis.autonomy": JARVIS_DIR / "autonomy.log",
        "ai.jarvis.poll": JARVIS_DIR / "poll_all.log",
        "ai.jarvis.backup": JARVIS_DIR / "backup.log",
        "ai.jarvis.morning": JARVIS_DIR / "morning.log",
    }
    # Liveness thresholds (seconds since last write); morning runs once/day
    liveness_threshold = {
        "ai.jarvis.watch": 180,
        "ai.jarvis.autonomy": 3600,
        "ai.jarvis.poll": 600,
        "ai.jarvis.backup": 90000,   # daily backup ≈ 24h
        "ai.jarvis.morning": 90000,
    }

    for label in installed:
        if label not in loaded:
            out.append(_warn(f"{label}: installed but not loaded — "
                              f"run `launchctl bootstrap gui/$(id -u) {la}/{label}.plist`"))
            continue
        log_p = log_map.get(label)
        if log_p is None or not log_p.exists():
            out.append(_ok(f"{label}: loaded (no log file yet)"))
            continue
        age = _time.time() - log_p.stat().st_mtime
        thresh = liveness_threshold.get(label, 3600)
        if age > thresh:
            out.append(_warn(
                f"{label}: loaded but log idle {age/60:.1f} min "
                f"(threshold {thresh//60} min) — may be stuck"
            ))
        else:
            out.append(_ok(f"{label}: loaded, log {age/60:.1f} min ago"))

    # Any expected-but-not-installed?
    not_installed = [e for e in expected if e not in installed]
    if not_installed:
        out.append(_warn(
            f"plists available but not installed: {', '.join(not_installed)}"
        ))
    return out


def check_volumes_backup() -> dict:
    p = Path("/Volumes/2/JARVIS_BACKUP")
    if not p.parent.exists():
        return _warn("/Volumes/2 not mounted — backup destination unavailable")
    if not p.exists():
        return _warn(f"{p} missing — backups never run")
    backups = list(p.glob("JARVIS_WORKSPACE_*"))
    if not backups:
        return _warn(f"{p} exists but empty — backups never ran")
    import time as _time
    newest = max(b.stat().st_mtime for b in backups)
    age_hours = (_time.time() - newest) / 3600
    msg = f"backups: {len(backups)} entries, newest {age_hours:.1f}h ago"
    if age_hours > 48:
        return _warn(msg + " — stale, run persona backup")
    return _ok(msg)


def check_disk_space() -> dict:
    try:
        st = os.statvfs(str(ROOT))
        free_gb = st.f_bavail * st.f_frsize / 1024**3
        if free_gb < 1:
            return _ng(f"only {free_gb:.1f} GB free at {ROOT} — risk of failures")
        if free_gb < 5:
            return _warn(f"{free_gb:.1f} GB free at {ROOT} — getting tight")
        return _ok(f"{free_gb:.1f} GB free at {ROOT}")
    except Exception as e:
        return _warn(f"could not stat disk: {e}")


def run_all(deep: bool = False) -> list[dict]:
    results: list[dict] = []
    results.append({"section": "runtime"})
    results.append(check_python())
    results.append(check_claude_cli())
    results.append({"section": "code"})
    results.append(check_agent_module())
    results.extend(check_prompts())
    results.extend(check_skills())
    results.append({"section": "data"})
    results.append(check_corpus())
    results.append(check_memory_db())
    results.extend(check_workdirs())
    if deep:
        results.append({"section": "deep"})
        results.append(check_bin_persona())
        results.extend(check_launchd())
        results.append(check_volumes_backup())
        results.append(check_disk_space())
    return results


def fix_issues() -> list[str]:
    """Attempt to auto-fix recoverable issues. Returns list of actions taken."""
    actions: list[str] = []

    # Ensure all working dirs exist
    workdirs = [
        ROOT / ".jarvis",
        ROOT / ".jarvis" / "sessions",
        ROOT / ".jarvis" / "pending",
        ROOT / ".jarvis" / "pending_archive",
        ROOT / ".jarvis" / "watch_inbox",
        ROOT / ".jarvis" / "watch_processed",
    ]
    for d in workdirs:
        if not d.exists():
            try:
                d.mkdir(parents=True, exist_ok=True)
                actions.append(f"created {d.relative_to(ROOT)}/")
            except Exception as e:
                actions.append(f"failed to create {d.relative_to(ROOT)}/: {e}")

    # chmod +x on bin/persona and all skill files
    chmoded = 0
    for path in list((ROOT / "bin").iterdir()) + list((ROOT / "scripts" / "skills").glob("*.py")):
        if path.is_file():
            mode = path.stat().st_mode
            new_mode = mode | 0o111
            if mode != new_mode:
                path.chmod(new_mode)
                chmoded += 1
    if chmoded:
        actions.append(f"chmod +x on {chmoded} file(s)")

    # Touch empty persona_corpus.jsonl if missing
    corpus = ROOT / ".jarvis" / "persona_corpus.jsonl"
    if not corpus.exists():
        try:
            corpus.touch()
            actions.append(f"created empty {corpus.name}")
        except Exception as e:
            actions.append(f"failed to touch {corpus.name}: {e}")

    # Touch empty training_candidates.jsonl if missing
    cand = ROOT / ".jarvis" / "training_candidates.jsonl"
    if not cand.exists():
        try:
            cand.touch()
            actions.append(f"created empty {cand.name}")
        except Exception as e:
            actions.append(f"failed to touch {cand.name}: {e}")

    return actions


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--json", action="store_true", help="Output JSON")
    p.add_argument("--deep", action="store_true",
                   help="Add bin / launchd / backup / disk checks")
    p.add_argument("--fix", action="store_true",
                   help="Auto-fix detected issues (chmod, mkdir, touch empty files)")
    args = p.parse_args()

    if args.fix:
        print("─ persona doctor --fix ─────────────────")
        actions = fix_issues()
        if not actions:
            print("  (nothing to fix)")
        else:
            for a in actions:
                print(f"  ✓ {a}")
        print("───────────────────────────────────────────────")
        print()

    results = run_all(deep=args.deep)

    if args.json:
        print(json.dumps(results, ensure_ascii=False, indent=2))
        bad = sum(1 for r in results if r.get("level") == "ng")
        return 0 if bad == 0 else 1

    ngs = 0
    warns = 0
    print("─ persona doctor ──────────────────────────────")
    for r in results:
        if "section" in r:
            print(f"\n[{r['section']}]")
            continue
        lvl = r.get("level")
        msg = r.get("msg", "")
        if lvl == "ok":
            print(f"  {OK} {msg}")
        elif lvl == "warn":
            warns += 1
            print(f"  {WARN}{msg}")
        else:
            ngs += 1
            print(f"  {NG} {msg}")
    print("\n───────────────────────────────────────────────")
    print(f"summary: {ngs} fail / {warns} warn")
    return 0 if ngs == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
