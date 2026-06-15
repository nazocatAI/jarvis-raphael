#!/usr/bin/env python3
"""
《第二人格 — 統合ポーラ》— Run all ingest pollers as one daemon.

Launches iMessage and Obsidian pollers in parallel threads. Single point of
control: one process to start, one .jarvis/STOP to halt them all, one log
to tail.

Each child poller honors --once / --interval independently, but the
defaults below are tuned for low-overhead always-on operation.

Usage:
    persona poll-all                              # default: imessage + obsidian
    persona poll-all --no-imessage                # disable iMessage poller
    persona poll-all --no-obsidian                # disable Obsidian poller
    persona poll-all --imessage-interval 30 --obsidian-interval 300
    persona poll-all --obsidian-vault ~/notes
    persona poll-all --imessage-allowlist alice,bob
    persona poll-all --once                       # one sweep then exit

Each poller's output prefix is its name (iMessage / Obsidian) so the
combined log stays readable.

Stop: touch ~/JARVIS_WORKSPACE/.jarvis/STOP — both pollers exit on next cycle.
"""
from __future__ import annotations

import argparse
import importlib.util
import signal
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
SKILLS = ROOT / "scripts" / "skills"
STOP = ROOT / ".jarvis" / "STOP"


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"failed to load {name}")
    m = importlib.util.module_from_spec(spec)
    sys.modules[name] = m
    spec.loader.exec_module(m)
    return m


class TaggedStdout:
    """Wraps stdout writes to prefix each line with a tag."""

    def __init__(self, tag: str, base):
        self.tag = tag
        self.base = base
        self._buf = ""

    def write(self, s: str):
        self._buf += s
        if "\n" in s:
            lines = self._buf.split("\n")
            for line in lines[:-1]:
                self.base.write(f"[{self.tag}] {line}\n")
            self._buf = lines[-1]
        return len(s)

    def flush(self):
        if self._buf:
            self.base.write(f"[{self.tag}] {self._buf}")
            self._buf = ""
        self.base.flush()


def run_imessage(args):
    """Run iMessage poller in this thread."""
    sys.stdout = TaggedStdout("iMessage", sys.__stdout__)
    sys.stderr = TaggedStdout("iMessage", sys.__stderr__)
    try:
        mod = _load("imessage_poller", SKILLS / "imessage_poller.py")
        # Build argv as if invoked from CLI
        argv = ["imessage_poller", "--interval", str(args.imessage_interval)]
        if args.imessage_allowlist:
            argv.extend(["--allowlist", args.imessage_allowlist])
        if args.once:
            argv.append("--once")
        if args.dry_run:
            argv.append("--dry-run")
        sys.argv = argv
        mod.main()
    except SystemExit:
        pass
    except Exception as e:
        sys.stderr.write(f"crashed: {e}\n")


def run_obsidian(args):
    sys.stdout = TaggedStdout("Obsidian", sys.__stdout__)
    sys.stderr = TaggedStdout("Obsidian", sys.__stderr__)
    try:
        mod = _load("obsidian_watcher", SKILLS / "obsidian_watcher.py")
        argv = ["obsidian_watcher", "--interval", str(args.obsidian_interval)]
        if args.obsidian_vault:
            argv.extend(["--vault", args.obsidian_vault])
        if args.once:
            argv.append("--once")
        sys.argv = argv
        mod.main()
    except SystemExit:
        pass
    except Exception as e:
        sys.stderr.write(f"crashed: {e}\n")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--no-imessage", action="store_true")
    ap.add_argument("--no-obsidian", action="store_true")
    ap.add_argument("--imessage-interval", type=int, default=30)
    ap.add_argument("--imessage-allowlist", default="")
    ap.add_argument("--obsidian-interval", type=int, default=300)
    ap.add_argument("--obsidian-vault", default="")
    ap.add_argument("--once", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    threads: list[threading.Thread] = []
    if not args.no_imessage:
        t = threading.Thread(target=run_imessage, args=(args,), daemon=True)
        threads.append(t)
    if not args.no_obsidian:
        t = threading.Thread(target=run_obsidian, args=(args,), daemon=True)
        threads.append(t)
    if not threads:
        print("[poll-all] both pollers disabled — exiting", file=sys.stderr)
        return 2

    def _sigterm(_a, _b):
        print("\n[poll-all] received SIGTERM, exiting")
        sys.exit(0)
    signal.signal(signal.SIGTERM, _sigterm)

    print(f"[poll-all] starting {len(threads)} poller(s) "
          + ("(once)" if args.once else "(continuous)"))
    for t in threads:
        t.start()

    if args.once:
        for t in threads:
            t.join(timeout=120)
        return 0

    # Continuous mode: loop watching for STOP, exit when set
    try:
        while True:
            if STOP.exists():
                print("[poll-all] STOP file detected — exiting")
                return 0
            alive = [t for t in threads if t.is_alive()]
            if not alive:
                print("[poll-all] all pollers died — exiting")
                return 1
            time.sleep(5)
    except KeyboardInterrupt:
        print("\n[poll-all] interrupted")
        return 0


if __name__ == "__main__":
    sys.exit(main())
