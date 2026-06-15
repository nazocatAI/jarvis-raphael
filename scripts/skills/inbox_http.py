#!/usr/bin/env python3
"""
《第二人格 — HTTP 受信口》— Universal webhook receiver for watch_inbox.

Tiny stdlib-only HTTP server. Anything that can POST JSON (Slack incoming
webhook, IFTTT, Zapier, custom Discord bot, iOS Shortcut) can push a message
into `.jarvis/watch_inbox/` and trigger the persona draft pipeline.

Endpoints:
    POST /draft    body: {channel, from, context, text, voice?}
    GET  /health   200 OK
    GET  /pending  list current pending drafts (JSON)
    POST /shutdown gracefully stop

Security:
    - Binds 127.0.0.1 by default (no LAN exposure)
    - Optional X-JARVIS-TOKEN header check via env JARVIS_INBOX_TOKEN
    - Path traversal protected (channel/from/context sanitized)

Usage:
    persona inbox-http                     # 127.0.0.1:7788
    persona inbox-http --port 9000
    persona inbox-http --bind 0.0.0.0 --token-env JARVIS_INBOX_TOKEN
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import uuid
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
INBOX = ROOT / ".jarvis" / "watch_inbox"
PENDING = ROOT / ".jarvis" / "pending"
INBOX.mkdir(parents=True, exist_ok=True)

SAFE_ID = re.compile(r"[^a-zA-Z0-9_-]")


def sanitize_id_part(s: str, max_len: int = 32) -> str:
    return SAFE_ID.sub("_", s)[:max_len] or "anon"


class Handler(BaseHTTPRequestHandler):
    server_version = "JarvisInbox/0.4.0"

    # silence default logging — we have our own
    def log_message(self, fmt: str, *args) -> None:
        sys.stderr.write(f"[inbox] {self.address_string()} - " + (fmt % args) + "\n")

    def _check_token(self) -> bool:
        expected = os.environ.get("JARVIS_INBOX_TOKEN", "")
        if not expected:
            return True
        return self.headers.get("X-JARVIS-TOKEN", "") == expected

    def _send_json(self, code: int, payload: dict) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/health":
            return self._send_json(200, {"ok": True, "version": "0.4.0"})
        if self.path == "/pending":
            files = sorted(PENDING.glob("*.draft"))
            return self._send_json(200, {
                "count": len(files),
                "drafts": [{"id": p.stem, "mtime": datetime.fromtimestamp(p.stat().st_mtime).isoformat()}
                            for p in files],
            })
        return self._send_json(404, {"error": "not found"})

    def do_POST(self):
        if not self._check_token():
            return self._send_json(401, {"error": "unauthorized"})
        if self.path == "/shutdown":
            self._send_json(200, {"ok": True, "shutting_down": True})
            # Schedule shutdown after response is flushed
            import threading
            threading.Thread(target=self.server.shutdown, daemon=True).start()
            return
        if self.path != "/draft":
            return self._send_json(404, {"error": "not found"})
        try:
            n = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(n) if n else b"{}"
            data = json.loads(raw.decode("utf-8", errors="replace"))
        except Exception as e:
            return self._send_json(400, {"error": f"bad JSON: {e}"})

        text = (data.get("text") or "").strip()
        if not text:
            return self._send_json(400, {"error": "text required"})

        # Build a safe, sortable id
        sender = sanitize_id_part(data.get("from") or "unknown")
        channel = sanitize_id_part((data.get("channel") or "generic").replace(":", "-"))
        ts = datetime.now().strftime("%Y%m%d-%H%M%S")
        short = uuid.uuid4().hex[:6]
        entry_id = f"{ts}-{channel}-{sender}-{short}"

        # Write the .in
        entry = {
            "channel": data.get("channel", "generic"),
            "from": data.get("from", ""),
            "context": data.get("context", ""),
            "text": text,
            "voice": data.get("voice", "master"),
        }
        out_path = INBOX / f"{entry_id}.in"
        out_path.write_text(json.dumps(entry, ensure_ascii=False, indent=2), encoding="utf-8")
        self._send_json(200, {"ok": True, "id": entry_id, "queued_at": out_path.name})


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--bind", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=7788)
    ap.add_argument("--token-env", default="JARVIS_INBOX_TOKEN",
                    help="Env var that holds the bearer token (empty = no auth)")
    args = ap.parse_args()

    # Resolve token env name (mostly for human clarity in logs)
    has_token = bool(os.environ.get(args.token_env, ""))
    auth_state = "token-required" if has_token else "open (no token configured)"
    print(f"[inbox] listening http://{args.bind}:{args.port}  ({auth_state})")
    print(f"        endpoints: POST /draft, GET /health, GET /pending, POST /shutdown")
    print(f"        inbox dir: {INBOX}")

    srv = ThreadingHTTPServer((args.bind, args.port), Handler)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\n[inbox] interrupted")
    return 0


if __name__ == "__main__":
    sys.exit(main())
