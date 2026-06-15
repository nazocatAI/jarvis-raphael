# Known Limitations

What the second-self system can NOT do, and why.

---

## No automated sending — by design

The system has zero code paths that send a draft to an external channel without master's explicit copy-and-paste (or click in the Next.js UI followed by manual sending). This is the foundational safety property; it is not a bug.

If you want auto-send, you would need to add your own integration on top — and own the resulting risk.

---

## Voice quality depends on local TTS

- AivisSpeech and VOICEVOX must be running locally (`localhost:10101` or `:50021`).
- Without either, falls back to macOS `say` with Kyoko — recognizable but flat.
- Cloud TTS (ElevenLabs etc.) intentionally not integrated — keeps cost zero.

---

## Persona corpus is small at launch

Out of the box, the corpus is seeded with ~10 master-voice samples (this session + JARVIS-1 training set). Quality of master-voice drafts is **noticeably degraded below 50 entries**. Grow it with:

```bash
persona corpus add ...
persona corpus seed-dir ~/notes --source note
persona harvest --limit 200
```

---

## Memory recall is keyword-based

`--memory` flag does a SQL `LIKE` match over the master's recent words. There is no embedding search yet. This catches obvious references but misses paraphrases. A future revision should add embeddings (e.g., via the existing `openai` SDK present in projects/jarvis).

---

## FlashMoE local model is CPU-only on Mac

The current calibrate scripts use `-ngl 0` (no Metal GPU layers) because Q2_K_M 30B at full GPU offload exceeds an M1's 8GB unified memory budget. Calibration on CPU takes ~5-15 min per 128-token prompt. Inference at chat speed is therefore best-effort.

A future revision should benchmark `-ngl 20` and pick the best speed/RAM trade-off.

---

## claude-mem harvest depends on a local SQLite DB

`persona harvest` looks for the claude-mem store in several known paths. If the MCP plugin uses a different storage format (in-process state, network-only), the harvester returns "DB not found." This is OK — manual `corpus add` always works.

---

## Watch loop is single-process

`persona watch` is one Python process polling a single inbox dir. If you POST 100 drafts per second to the HTTP inbox, the watch loop will lag (each draft costs one `claude -p` invocation, ~5-15s). For higher throughput, run multiple watcher processes with mutually exclusive prefix filters — but this is not built in.

---

## Privacy filter is regex-based

`persona privacy scan` catches known secret formats (AWS, Anthropic, OpenAI, GitHub, Stripe, JWT, JP phone, basic CC via Luhn). It will MISS:

- Custom-format API keys
- Free-form sensitive content ("my password is hunter2")
- Encoded secrets (base64, hex variants)

It is a **second line of defense**, not the only one. Master's review remains the primary safeguard.

---

## Models hardcoded to specific Claude IDs

`agent.py` MODELS dict references:

- `claude-haiku-4-5-20251001`
- `claude-sonnet-4-6`
- `claude-opus-4-7`

When Anthropic deprecates these, the dict needs updating. There's no auto-discovery.

Also: **1M-context models intentionally forbidden** by the master's CLAUDE.md (`claude-opus-4-5-20251101` etc.) — see prompts/system/raphael.md禁則事項.

---

## Next.js page assumes Next 16 / React 19

`projects/jarvis/AGENTS.md` warns that this version "has breaking changes from the Next.js you know." The `/persona-pending` page uses standard hooks (`useState`, `useEffect`) which work, but if you upgrade Next further, retest.

---

## Backup destination assumed mounted

`/Volumes/2` must be mounted for backups. If unmounted:

- `persona backup` fails fast with rsync error.
- `persona status` shows `(/Volumes/2 not mounted)`.
- launchd watch agent keeps running fine (does not depend on /Volumes/2).

---

## Not (yet) covered

- LINE Notify webhook ingestion
- Slack RTM listener (use HTTP webhook → inbox-http instead)
- Discord bridge (the upstream MCP plugin is the recommended path)
- Email IMAP poller (Gmail MCP covers Gmail; other IMAP would need custom)
- Multi-master / multi-tenant isolation
- An end-to-end integration test that actually spends Claude tokens
