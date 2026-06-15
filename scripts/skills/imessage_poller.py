#!/usr/bin/env python3
"""
《第二人格 — iMessage ポーラ》— Poll macOS chat.db for new inbound messages
and feed them into `.jarvis/watch_inbox/` so the existing watch_loop can
generate draft replies.

This bridges the autonomous draft pipeline to a channel master actually uses
(unlike Discord which master skipped).

Setup:
    1. Grant Terminal (or your editor) **Full Disk Access** in
       System Settings → Privacy & Security → Full Disk Access.
       chat.db is protected; without this the poller can't read it.
    2. Run with --dry-run first to confirm scoping looks right.

State:
    .jarvis/imessage_state.json    last polled rowid + ts for resume

Usage:
    persona imessage-watch                              # continuous, 30s default
    persona imessage-watch --interval 60                # poll every 60s
    persona imessage-watch --once                       # one sweep, exit
    persona imessage-watch --dry-run                    # print, don't write
    persona imessage-watch --allowlist alice,bob        # only these handles
    persona imessage-watch --since 24h                  # first-run lookback

Safety:
    - DEFAULT: no auto-send (it's just a poller; watch_loop still drafts only)
    - Allowlist substring match against sender handle (phone/email)
    - .jarvis/STOP halts the poll loop
"""
from __future__ import annotations

import argparse
import datetime as _dt
import json
import re
import signal
import sqlite3
import sys
import threading
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
JARVIS = ROOT / ".jarvis"
INBOX = JARVIS / "watch_inbox"
STATE = JARVIS / "imessage_state.json"
STOP = JARVIS / "STOP"
CHAT_DB = Path.home() / "Library" / "Messages" / "chat.db"

# Apple epoch (cocoa absolute time) — 2001-01-01 00:00:00 UTC
APPLE_EPOCH = _dt.datetime(2001, 1, 1, tzinfo=_dt.timezone.utc)


def cocoa_to_dt(cocoa_ns: int) -> _dt.datetime:
    """Convert Cocoa nanoseconds (or seconds) to a datetime."""
    if cocoa_ns is None:
        return _dt.datetime.now(tz=_dt.timezone.utc)
    # message.date in modern macOS is nanoseconds since Apple epoch
    if cocoa_ns > 10**12:
        seconds = cocoa_ns / 1_000_000_000
    else:
        seconds = cocoa_ns
    return APPLE_EPOCH + _dt.timedelta(seconds=seconds)


def _parse_duration(s: str) -> _dt.timedelta:
    m = re.match(r"^(\d+)([dhmws])$", s.strip())
    if not m:
        raise ValueError(f"bad duration: {s}")
    n = int(m.group(1))
    return {
        "d": _dt.timedelta(days=n),
        "h": _dt.timedelta(hours=n),
        "m": _dt.timedelta(minutes=n),
        "w": _dt.timedelta(weeks=n),
        "s": _dt.timedelta(seconds=n),
    }[m.group(2)]


def load_state() -> dict:
    if not STATE.exists():
        return {"last_rowid": 0}
    try:
        return json.loads(STATE.read_text(encoding="utf-8"))
    except Exception:
        return {"last_rowid": 0}


def save_state(d: dict) -> None:
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")


def fetch_unread(last_rowid: int, since: _dt.datetime | None = None,
                 limit: int = 50) -> list[dict]:
    """Return new inbound messages strictly after last_rowid."""
    if not CHAT_DB.exists():
        raise FileNotFoundError(f"chat.db missing: {CHAT_DB}")
    conn = sqlite3.connect(f"file:{CHAT_DB}?mode=ro", uri=True)
    try:
        # Schema cheat sheet:
        #   message.ROWID, text, handle_id (FK), is_from_me, date
        #   handle.id (phone/email), service
        cur = conn.cursor()
        sql = (
            "SELECT m.ROWID, m.text, m.date, m.is_from_me, "
            "       h.id AS sender, h.service "
            "FROM message m "
            "LEFT JOIN handle h ON m.handle_id = h.ROWID "
            "WHERE m.is_from_me = 0 "
            "  AND m.text IS NOT NULL "
            "  AND m.ROWID > ? "
        )
        params: list = [last_rowid]
        if since is not None:
            # Convert since to Cocoa nanoseconds for comparison
            cocoa_ns = int((since - APPLE_EPOCH).total_seconds() * 1_000_000_000)
            sql += "  AND m.date >= ? "
            params.append(cocoa_ns)
        sql += "ORDER BY m.ROWID ASC LIMIT ?"
        params.append(limit)
        cur.execute(sql, params)
        rows = cur.fetchall()
    finally:
        conn.close()
    out = []
    for rowid, text, date, is_from_me, sender, service in rows:
        out.append({
            "rowid": rowid,
            "text": text or "",
            "date": cocoa_to_dt(date).isoformat() if date else None,
            "sender": sender or "(unknown)",
            "service": service or "?",
        })
    return out


def allowlisted(sender: str, allowlist: list[str]) -> bool:
    if not allowlist:
        return True
    lower = (sender or "").lower()
    return any(a.lower() in lower for a in allowlist)


def write_inbox_entry(msg: dict) -> Path:
    INBOX.mkdir(parents=True, exist_ok=True)
    sender_safe = re.sub(r"[^a-zA-Z0-9_-]", "_", msg["sender"])[:24]
    ts = _dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    entry_id = f"{ts}-imessage-{sender_safe}-{uuid.uuid4().hex[:6]}"
    payload = {
        "channel": f"imessage:{msg['service']}",
        "from": msg["sender"],
        "context": f"rowid={msg['rowid']} · sent {msg.get('date', '?')}",
        "text": msg["text"],
        "voice": "master",
    }
    path = INBOX / f"{entry_id}.in"
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2),
                    encoding="utf-8")
    return path


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--interval", type=int, default=30,
                    help="Poll interval seconds (default 30)")
    ap.add_argument("--once", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--limit", type=int, default=50,
                    help="Max messages per poll (default 50)")
    ap.add_argument("--allowlist", default="",
                    help="Comma-separated sender substrings; empty = allow all")
    ap.add_argument("--since", default="",
                    help="On first run, look back this duration (e.g. 24h). "
                         "Subsequent runs use saved state.")
    ap.add_argument("--reset-state", action="store_true",
                    help="Ignore saved state and start over")
    args = ap.parse_args()

    if not CHAT_DB.exists():
        print(f"[imessage] chat.db not found at {CHAT_DB}", file=sys.stderr)
        return 2

    allowlist = [a.strip() for a in args.allowlist.split(",") if a.strip()]

    state = {} if args.reset_state else load_state()
    last_rowid = int(state.get("last_rowid", 0))

    since = None
    if args.since and last_rowid == 0:
        since = _dt.datetime.now(tz=_dt.timezone.utc) - _parse_duration(args.since)

    print(f"[imessage] watching · interval={args.interval}s · last_rowid={last_rowid} "
          f"· allowlist={allowlist or '(all)'}")
    if args.dry_run:
        print(f"[imessage] DRY-RUN — no .in files will be written")

    def _sigterm(_a, _b):
        print("\n[imessage] received SIGTERM, exiting")
        sys.exit(0)
    # Only register signal handlers when running in the main thread; running
    # under persona poll-all means we're in a worker thread and this errors.
    if threading.current_thread() is threading.main_thread():
        signal.signal(signal.SIGTERM, _sigterm)

    while True:
        if STOP.exists():
            print("[imessage] STOP file present — exiting")
            return 0
        try:
            msgs = fetch_unread(last_rowid, since=since, limit=args.limit)
        except sqlite3.OperationalError as e:
            print(f"[imessage] db error (Full Disk Access?): {e}", file=sys.stderr)
            if args.once:
                return 2
            time.sleep(args.interval)
            continue
        except Exception as e:
            print(f"[imessage] fetch failed: {e}", file=sys.stderr)
            if args.once:
                return 2
            time.sleep(args.interval)
            continue

        for msg in msgs:
            if not allowlisted(msg["sender"], allowlist):
                last_rowid = max(last_rowid, msg["rowid"])
                continue
            text_head = msg["text"].replace("\n", " ")[:60]
            if args.dry_run:
                print(f"[imessage] would queue: rowid={msg['rowid']} "
                      f"from={msg['sender']}  «{text_head}»")
            else:
                p = write_inbox_entry(msg)
                print(f"[imessage] queued → {p.name}  "
                      f"from={msg['sender']}  «{text_head}»")
            last_rowid = max(last_rowid, msg["rowid"])

        # since only applies to first poll
        since = None
        if not args.dry_run:
            save_state({"last_rowid": last_rowid})

        if args.once:
            return 0
        try:
            time.sleep(args.interval)
        except KeyboardInterrupt:
            print("\n[imessage] interrupted")
            return 0


if __name__ == "__main__":
    sys.exit(main())
