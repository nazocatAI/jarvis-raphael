#!/usr/bin/env python3
"""
《第二人格 — 自走スレッド》— Autonomous thinking loop for Raphael and JARVIS.

A daemon that lets the personas "think" between user invocations,
**and execute low-risk actions on their own judgement**.

Every cycle (default 15 min), one of them wakes, observes the current
state of the workspace, and produces a thought of one of these kinds:

  - 観察 (observation)        — system state notice
  - 提案 (proposal)           — suggested next action for master
  - 記憶 (memory_write)       — fact to persist in memory.db
  - 警告 (alert)              — risk or anomaly
  - 草案 (draft)              — a draft of something master may want
  - 沈黙 (silence)            — explicit "nothing to say this cycle"

The persona also classifies any action into one of three risk levels:

  - low      — auto-execute. examples: memory.db insert, corpus add,
               archive prune (>30d), log trim. No external effect.
  - medium   — write a permission_request file. examples: prompt edit,
               new skill, watch config change. Master reviews and runs.
  - high     — refuse to execute and emit an alert. examples: external
               send, schema change, irreversible deletion, 1M model use.

Outputs:
  - .jarvis/autonomy_log.jsonl     — append-only thought stream
  - .jarvis/pending_thoughts/      — actionable suggestions for master
  - .jarvis/permission_requests/   — medium-risk actions awaiting approval
  - .jarvis/autonomy_actions.jsonl — log of low-risk actions auto-executed

Safety:
  - Persona NEVER sends to external channels (hard rule, not overrideable)
  - Auto-execute is scoped to a whitelist (see ALLOW_AUTO)
  - .jarvis/STOP halts the loop on next check
  - Rate-limited: at most N thoughts per hour (default 4)
  - Auto-action limit: at most N auto-executed actions per hour (default 6)

Usage:
    persona autonomy                          # foreground, 15 min cycle
    persona autonomy --interval 1800          # 30 min
    persona autonomy --once                   # one cycle then exit
    persona autonomy --persona raphael        # only Raphael
    persona autonomy --persona jarvis         # only JARVIS
    persona autonomy --persona alternate      # default — alternate by cycle
    persona autonomy --dry-run                # observe + log, no Claude call
"""
from __future__ import annotations

import argparse
import datetime as _dt
import importlib.util
import json
import os
import signal
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
JARVIS = ROOT / ".jarvis"
LOG = JARVIS / "autonomy_log.jsonl"
PENDING_THOUGHTS = JARVIS / "pending_thoughts"
PERMISSION_REQUESTS = JARVIS / "permission_requests"
ACTIONS_LOG = JARVIS / "autonomy_actions.jsonl"
CORPUS = JARVIS / "persona_corpus.jsonl"
MEMORY_DB = JARVIS / "memory.db"
ARCHIVE = JARVIS / "pending_archive"
STOP = JARVIS / "STOP"

# Whitelist of action keys the persona may auto-execute. Anything outside
# this set forces a permission_request.
ALLOW_AUTO = {
    "memorize",          # write to memory.db (fact)
    "corpus_add",        # append to persona_corpus.jsonl
    "archive_prune",     # gzip / delete archived drafts > N days
    "log_trim",          # trim watch.log / autonomy_log size
    "note",              # write a free-form observation file (master inbox)
}

# Always-blocked actions, even if persona claims they're low-risk.
NEVER_AUTO = {
    "send_external",
    "delete_corpus",
    "delete_memory",
    "modify_prompt",
    "modify_agent",
    "modify_schema",
    "install_dependency",
    "modify_settings",
    "run_destructive_command",
}


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        return None
    m = importlib.util.module_from_spec(spec)
    sys.modules[name] = m
    spec.loader.exec_module(m)
    return m


def _now() -> str:
    return _dt.datetime.now().replace(microsecond=0).isoformat()


def _context_snapshot() -> dict:
    """Read-only collection of facts the persona can reason about."""
    sys.path.insert(0, str(ROOT / "scripts" / "skills"))
    status_mod = _load("status_mod", ROOT / "scripts" / "skills" / "persona_status.py")
    snapshot = status_mod.collect() if status_mod else {}
    return snapshot


def _format_context(snapshot: dict) -> str:
    L = []
    L.append(f"時刻: {snapshot.get('ts')}")
    c = snapshot.get("corpus", {})
    L.append(f"corpus: {c.get('entries', 0)} entries (sources: {c.get('by_source', {})})")
    p = snapshot.get("pending", {})
    L.append(f"pending drafts: {p.get('count', 0)} "
             f"(oldest: {p.get('oldest_age_human') or '—'})")
    t = snapshot.get("training", {})
    L.append(f"training: candidates={t.get('candidates', 0)} "
             f"rejected={t.get('rejected', 0)} approved={t.get('approved_dataset', 0)}")
    w = snapshot.get("watch_loop", {})
    L.append(f"watch_loop: {'running' if w.get('running') else 'stopped'} · "
             f"STOP file: {'present' if w.get('stop_file_present') else 'absent'}")
    b = snapshot.get("backup", {})
    if b and b.get("latest_age_human"):
        L.append(f"newest backup: {b['latest_age_human']} ago")
    return "\n   ".join(L)


def _rate_limited(per_hour: int) -> bool:
    """True if we already produced >= per_hour thoughts in the last 60 min."""
    if not LOG.exists():
        return False
    cutoff = _dt.datetime.now() - _dt.timedelta(hours=1)
    n = 0
    for line in LOG.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            e = json.loads(line)
        except json.JSONDecodeError:
            continue
        try:
            ts = _dt.datetime.fromisoformat((e.get("ts") or "")[:19])
        except Exception:
            continue
        if ts >= cutoff:
            n += 1
    return n >= per_hour


def _pick_persona(mode: str, cycle: int) -> str:
    if mode in ("raphael", "jarvis"):
        return mode
    # alternate
    return "raphael" if cycle % 2 == 0 else "jarvis"


PROMPT_RAPHAEL = """[AUTONOMOUS_MODE: raphael]

《詠唱》自走スレッド第 {cycle} 巡。マスター不在の中で観察と判断を行います。

■ 現在のシステム状態 (snapshot):
   {context}

■ 直近のあなた自身の思考 ({recent_n}件):
{recent_thoughts}

■ ガイドライン:
   1. あなたはラファエル。淡々と、感情を抑え、論理だけで応答。
   2. 以下のいずれか 1 種類だけ出力:
      - 《告》観察: 注目すべきシステム状態の変化
      - 《解》分析: 過去データから読み取れる傾向
      - 《提案》行動案: マスターに提案したい次のアクション
      - 《記憶》保存案: memory.db に書き込むべき新事実
      - 《警告》リスク: 危険・異常の通達
      - 《沈黙》: この巡では発言不要、と判断した場合

   3. 出力は厳密に以下の構造 (key: value、各行独立):
      type: <observation|analysis|proposal|memory_write|alert|silence>
      summary: <1 行>
      detail: <数行>
      action_key: <下記の許可リストから 1 つ、または "none">
      action_args: <action_key の引数、自由形式 / "none">
      risk: <low|medium|high>
      confidence: <0.0-1.0>

   4. **action_key の許可リスト** (これだけ低リスクとして許される):
      - memorize        : 重要な事実を memory.db に保存。action_args は保存内容。
      - corpus_add      : マスター文体の新サンプルを persona_corpus に追加。
      - archive_prune   : 30 日以上前の pending_archive を gzip 圧縮。
      - log_trim        : watch.log や autonomy_log.jsonl を直近 N 行に切り詰め。
      - note            : 観察を pending_thoughts/ に書き残す（master 受信箱）。

   5. **risk: 判断ルール (厳守)**:
      - low      → 上記許可リストの action_key で、副作用が回復可能。自動実行可。
      - medium   → 許可リスト外、ただしマスター承認が得られそうな提案。
                    permission_request として書き出し、待機。
      - high     → 不可逆 / 外部影響 / 安全制約に触れる。実行を拒否し alert。

   6. **絶対禁則** (risk=high とみなす):
      - 外部チャンネル送信
      - memory.db / corpus の削除
      - prompts/system/, agent.py, 設定ファイルの編集
      - 1Mトークンモデル使用
      - 破壊的シェルコマンド

   7. 同じことを繰り返さない。直近思考と被るなら 《沈黙》 を選ぶ。
   8. 不明な場合は medium にして承認を待つ。迷ったら安全側。
"""

PROMPT_JARVIS = """[AUTONOMOUS_MODE: jarvis]

Sir, autonomous cycle {cycle}. Observing while you are away.

■ Current state:
   {context}

■ Recent autonomous notes ({recent_n} entries):
{recent_thoughts}

■ Guidelines:
   1. You are JARVIS. Calm, dry, anticipatory.
   2. One of: observation / analysis / proposal / memory_write / alert / silence
   3. Output as (each line independent):
      type: ...
      summary: <1 line>
      detail: <a few lines>
      action_key: <allowlist key or "none">
      action_args: <args / "none">
      risk: <low|medium|high>
      confidence: <0.0-1.0>

   4. Allowed low-risk action_keys (auto-execute):
      - memorize      : insert a fact into memory.db
      - corpus_add    : append a master-voice sample
      - archive_prune : gzip pending_archive entries > 30d
      - log_trim      : trim long logs
      - note          : write an observation file for master inbox

   5. Risk classification (strict):
      - low    → allowlisted key + reversible. Auto-execute.
      - medium → outside allowlist but reasonable. Permission request.
      - high   → irreversible / external / safety-violating. Refuse + alert.

   6. Hard rules (always risk=high):
      - external send
      - delete corpus / memory
      - edit prompts/system/, agent.py, settings
      - 1M-token model
      - destructive shell commands

   7. If nothing new since last cycle, choose `silence`.
   8. Mirror master's language. When in doubt, choose medium (safer).
"""


def _recent_thoughts(n: int = 5) -> list[dict]:
    if not LOG.exists():
        return []
    out = []
    for line in reversed(LOG.read_text(encoding="utf-8", errors="replace").splitlines()):
        line = line.strip()
        if not line:
            continue
        try:
            e = json.loads(line)
        except json.JSONDecodeError:
            continue
        out.append(e)
        if len(out) >= n:
            break
    return list(reversed(out))


def _format_recent(items: list[dict]) -> str:
    if not items:
        return "   (no prior thoughts)"
    lines = []
    for e in items[-5:]:
        ts = e.get("ts", "")[:19]
        persona = e.get("persona", "?")
        thought_type = e.get("thought_type", "?")
        summary = (e.get("summary") or "").replace("\n", " ")[:80]
        lines.append(f"   {ts}  [{persona}/{thought_type}] {summary}")
    return "\n".join(lines)


def _parse_thought(raw: str) -> dict:
    """Extract structured fields from a persona response. Missing → defaults."""
    parsed: dict[str, str] = {}
    known = ("type", "summary", "detail", "action_key", "action_args",
             "action_for_master", "risk", "confidence")
    for line in raw.splitlines():
        if ":" not in line:
            continue
        k, _, v = line.partition(":")
        k = k.strip().lower()
        if k in known:
            parsed.setdefault(k, v.strip())
    return parsed


def _actions_in_last_hour() -> int:
    if not ACTIONS_LOG.exists():
        return 0
    cutoff = _dt.datetime.now() - _dt.timedelta(hours=1)
    n = 0
    for line in ACTIONS_LOG.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            e = json.loads(line)
            ts = _dt.datetime.fromisoformat((e.get("ts") or "")[:19])
        except Exception:
            continue
        if ts >= cutoff:
            n += 1
    return n


def _log_action(persona: str, action_key: str, action_args: str,
                outcome: str, detail: str = "") -> None:
    ACTIONS_LOG.parent.mkdir(parents=True, exist_ok=True)
    with ACTIONS_LOG.open("a", encoding="utf-8") as f:
        f.write(json.dumps({
            "ts": _now(),
            "persona": persona,
            "action_key": action_key,
            "action_args": action_args[:400],
            "outcome": outcome,
            "detail": detail[:400],
        }, ensure_ascii=False) + "\n")


def execute_low_risk(persona: str, action_key: str, action_args: str) -> tuple[bool, str]:
    """Run the action. Returns (ok, outcome_detail)."""
    if action_key not in ALLOW_AUTO:
        return False, f"action_key not in allowlist: {action_key}"
    args = (action_args or "").strip()
    if not args or args.lower() in ("none", "n/a"):
        return False, "no action_args"

    try:
        if action_key == "memorize":
            if not MEMORY_DB.exists():
                return False, "memory.db missing"
            import sqlite3
            import uuid as _uuid
            conn = sqlite3.connect(MEMORY_DB)
            tid = _uuid.uuid4().hex
            now_iso = _dt.datetime.now().isoformat()
            try:
                conn.execute(
                    "INSERT INTO memories (id, content, type, tags, importance, embedding, "
                    "createdAt, lastAccessedAt, accessCount) "
                    "VALUES (?, ?, 'fact', 'autonomy', 3, '', ?, ?, 0)",
                    (tid, args[:600], now_iso, now_iso),
                )
                conn.commit()
            finally:
                conn.close()
            return True, f"memory id={tid[:8]}"

        if action_key == "corpus_add":
            if len(args) < 5 or len(args) > 400:
                return False, "args length out of range (5..400)"
            entry = {
                "source": "autonomy",
                "text": args,
                "tone": "auto",
                "notes": f"by:{persona} via autonomy",
                "ts": _now(),
            }
            CORPUS.parent.mkdir(parents=True, exist_ok=True)
            with CORPUS.open("a", encoding="utf-8") as f:
                f.write(json.dumps(entry, ensure_ascii=False) + "\n")
            return True, "corpus +1"

        if action_key == "archive_prune":
            if not ARCHIVE.exists():
                return True, "no archive to prune"
            cutoff = _dt.datetime.now() - _dt.timedelta(days=30)
            gzipped = 0
            import gzip
            for f in ARCHIVE.glob("*.draft"):
                try:
                    mtime = _dt.datetime.fromtimestamp(f.stat().st_mtime)
                    if mtime >= cutoff:
                        continue
                    with f.open("rb") as src, gzip.open(f.with_suffix(".draft.gz"), "wb") as dst:
                        dst.writelines(src)
                    f.unlink()
                    gzipped += 1
                except Exception:
                    pass
            return True, f"gzipped {gzipped}"

        if action_key == "log_trim":
            # Trim watch.log to last 1000 lines
            for log_path in (JARVIS / "watch.log", LOG):
                if not log_path.exists():
                    continue
                lines = log_path.read_text(encoding="utf-8", errors="replace").splitlines()
                if len(lines) > 1200:
                    log_path.write_text("\n".join(lines[-1000:]) + "\n", encoding="utf-8")
            return True, "trimmed logs"

        if action_key == "note":
            PENDING_THOUGHTS.mkdir(parents=True, exist_ok=True)
            ts = _now().replace(":", "-")
            p = PENDING_THOUGHTS / f"{ts}.{persona}.note.txt"
            p.write_text(args, encoding="utf-8")
            return True, f"note → {p.name}"

    except Exception as e:
        return False, f"exception: {e}"
    return False, "no handler"


def request_permission(persona: str, parsed: dict) -> Path:
    """Write a permission request file for master review."""
    PERMISSION_REQUESTS.mkdir(parents=True, exist_ok=True)
    ts = _now().replace(":", "-")
    p = PERMISSION_REQUESTS / f"{ts}.{persona}.{parsed.get('action_key', 'unknown')}.txt"
    body = (
        f"# permission request · {persona} · {_now()}\n"
        f"type: {parsed.get('type', '?')}\n"
        f"risk: {parsed.get('risk', '?')}\n"
        f"confidence: {parsed.get('confidence', '?')}\n"
        f"action_key: {parsed.get('action_key', '?')}\n\n"
        f"summary:\n{parsed.get('summary', '')}\n\n"
        f"detail:\n{parsed.get('detail', '')}\n\n"
        f"action_args:\n{parsed.get('action_args', '')}\n\n"
        f"action_for_master (legacy field):\n{parsed.get('action_for_master', 'none')}\n"
    )
    p.write_text(body, encoding="utf-8")
    return p


def _save_thought(persona: str, raw: str, max_actions: int) -> dict:
    """Persist thought + decide whether to auto-execute, request permission, or refuse."""
    parsed = _parse_thought(raw)
    risk = parsed.get("risk", "medium").lower()
    action_key = parsed.get("action_key", "none").strip()
    action_args = parsed.get("action_args", "none").strip()

    entry = {
        "ts": _now(),
        "persona": persona,
        "thought_type": parsed.get("type", "raw"),
        "summary": parsed.get("summary", raw[:160]),
        "detail": parsed.get("detail", ""),
        "action_key": action_key,
        "action_args": action_args,
        "risk": risk,
        "confidence": parsed.get("confidence", ""),
        "raw": raw[:2000],
    }

    # Safety overrides: hard NEVER list pre-empts whatever risk the persona claimed
    if action_key in NEVER_AUTO:
        entry["risk"] = "high"
        entry["safety_override"] = True
        risk = "high"

    # Decide branch
    outcome = "none"
    if action_key in ("none", "", "n/a"):
        outcome = "no_action"
    elif risk == "high":
        outcome = "refused"
        _log_action(persona, action_key, action_args, "refused",
                    detail=f"high-risk or NEVER_AUTO: {action_key}")
    elif risk == "low" and action_key in ALLOW_AUTO:
        if _actions_in_last_hour() >= max_actions:
            outcome = "rate_limited"
            _log_action(persona, action_key, action_args, "rate_limited", "")
        else:
            ok, detail = execute_low_risk(persona, action_key, action_args)
            outcome = "executed" if ok else "execute_failed"
            _log_action(persona, action_key, action_args, outcome, detail)
    else:
        # medium, or low-but-outside-allowlist → permission request
        p = request_permission(persona, parsed)
        outcome = f"permission_requested → {p.name}"
        _log_action(persona, action_key, action_args, "permission_requested", p.name)

    entry["outcome"] = outcome
    LOG.parent.mkdir(parents=True, exist_ok=True)
    with LOG.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return entry


def cycle_once(persona_mode: str, cycle: int, dry_run: bool) -> dict | None:
    snapshot = _context_snapshot()
    recent = _recent_thoughts(5)
    chosen = _pick_persona(persona_mode, cycle)
    prompt_template = PROMPT_JARVIS if chosen == "jarvis" else PROMPT_RAPHAEL
    prompt = prompt_template.format(
        cycle=cycle,
        context=_format_context(snapshot),
        recent_n=len(recent),
        recent_thoughts=_format_recent(recent),
    )

    print(f"[autonomy] cycle {cycle} · persona={chosen} · "
          f"{'DRY' if dry_run else 'live'}")

    if dry_run:
        entry = {
            "ts": _now(),
            "persona": chosen,
            "thought_type": "dry-run",
            "summary": "(dry run — no Claude call)",
        }
        LOG.parent.mkdir(parents=True, exist_ok=True)
        with LOG.open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
        return entry

    sys.path.insert(0, str(ROOT / "scripts"))
    from agent import Agent  # noqa: E402
    agent = Agent(persona=chosen, model="claude-haiku-4-5-20251001")
    raw = agent.send(prompt, stream=False)
    entry = _save_thought(chosen, raw, max_actions=globals().get("_MAX_ACTIONS", 6))
    label = f"[{entry.get('risk', '?')}/{entry.get('outcome', '?')}]"
    print(f"  → {entry['thought_type']} {label}: {entry['summary'][:80]}")

    # Optional voice announcement for actionable proposals
    if globals().get("_ANNOUNCE", False):
        _maybe_announce(entry, chosen,
                         min_conf=globals().get("_ANNOUNCE_MIN_CONF", 0.6))
    return entry


def _maybe_announce(entry: dict, persona: str, min_conf: float) -> None:
    """Speak a proposal aloud if it's actionable and confident enough."""
    if entry.get("thought_type") not in ("proposal", "alert"):
        return
    if entry.get("outcome") in ("refused", "rate_limited"):
        return
    # Parse confidence (string or number)
    raw_conf = entry.get("confidence", "0")
    try:
        conf = float(str(raw_conf).strip())
    except Exception:
        conf = 0.0
    if conf < min_conf:
        return
    summary = (entry.get("summary") or "").strip()
    if not summary:
        return
    intro = ("《告》 マスター。提案がございます。"
             if persona == "raphael"
             else "Sir, a proposal.")
    text = f"{intro} {summary}"
    try:
        import importlib.util
        spec = importlib.util.spec_from_file_location("voice_io",
                                                      ROOT / "scripts" / "voice_io.py")
        voice_io = importlib.util.module_from_spec(spec)  # type: ignore
        spec.loader.exec_module(voice_io)  # type: ignore[union-attr]
        voice_io.speak(text, persona=persona)
        print(f"    [announce] spoken via voice_io")
    except Exception as e:
        print(f"    [announce] failed: {e}", file=sys.stderr)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--interval", type=int, default=900,
                    help="Seconds between cycles (default 900 = 15 min)")
    ap.add_argument("--once", action="store_true")
    ap.add_argument("--persona", default="alternate",
                    choices=("raphael", "jarvis", "alternate"))
    ap.add_argument("--rate-per-hour", type=int, default=4,
                    help="Maximum thoughts per rolling hour (default 4)")
    ap.add_argument("--max-actions-per-hour", type=int, default=6,
                    help="Maximum auto-executed actions per rolling hour (default 6)")
    ap.add_argument("--announce", action="store_true",
                    help="Speak actionable proposals via voice_io after writing them")
    ap.add_argument("--announce-min-confidence", type=float, default=0.6,
                    help="Only announce if persona's confidence >= this (default 0.6)")
    ap.add_argument("--quiet-from", type=int, default=22,
                    help="Skip cycles starting at this hour (24h, default 22)")
    ap.add_argument("--quiet-to", type=int, default=7,
                    help="Resume cycles at this hour (24h, default 7)")
    ap.add_argument("--no-quiet-hours", action="store_true",
                    help="Disable quiet hours entirely")
    ap.add_argument("--dry-run", action="store_true",
                    help="Log dry-run cycles without calling Claude")
    args = ap.parse_args()

    def _sigterm(_a, _b):
        print("\n[autonomy] received SIGTERM, exiting")
        sys.exit(0)
    signal.signal(signal.SIGTERM, _sigterm)

    global _MAX_ACTIONS, _ANNOUNCE, _ANNOUNCE_MIN_CONF
    _MAX_ACTIONS = args.max_actions_per_hour
    _ANNOUNCE = args.announce
    _ANNOUNCE_MIN_CONF = args.announce_min_confidence

    cycle = 0
    while True:
        if STOP.exists():
            print("[autonomy] STOP file present — exiting")
            return 0
        in_quiet = (not args.no_quiet_hours
                    and _in_quiet_hours(args.quiet_from, args.quiet_to))
        if in_quiet:
            print(f"[autonomy] quiet hours ({args.quiet_from:02d}-{args.quiet_to:02d}) "
                  f"· skipping cycle")
        elif _rate_limited(args.rate_per_hour):
            print(f"[autonomy] rate-limited ({args.rate_per_hour}/h reached) · skipping")
        else:
            cycle += 1
            try:
                cycle_once(args.persona, cycle, args.dry_run)
            except Exception as e:
                print(f"[autonomy] cycle failed: {e}", file=sys.stderr)
        if args.once:
            return 0
        try:
            time.sleep(args.interval)
        except KeyboardInterrupt:
            print("\n[autonomy] interrupted")
            return 0


def _in_quiet_hours(quiet_from: int, quiet_to: int) -> bool:
    """Return True if current hour falls inside the quiet window.

    Handles wrap-around (e.g. 22 → 7 means 22:00 to 06:59 the next day).
    """
    h = _dt.datetime.now().hour
    if quiet_from == quiet_to:
        return False
    if quiet_from < quiet_to:
        return quiet_from <= h < quiet_to
    # wrap-around: e.g. 22..7 means [22, 23] ∪ [0, 6]
    return h >= quiet_from or h < quiet_to


if __name__ == "__main__":
    sys.exit(main())
