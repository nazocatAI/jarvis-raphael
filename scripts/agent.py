#!/usr/bin/env python3
"""
agent.py — Claude Code CLI wrapper for JARVIS / 智慧之王《ラファエル》.

Wraps `claude -p` so we get Claude as the brain using the Max plan
(no extra API billing). Each persona is just a different system prompt.

Features:
- Streaming output (low perceived latency)
- Per-persona persistent session (--resume on subsequent calls)
- Fast / default / ultimate model tiers

Usage:
    python agent.py raphael               # default chat
    python agent.py jarvis --fast         # Haiku for speed
    python agent.py raphael --ultimate    # Opus 4.7 for deep work
    python agent.py raphael --new         # reset session
"""
import subprocess, os, json, uuid, sys, sqlite3, datetime, time
from pathlib import Path

ROOT      = Path(__file__).resolve().parent.parent
PROMPTS   = ROOT / "prompts" / "system"
SESSIONS  = ROOT / ".jarvis" / "sessions"
MEMORY_DB = ROOT / ".jarvis" / "memory.db"
TRAINING_CANDIDATES = ROOT / ".jarvis" / "training_candidates.jsonl"
LATENCY_LOG = ROOT / ".jarvis" / "agent_latency.jsonl"
SESSIONS.mkdir(parents=True, exist_ok=True)

CLAUDE_BIN = os.environ.get("CLAUDE_BIN", "claude")

# Set JARVIS_CAPTURE=0 to disable training capture entirely.
CAPTURE_ENABLED = os.environ.get("JARVIS_CAPTURE", "1") != "0"
# Set JARVIS_LATENCY=0 to disable latency logging.
LATENCY_ENABLED = os.environ.get("JARVIS_LATENCY", "1") != "0"


def _log_latency(persona: str, model: str, prompt_len: int, response_len: int,
                 wall_seconds: float, ok: bool) -> None:
    """Append one request's timing data for the metrics exporter."""
    if not LATENCY_ENABLED:
        return
    try:
        LATENCY_LOG.parent.mkdir(parents=True, exist_ok=True)
        entry = {
            "ts": datetime.datetime.now().replace(microsecond=0).isoformat(),
            "persona": persona,
            "model": model,
            "prompt_chars": prompt_len,
            "response_chars": response_len,
            "wall_seconds": round(wall_seconds, 3),
            "ok": ok,
        }
        with LATENCY_LOG.open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except Exception:
        pass  # best-effort; never block the user


def _recall_memories(query: str, limit: int = 5) -> list[str]:
    """Pull recent / topically-relevant rows from memory.db. Cheap LIKE search."""
    if not MEMORY_DB.exists():
        return []
    try:
        conn = sqlite3.connect(MEMORY_DB)
        # Score: token overlap with query words ≥ 2 chars, plus importance & recency
        words = [w for w in query.replace("、", " ").replace("。", " ").split() if len(w) >= 2]
        if not words:
            return []
        like = " OR ".join(["content LIKE ?"] * len(words))
        params = [f"%{w}%" for w in words]
        rows = conn.execute(
            f"SELECT content, importance FROM memories WHERE {like} "
            f"ORDER BY importance DESC, lastAccessedAt DESC LIMIT ?",
            (*params, limit),
        ).fetchall()
        conn.close()
        return [r[0] for r in rows if r and r[0]]
    except Exception:
        return []


def _capture_turn(persona: str, user_text: str, assistant_text: str) -> None:
    """Append a candidate (user, assistant) pair for later LoRA training."""
    if not CAPTURE_ENABLED or not user_text or not assistant_text:
        return
    if assistant_text.startswith("[agent error"):
        return
    try:
        TRAINING_CANDIDATES.parent.mkdir(parents=True, exist_ok=True)
        entry = {
            "id": f"cap-{int(datetime.datetime.now().timestamp()*1000)}",
            "persona": persona,
            "ts": datetime.datetime.now().replace(microsecond=0).isoformat(),
            "approved": False,
            "messages": [
                {"role": "user", "content": user_text},
                {"role": "assistant", "content": assistant_text},
            ],
        }
        with TRAINING_CANDIDATES.open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except Exception:
        pass  # capture is best-effort; never block the user reply

MODELS = {
    "fast":     "claude-haiku-4-5-20251001",   # quick chat, 3x faster than sonnet
    "default":  "claude-sonnet-4-6",            # balanced
    "ultimate": "claude-opus-4-7",              # deep analysis
}


class Agent:
    def __init__(self, persona: str = "raphael", model: str = MODELS["default"],
                 new_session: bool = False):
        prompt_file = PROMPTS / f"{persona}.md"
        if not prompt_file.exists():
            raise FileNotFoundError(f"Persona '{persona}' not found: {prompt_file}")
        self.persona      = persona
        self.system_text  = prompt_file.read_text()
        self.model        = model
        self.sess_file    = SESSIONS / f"{persona}.uuid"
        self.is_first     = new_session or not self.sess_file.exists()
        if self.is_first:
            self.session_id = str(uuid.uuid4())
            self.sess_file.write_text(self.session_id)
        else:
            self.session_id = self.sess_file.read_text().strip()

    def _rotate_session(self):
        """Generate fresh UUID — used when previous session is locked."""
        self.session_id = str(uuid.uuid4())
        self.sess_file.write_text(self.session_id)
        self.is_first = True

    def send(self, user_text: str, stream: bool = True, _retry: bool = False,
             use_memory: bool = False, on_chunk=None) -> str:
        """One turn. Returns text. Streams to stdout if stream=True.

        use_memory=True で memory.db から関連記憶を引いて先頭に注入。
        on_chunk(text: str): callback invoked for each streamed text delta.
        Use this for low-latency TTS — speak each sentence as it arrives.
        """
        if self.is_first:
            session_flag = ["--session-id", self.session_id]
        else:
            session_flag = ["--resume", self.session_id]

        # Optional memory recall injection
        actual_text = user_text
        if use_memory:
            recalled = _recall_memories(user_text, limit=5)
            if recalled:
                mem_block = "■ 関連記憶（memory.db より）:\n" + "\n".join(
                    f"   - {m}" for m in recalled
                )
                actual_text = f"{mem_block}\n\n■ マスター発言:\n{user_text}"

        cmd = [
            CLAUDE_BIN, "-p", actual_text,
            "--append-system-prompt", self.system_text,
            "--model", self.model,
            "--output-format", "stream-json",
            "--include-partial-messages",
            "--verbose",
            *session_flag,
        ]

        # Run from /tmp to avoid project-level Claude Code hooks (agmsg etc.)
        # — those hooks load global memory, start monitors, etc., adding ~10-20s.
        t_start = time.monotonic()
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                text=True, bufsize=1, cwd="/tmp")
        chunks = []
        for line in proc.stdout:
            line = line.strip()
            if not line: continue
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                continue
            if obj.get("type") == "stream_event":
                ev = obj.get("event", {})
                if ev.get("type") == "content_block_delta":
                    delta = ev.get("delta", {})
                    if delta.get("type") == "text_delta":
                        t = delta.get("text", "")
                        chunks.append(t)
                        if stream:
                            print(t, end="", flush=True)
                        if on_chunk:
                            try: on_chunk(t)
                            except Exception: pass
            elif obj.get("type") == "result":
                if not chunks:
                    result_text = obj.get("result", "")
                    chunks.append(result_text)
                    if stream:
                        print(result_text, end="", flush=True)
                    if on_chunk:
                        try: on_chunk(result_text)
                        except Exception: pass
        proc.wait()
        if proc.returncode != 0:
            err_str = (proc.stderr.read() if proc.stderr else "").strip()
            # Auto-recover from locked / invalid session
            if not _retry and (
                "already in use" in err_str
                or "Invalid session ID" in err_str
                or "not found" in err_str.lower()
            ):
                sys.stderr.write(f"[agent] session reset ({self.session_id[:8]}… locked)\n")
                self._rotate_session()
                return self.send(user_text, stream=stream, _retry=True,
                                  use_memory=use_memory)
            if not chunks:
                return f"[agent error: {err_str}]"
        self.is_first = False
        if stream: print()
        reply = "".join(chunks)
        _capture_turn(self.persona, user_text, reply)
        _log_latency(
            persona=self.persona,
            model=self.model,
            prompt_len=len(user_text),
            response_len=len(reply),
            wall_seconds=time.monotonic() - t_start,
            ok=not reply.startswith("[agent error"),
        )
        return reply


def main():
    args = sys.argv[1:]
    persona = "raphael"
    model = MODELS["default"]
    new = False
    use_memory = False
    once_msg = None

    i = 0
    while i < len(args):
        a = args[i]
        if a in ("raphael", "jarvis"):
            persona = a
        elif a == "--new":
            new = True
        elif a == "--fast":
            model = MODELS["fast"]
        elif a == "--ultimate":
            model = MODELS["ultimate"]
        elif a == "--memory":
            use_memory = True
        elif a == "--no-capture":
            os.environ["JARVIS_CAPTURE"] = "0"
            global CAPTURE_ENABLED
            CAPTURE_ENABLED = False
        elif a == "--model" and i + 1 < len(args):
            model = args[i+1]; i += 1
        elif a in ("-m", "--message") and i + 1 < len(args):
            once_msg = args[i+1]; i += 1
        else:
            once_msg = (once_msg + " " + a) if once_msg else a
        i += 1

    agent = Agent(persona=persona, model=model, new_session=new)
    tier = next((k for k, v in MODELS.items() if v == model), model)
    flags = []
    if use_memory: flags.append("memory")
    if not CAPTURE_ENABLED: flags.append("no-capture")
    flag_str = (" · " + ",".join(flags)) if flags else ""
    sys.stderr.write(f"[agent] {persona} · {tier} · {'new' if new else 'resume'}{flag_str}\n")
    sys.stderr.flush()

    if once_msg:
        # One-shot mode: print response and exit
        agent.send(once_msg, stream=True, use_memory=use_memory)
        return

    # Interactive REPL
    try:
        while True:
            sys.stderr.write(f"\n\033[2m({persona})>\033[0m ")
            sys.stderr.flush()
            line = input("").strip()
            if not line: continue
            if line in ("/q", "/quit", "/exit"): break
            agent.send(line, stream=True, use_memory=use_memory)
    except (EOFError, KeyboardInterrupt):
        sys.stderr.write("\n[agent] bye\n")


if __name__ == "__main__":
    main()
