# JARVIS Second-Self — Architecture (v2.10)

## Layer diagram

```
                ╔══════════════════════════════════════════════════╗
                ║              External Channels                   ║
                ║   Discord · X · Gmail · LINE · Slack · iMessage  ║
                ║   Instagram DM · Facebook Messenger · Webhooks   ║
                ╚════════════════╤═════════════════════════════════╝
                                 │
                       (1) message arrives
                                 │
            ┌────────────────────┴───────────────────────────┐
            │                                                │
            ▼                                                ▼
  ┌────────────────────┐                       ┌──────────────────────┐
  │  Direct CLI input  │                       │  inbox-http (7788)   │
  │  persona discord   │                       │  POST /draft         │
  │  persona x reply…  │                       │  (Slack webhook,     │
  │                    │                       │   IFTTT, Bot, ...)   │
  └────────┬───────────┘                       └──────────┬───────────┘
           │                                              │
           │                                              ▼
           │                                  ┌────────────────────────┐
           │                                  │ .jarvis/watch_inbox/   │
           │                                  │   <ts>-<ch>-<who>.in   │
           │                                  └──────────┬─────────────┘
           │                                             │
           │                       (2) watch_loop polls (10s default)
           │                                             │
           ▼                                             ▼
  ┌────────────────────────────────────────────────────────────┐
  │                       agent.py                             │
  │  Loads prompts/system/raphael.md (or jarvis.md) v2,        │
  │  optionally injects:                                       │
  │    - persona_corpus.jsonl  (matching source first)         │
  │    - memory.db related rows (--memory flag)                │
  │  Then `claude -p` subprocess (Sonnet 4.6 default).         │
  └────────────────────────────┬───────────────────────────────┘
                               │
                  (3) draft generated
                               │
        ┌──────────────────────┼──────────────────────┐
        │                      │                      │
        ▼                      ▼                      ▼
  stdout (CLI)         .jarvis/pending/         training_candidates.jsonl
  (immediate use)        <id>.draft             (auto-captured for LoRA)
                               │
                  (4) human approval
                               │
        ┌──────────────────────┼──────────────────────┐
        │                      │                      │
        ▼                      ▼                      ▼
   pending-tui           Next.js UI              programmatic
   (terminal)            /persona-pending         /api/persona-pending
        │                      │                      │
        └──────────────────────┴──────────────────────┘
                               │
                  (5) approve / edit / reject
                               │
                               ▼
                  ┌─────────────────────────┐
                  │ .jarvis/pending_archive │
                  │  <ts>.{approved|        │
                  │       rejected}.<id>    │
                  └─────────────────────────┘
                               │
                  (6) manual send (master copies & sends)
                               │
                               ▼
                  ┌─────────────────────────┐
                  │  External channel       │
                  │  (no automated send)    │
                  └─────────────────────────┘
```

## Components

| Layer | Path | Purpose |
|---|---|---|
| Personas | `prompts/system/{raphael,jarvis}.md` | Identity + protocol definitions |
| Agent wrapper | `scripts/agent.py` | claude -p subprocess + memory recall + capture + **latency log** |
| Voice I/O | `scripts/voice_io.py` | TTS (AivisSpeech/VOICEVOX) + STT (Whisper) |
| Wake router | `scripts/wake_router.py` | Wake-word → persona switch |
| Channel skills | `scripts/skills/{discord,x,gmail,channel}_persona.py` | Draft generators |
| Long-form composers | `scripts/skills/compose_{email,blog,letter,presentation,announcement,bio}.py` | Multi-paragraph drafts |
| X thread | `scripts/skills/x_thread.py` | Multi-tweet thread composer |
| Corpus helpers | `scripts/skills/persona_{corpus,seed,harvest,session_harvest,corpus_score,corpus_dedupe}.py` | Style sample management + quality scoring + dedupe |
| Watch / inbox | `scripts/skills/{watch_loop,inbox_http}.py` | Autonomous pipeline |
| Review | `scripts/skills/persona_pending_tui.py` (`--voice` for STT) + Next.js page | Approval UX |
| Capture | `scripts/skills/training_capture.py` | Real-conversation LoRA pipeline |
| Feedback | `scripts/skills/persona_feedback.py` | Quality verdicts (good/bad/neutral) → `.jarvis/feedback.jsonl` |
| Privacy | `scripts/skills/privacy_filter.py` | Secret / PII scanner wired into watch_loop |
| Daemon | `scripts/launchagent/ai.jarvis.{watch,backup}.plist` | Mac boot persistence (watcher + 12h backup) |
| Backup / Export | `scripts/skills/persona_{backup,export,import}.py` → /Volumes/2 | rsync + .tar.gz with SHA-256 manifest |
| Observability | `scripts/skills/persona_{metrics,dashboard,agent_stats,daily,digest,timeline,quick}.py` | Prometheus + terminal dashboard + drill-down |
| Operations | `scripts/skills/persona_{doctor,test,smoke,log,prune_archive,uninstall,init,quickstart,shell,changelog,pitch,demo}.py` | Lifecycle + diagnostics + REPL |
| Local model | `/Users/sou/flashmoe/` (separate repo) | 20B MoE for future offload |

## Data flow invariants

1. **Send-free draft pipeline** — there is no code path that sends to an external channel without explicit user action. The Next.js `/api/persona-pending` POST handler explicitly only moves files between `pending/` and `pending_archive/`, never to channel APIs.

2. **All persona output traces to a corpus** — the master-voice prompt always injects samples from `persona_corpus.jsonl`. If empty, drafts fall back to generic Raphael/JARVIS voice (degraded quality but still safe).

3. **Memory recall is read-only** — `--memory` flag pulls from `memory.db` but never writes. Writes happen only through explicit `《記憶保存》` calls in Raphael's response.

4. **Training capture defaults on, opt-out per-turn** — every `Agent.send()` appends to `training_candidates.jsonl`. The `--no-capture` flag (or `JARVIS_CAPTURE=0`) disables for the duration of a process.

5. **Kill switch is universal** — touching `.jarvis/STOP` halts:
   - watch_loop (checks every cycle)
   - launchd agent (PathState rule)
   - inbox-http (manually via /shutdown)

## Failure modes & recovery

| Failure | Recovery |
|---|---|
| `claude` CLI not in PATH | `persona doctor` reports red; install Claude Code |
| Persona prompt file deleted | `persona init` re-checks; restore from /Volumes/2 backup |
| memory.db corrupted | `persona init` recreates skeleton schema; restore from /Volumes/2 |
| watch_loop crashed | launchd auto-restarts (ThrottleInterval 300s) |
| Draft generated with sensitive content | Master rejects in TUI; archives to `pending_archive/` |
| /Volumes/2 not mounted | Backup fails gracefully; status warns |
| Calibration server hangs | `pkill llama-server`; rerun `calibrate_v2.sh` |

## Security posture

- **No external send pathway** by design. The only way a draft reaches the world is master copying it.
- **inbox-http** binds 127.0.0.1 by default. Set `JARVIS_INBOX_TOKEN` env to require bearer.
- **Privacy filter** (`persona privacy`) scans drafts, corpus, and pending for AWS / Anthropic / OpenAI / GitHub / Stripe / JWT / phone / CC patterns. Wired into watch_loop so flagged drafts ship with a `⚠️ PRIVACY-BLOCK` header.
- **No secrets in code or corpus**.
- **Claude session UUIDs** kept in `.jarvis/sessions/`. Rotate by `--new` flag.
- **Discord MCP bot token** stays in the upstream plugin's `.env`; we never read it from the persona layer.

## Observability surface (v2.x)

- `persona metrics` — Prometheus text format (HTTP /metrics or textfile collector)
- `persona dashboard --watch` — ASCII bar charts updated in place
- `persona agent-stats` — latency drill-down per persona / model
- `persona daily` / `persona digest` — recap reports (day / week)
- `persona quick` — one-shot overview combining dashboard + timeline + corpus health
- `agent.py` writes `.jarvis/agent_latency.jsonl` with per-request timing (suppress with `JARVIS_LATENCY=0`)

## Portability

- `persona export` produces a single `.tar.gz` with `export-manifest.json` (file list + SHA-256 each).
- `persona import --verify-only` validates a bundle without writing.
- `persona import` extracts to a fresh location after verifying every file hash.
- Excludes `node_modules`, `.next`, `.git`, session UUIDs, in-flight pending state.

## Versioning

`VERSION` file holds semver. `CHANGELOG.md` tracks every iteration.
