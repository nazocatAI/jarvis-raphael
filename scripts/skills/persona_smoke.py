#!/usr/bin/env python3
"""
《第二人格 — 統合スモーク》— End-to-end exercise of the major surfaces,
without spending Claude tokens. Runs in seconds.

What it does (in order):
  1. persona init --quiet
  2. persona doctor (must be 0 fail)
  3. persona test (prompt builders + filters + channels)
  4. Build & verify a draft .in via HTTP inbox (starts server, POSTs, shuts down)
  5. watch_loop --once --dry-run (must detect the .in)
  6. persona privacy scan against a known bad string (must block)
  7. persona corpus stats
  8. persona daily (today)
  9. persona status

Each step returns a status. Final summary: PASS or FAIL with count.

Usage:
    persona smoke
    persona smoke --verbose
"""
from __future__ import annotations

import argparse
import json
import os
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
BIN = ROOT / "bin" / "persona"


def _run(cmd: list[str], verbose: bool, timeout: int = 60) -> tuple[int, str]:
    if verbose:
        print(f"  $ {' '.join(cmd)}")
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        out = (proc.stdout or "") + (proc.stderr or "")
        return proc.returncode, out
    except subprocess.TimeoutExpired:
        return 124, "(timeout)"
    except FileNotFoundError as e:
        return 127, str(e)


def _free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def _wait_health(port: int, timeout: int = 5) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=1) as r:
                if r.status == 200:
                    return True
        except Exception:
            time.sleep(0.2)
    return False


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--verbose", "-v", action="store_true")
    args = ap.parse_args()

    results: list[tuple[str, bool, str]] = []
    v = args.verbose

    # 1. init
    rc, _ = _run([str(BIN), "init", "--quiet"], v, timeout=10)
    results.append(("init", rc == 0, f"rc={rc}"))

    # 2. doctor
    rc, out = _run([str(BIN), "doctor"], v, timeout=10)
    # Expect "summary: 0 fail" line
    ok = rc == 0 and "0 fail" in out
    results.append(("doctor", ok, "0-fail" if ok else "FAIL"))

    # 3. test
    rc, out = _run([str(BIN), "test"], v, timeout=10)
    ok = rc == 0 and "pass" in out.lower()
    results.append(("test", ok, "all checks pass" if ok else "FAIL"))

    # 4. inbox-http end-to-end
    port = _free_port()
    server = subprocess.Popen(
        [str(BIN), "inbox-http", "--port", str(port)],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    try:
        if not _wait_health(port, timeout=5):
            results.append(("inbox-http", False, "health failed"))
        else:
            req = urllib.request.Request(
                f"http://127.0.0.1:{port}/draft",
                data=json.dumps({
                    "channel": "smoke:test",
                    "from": "smoke",
                    "context": "",
                    "text": "スモークテスト用",
                    "voice": "master",
                }).encode("utf-8"),
                headers={"Content-Type": "application/json"},
            )
            with urllib.request.urlopen(req, timeout=3) as resp:
                body = json.loads(resp.read())
            ok = body.get("ok") is True and body.get("id")
            results.append(("inbox-http", ok, f"id={body.get('id', '?')[:20]}"))

            # Shutdown server cleanly
            try:
                urllib.request.urlopen(urllib.request.Request(
                    f"http://127.0.0.1:{port}/shutdown",
                    method="POST",
                ), timeout=2)
            except Exception:
                server.terminate()
    finally:
        if server.poll() is None:
            server.terminate()
            try:
                server.wait(timeout=3)
            except subprocess.TimeoutExpired:
                server.kill()

    # 5. watch_loop dry-run (should see the .in we just queued)
    rc, out = _run([str(BIN), "watch", "--once", "--dry-run"], v, timeout=15)
    detected = "process " in out and "smoke:test" in out
    results.append(("watch dry-run", detected, "saw the queued .in" if detected else "MISS"))

    # 6. privacy scan
    proc = subprocess.run(
        [str(BIN), "privacy", "scan", "--stdin"],
        input="sk-ant-api03-fakefakefakefakefakefakefake1234567890",
        capture_output=True, text=True, timeout=10,
    )
    blocked = "BLOCK" in proc.stdout
    results.append(("privacy", blocked, "blocked anthropic_key" if blocked else "DID NOT BLOCK"))

    # 7. corpus stats
    rc, out = _run([str(BIN), "corpus", "stats"], v, timeout=5)
    n = 0
    for line in out.splitlines():
        if "entries" in line:
            for tok in line.split():
                if tok.isdigit():
                    n = int(tok); break
    results.append(("corpus stats", rc == 0, f"{n} entries"))

    # 8. daily
    rc, _ = _run([str(BIN), "daily"], v, timeout=5)
    results.append(("daily", rc == 0, "ok"))

    # 9. status
    rc, _ = _run([str(BIN), "status"], v, timeout=5)
    results.append(("status", rc == 0, "ok"))

    # Render
    print()
    print("─ persona smoke ───────────────────────────────")
    fails = 0
    for name, ok, note in results:
        sym = "✅" if ok else "❌"
        if not ok:
            fails += 1
        print(f"  {sym} {name:18}  {note}")
    print("───────────────────────────────────────────────")
    total = len(results)
    print(f"summary: {total - fails}/{total} passed{'  · ALL GREEN' if fails == 0 else ''}")
    return 0 if fails == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
