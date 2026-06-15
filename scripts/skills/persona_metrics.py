#!/usr/bin/env python3
"""
《第二人格 — メトリクス》— Emit Prometheus-text-format metrics on demand.

Designed to be scraped by an external Prometheus or pushed to a textfile
collector. Can also be served over HTTP via `persona metrics --serve`.

Exposed metrics:
  jarvis_corpus_entries{} — count of persona_corpus entries
  jarvis_pending_drafts{} — count in .jarvis/pending/
  jarvis_training_candidates_total{} — count
  jarvis_feedback_total{verdict="good|bad|neutral"} — counts by verdict
  jarvis_archived_total{decision="approved|rejected|edited"} — lifetime counts
  jarvis_backups_total{} — backup count in /Volumes/2
  jarvis_backup_age_hours{} — age of newest backup
  jarvis_disk_free_bytes{} — free disk at workspace root
  jarvis_version{version="..."} 1 — current VERSION
  jarvis_watch_running{} 1/0 — watch_loop liveness (log < 120s old)

Usage:
    persona metrics                       # write metrics to stdout
    persona metrics --serve --port 9091    # tiny HTTP server at /metrics
    persona metrics --textfile /var/lib/node_exporter/textfile_collector/jarvis.prom
"""
from __future__ import annotations

import argparse
import datetime as _dt
import json
import os
import re
import sys
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
JARVIS = ROOT / ".jarvis"
ARCHIVE = JARVIS / "pending_archive"
CORPUS = JARVIS / "persona_corpus.jsonl"
CANDIDATES = JARVIS / "training_candidates.jsonl"
FEEDBACK = JARVIS / "feedback.jsonl"
PENDING = JARVIS / "pending"
WATCH_LOG = JARVIS / "watch.log"
LATENCY_LOG = JARVIS / "agent_latency.jsonl"
VOICE_METRICS = JARVIS / "voice_metrics.jsonl"
VERSION_FILE = ROOT / "VERSION"
BACKUPS = Path("/Volumes/2/JARVIS_BACKUP")


def _count_jsonl_safely(p: Path) -> int:
    if not p.exists():
        return 0
    return sum(1 for line in p.read_text(encoding="utf-8").splitlines() if line.strip())


def collect() -> list[tuple[str, float, dict[str, str]]]:
    """Return (name, value, labels) tuples."""
    out: list[tuple[str, float, dict[str, str]]] = []

    out.append(("jarvis_corpus_entries", _count_jsonl_safely(CORPUS), {}))
    n_pending = len(list(PENDING.glob("*.draft"))) if PENDING.exists() else 0
    out.append(("jarvis_pending_drafts", n_pending, {}))
    out.append(("jarvis_training_candidates_total", _count_jsonl_safely(CANDIDATES), {}))

    # Feedback by verdict
    verdict_counts: dict[str, int] = {"good": 0, "bad": 0, "neutral": 0}
    if FEEDBACK.exists():
        for line in FEEDBACK.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                e = json.loads(line)
            except json.JSONDecodeError:
                continue
            v = e.get("verdict")
            if v in verdict_counts:
                verdict_counts[v] += 1
    for v, n in verdict_counts.items():
        out.append(("jarvis_feedback_total", n, {"verdict": v}))

    # Archive decisions
    archived_counts: dict[str, int] = {"approved": 0, "rejected": 0, "edited": 0}
    name_re = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}-\d{2}-\d{2}\.(\w+)\.")
    if ARCHIVE.exists():
        for f in ARCHIVE.glob("*.draft"):
            m = name_re.match(f.name)
            if m and m.group(1) in archived_counts:
                archived_counts[m.group(1)] += 1
    for d, n in archived_counts.items():
        out.append(("jarvis_archived_total", n, {"decision": d}))

    # Backups
    if BACKUPS.exists():
        backups = list(BACKUPS.glob("JARVIS_WORKSPACE_*"))
        out.append(("jarvis_backups_total", len(backups), {}))
        if backups:
            newest_mtime = max(b.stat().st_mtime for b in backups)
            age_h = (time.time() - newest_mtime) / 3600
            out.append(("jarvis_backup_age_hours", age_h, {}))
    else:
        out.append(("jarvis_backups_total", 0, {}))

    # Disk
    try:
        st = os.statvfs(str(ROOT))
        free_b = st.f_bavail * st.f_frsize
        out.append(("jarvis_disk_free_bytes", free_b, {}))
    except Exception:
        pass

    # Version
    if VERSION_FILE.exists():
        v = VERSION_FILE.read_text(encoding="utf-8").strip()
        out.append(("jarvis_version", 1, {"version": v}))

    # Watch loop liveness
    if WATCH_LOG.exists():
        age = time.time() - WATCH_LOG.stat().st_mtime
        out.append(("jarvis_watch_running", 1 if age < 120 else 0, {}))
        out.append(("jarvis_watch_log_age_seconds", age, {}))
    else:
        out.append(("jarvis_watch_running", 0, {}))

    # Agent latency stats
    if LATENCY_LOG.exists():
        entries = []
        for line in LATENCY_LOG.read_text(encoding="utf-8", errors="replace").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                e = json.loads(line)
            except json.JSONDecodeError:
                continue
            if "wall_seconds" in e:
                entries.append(e)
        out.append(("jarvis_agent_requests_total", len(entries), {}))
        if entries:
            walls = sorted(e["wall_seconds"] for e in entries if isinstance(e.get("wall_seconds"), (int, float)))
            if walls:
                def pct(p):
                    k = max(0, min(len(walls) - 1, int(round((p / 100) * (len(walls) - 1)))))
                    return walls[k]
                out.append(("jarvis_agent_latency_p50_seconds", pct(50), {}))
                out.append(("jarvis_agent_latency_p90_seconds", pct(90), {}))
                out.append(("jarvis_agent_latency_p99_seconds", pct(99), {}))
            ok_count = sum(1 for e in entries if e.get("ok") is True)
            out.append(("jarvis_agent_requests_ok_total", ok_count, {}))

    # Voice conversation stats
    if VOICE_METRICS.exists():
        v_entries = []
        for line in VOICE_METRICS.read_text(encoding="utf-8", errors="replace").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                e = json.loads(line)
            except json.JSONDecodeError:
                continue
            v_entries.append(e)
        out.append(("jarvis_voice_turns_total", len(v_entries), {}))
        if v_entries:
            stts = sorted(e["stt_ms"] for e in v_entries if isinstance(e.get("stt_ms"), (int, float)))
            resps = sorted(e["resp_ms"] for e in v_entries if isinstance(e.get("resp_ms"), (int, float)))
            def pctv(arr, p):
                if not arr:
                    return 0
                k = max(0, min(len(arr) - 1, int(round((p / 100) * (len(arr) - 1)))))
                return arr[k]
            if stts:
                out.append(("jarvis_voice_stt_p50_ms", pctv(stts, 50), {}))
                out.append(("jarvis_voice_stt_p90_ms", pctv(stts, 90), {}))
            if resps:
                out.append(("jarvis_voice_response_p50_ms", pctv(resps, 50), {}))
                out.append(("jarvis_voice_response_p90_ms", pctv(resps, 90), {}))
            interrupted = sum(1 for e in v_entries if e.get("interrupted"))
            out.append(("jarvis_voice_interrupted_total", interrupted, {}))

    return out


HELP = {
    "jarvis_corpus_entries":             "Number of style samples in persona_corpus.jsonl",
    "jarvis_pending_drafts":             "Drafts awaiting master approval in .jarvis/pending/",
    "jarvis_training_candidates_total":  "Captured (user, assistant) pairs awaiting review",
    "jarvis_feedback_total":             "Quality feedback verdicts (good/bad/neutral)",
    "jarvis_archived_total":             "Lifetime archived drafts by decision",
    "jarvis_backups_total":              "Backup directories in /Volumes/2/JARVIS_BACKUP",
    "jarvis_backup_age_hours":           "Hours since newest backup",
    "jarvis_disk_free_bytes":            "Free bytes at workspace root",
    "jarvis_version":                    "Current VERSION as a label",
    "jarvis_watch_running":              "1 if watch_loop wrote a log within the last 120 s",
    "jarvis_watch_log_age_seconds":      "Seconds since watch.log last modification",
    "jarvis_agent_requests_total":       "Total Agent.send() invocations recorded",
    "jarvis_agent_requests_ok_total":    "Agent.send() invocations that returned without error",
    "jarvis_agent_latency_p50_seconds":  "Median wall time of Agent.send() (s)",
    "jarvis_agent_latency_p90_seconds":  "p90 wall time of Agent.send() (s)",
    "jarvis_agent_latency_p99_seconds":  "p99 wall time of Agent.send() (s)",
    "jarvis_voice_turns_total":          "Total voice conversation turns recorded",
    "jarvis_voice_stt_p50_ms":           "Median Whisper STT latency (ms)",
    "jarvis_voice_stt_p90_ms":           "p90 Whisper STT latency (ms)",
    "jarvis_voice_response_p50_ms":      "Median end-to-end response time (ms)",
    "jarvis_voice_response_p90_ms":      "p90 end-to-end response time (ms)",
    "jarvis_voice_interrupted_total":    "Voice turns where master interrupted Raphael/JARVIS mid-speech",
}
TYPE = {
    "jarvis_corpus_entries":             "gauge",
    "jarvis_pending_drafts":             "gauge",
    "jarvis_training_candidates_total":  "counter",
    "jarvis_feedback_total":             "counter",
    "jarvis_archived_total":             "counter",
    "jarvis_backups_total":              "counter",
    "jarvis_backup_age_hours":           "gauge",
    "jarvis_disk_free_bytes":            "gauge",
    "jarvis_version":                    "gauge",
    "jarvis_watch_running":              "gauge",
    "jarvis_watch_log_age_seconds":      "gauge",
    "jarvis_agent_requests_total":       "counter",
    "jarvis_agent_requests_ok_total":    "counter",
    "jarvis_agent_latency_p50_seconds":  "gauge",
    "jarvis_agent_latency_p90_seconds":  "gauge",
    "jarvis_agent_latency_p99_seconds":  "gauge",
    "jarvis_voice_turns_total":          "counter",
    "jarvis_voice_stt_p50_ms":           "gauge",
    "jarvis_voice_stt_p90_ms":           "gauge",
    "jarvis_voice_response_p50_ms":      "gauge",
    "jarvis_voice_response_p90_ms":      "gauge",
    "jarvis_voice_interrupted_total":    "counter",
}


def render() -> str:
    metrics = collect()
    # Group by name for HELP / TYPE lines
    by_name: dict[str, list[tuple[float, dict[str, str]]]] = {}
    for name, value, labels in metrics:
        by_name.setdefault(name, []).append((value, labels))

    L = []
    for name in sorted(by_name):
        if name in HELP:
            L.append(f"# HELP {name} {HELP[name]}")
        if name in TYPE:
            L.append(f"# TYPE {name} {TYPE[name]}")
        for value, labels in by_name[name]:
            if labels:
                lab = ",".join(f'{k}="{v}"' for k, v in labels.items())
                L.append(f"{name}{{{lab}}} {value:g}")
            else:
                L.append(f"{name} {value:g}")
        L.append("")
    L.append(f"# generated_at {_dt.datetime.now().isoformat(timespec='seconds')}")
    return "\n".join(L)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        sys.stderr.write(f"[metrics] {fmt % args}\n")

    def do_GET(self):
        if self.path != "/metrics":
            self.send_error(404)
            return
        body = render().encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; version=0.0.4; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--serve", action="store_true",
                    help="Serve /metrics over HTTP instead of printing")
    ap.add_argument("--bind", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=9091)
    ap.add_argument("--textfile", default="",
                    help="Atomically write to this path (for node_exporter textfile collector)")
    args = ap.parse_args()

    if args.serve:
        srv = HTTPServer((args.bind, args.port), Handler)
        print(f"[metrics] serving http://{args.bind}:{args.port}/metrics")
        try:
            srv.serve_forever()
        except KeyboardInterrupt:
            return 0
        return 0

    text = render()
    if args.textfile:
        target = Path(args.textfile).expanduser()
        tmp = target.with_suffix(target.suffix + ".tmp")
        tmp.write_text(text + "\n", encoding="utf-8")
        tmp.replace(target)
        print(f"[metrics] wrote {target}", file=sys.stderr)
    else:
        print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
