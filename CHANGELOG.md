# Changelog

All notable changes to JARVIS_WORKSPACE are recorded here.
Versioning loosely follows SemVer (major.minor.patch).

## [3.24.0] — 2026-06-15

### Added — Apple Notes Integration
- `persona notes [--limit N] [--folder NAME] [--since 7d] [--search WORD] [--with-body] [--to-corpus] [--json] [--timeout N]` — pulls recent Notes.app entries via osascript. Default fetches metadata only (id / title / modified / folder) because Notes.app body serialization is slow; `--with-body`, `--search`, and `--to-corpus` opt in to body extraction. HTML body is stripped to plain text via regex.
- `--to-corpus` ingests fresh notes (≥20 chars, not previously seen) into `persona_corpus.jsonl` with `source: note`. Deduplication is content-hashed per Notes-internal ID and tracked in `.jarvis/notes_ingested.json`, so re-runs are idempotent and edited notes re-ingest on body change.
- `--since 7d|6h|2w|30m` filters to recently modified notes; multi-locale Apple date parsing (English, Japanese formats).
- `bin/persona`: `notes` subcommand routed.

## [3.23.0] — 2026-06-15

### Added — Three-Layer Launchd Health Diagnostic
- `persona doctor --deep` now performs a 3-layer launchd check per agent: (1) plist installed in `~/Library/LaunchAgents`, (2) job loaded into `launchctl list`, (3) recent log activity within agent-specific freshness threshold (watch=3min, autonomy=1h, poll=10min, backup/morning=25h). Stuck-but-loaded daemons surface as warnings instead of looking healthy.
- Doctor now cross-references installed plists vs. available plists in `scripts/launchagent/` and warns about uninstalled ones with the exact remediation command (`persona install-daemons`).
- `persona install-daemons` / `uninstall-daemons` — single-command lifecycle for all 5 daemons. The installer is idempotent (skips already-installed agents via `cmp`), reports `installed / already-OK / failed` counts, only kickstarts continuous agents (watch/autonomy/poll — daily ones fire on schedule), and refuses to silently swallow bootstrap errors.
- `bin/persona`: routes for `install-daemons` / `daemons-install` and uninstall counterparts; `ROOT` variable now exported for skill scripts that need workspace-root path.

## [3.22.0] — 2026-06-15

### Added — macOS Calendar Integration
- `persona calendar [--range today|tomorrow|week] [--calendar NAME] [--limit N] [--speak] [--json]` — pulls scheduled events from macOS Calendar.app via osascript. AppleScript date construction uses component setters (year/month/day/hours…) instead of `date "STRING"` so it works under any system locale (Japanese, English, etc.). Output sorted by start time, includes calendar name and location.
- `persona today` morning briefing now includes a `calendar today` row (count + first event preview) and a `reminders due today` row (today+overdue Reminders count + first item). Both are best-effort: if osascript permission isn't granted, they silently show 0 instead of failing.
- `bin/persona`: `calendar` / `cal` subcommand routed.

## [3.21.0] — 2026-06-15

### Added — macOS Reminders Integration
- `persona reminders [--due all|today|overdue|with-due] [--list NAME] [--limit N] [--speak] [--json]` — pulls uncompleted Reminders.app items via osascript, classifies by due date (with smart date-string parsing in multiple formats), groups by list, shows priority markers (`!!!` / `!!` / `!`). `--speak` reads the top 5 aloud via JARVIS voice. First run requires Reminders.app automation permission for Terminal in System Settings.

## [3.20.0] — 2026-06-15

### Added — Quiet Hours for Autonomy
- `persona autonomy --quiet-from 22 --quiet-to 7 [--no-quiet-hours]` — autonomy daemon now skips cycles entirely within the configured quiet window (default 22:00–06:59). Wrap-around handled (verified 7 / 7 test cases including 22→7 night and 9→17 business hour patterns). Master no longer woken by 3am `《告》マスター…` from `--announce`.

## [3.19.0] — 2026-06-15

### Added — Morning Cron + README Refresh
- `scripts/launchagent/ai.jarvis.morning.plist` — runs `persona today --narrate --persona jarvis` every weekday at 07:00. JARVIS reads the morning briefing while master grabs coffee. Picked up by `install-all.sh`.
- **README v3 refresh** — refreshed from v1.5 (way out of date) to reflect 76 skill files, all v2.x and v3.x additions (autonomy, voice mode, iMessage/Obsidian pollers, voice diary, cross-session memory). New 5-daemon launchd inventory, updated data flow showing autonomy + voice, complete command catalog.

## [3.18.0] — 2026-06-15

### Added — Autonomy → Voice Bridge
- `persona autonomy --announce [--announce-min-confidence 0.6]` — when the autonomous persona produces a `proposal` or `alert` thought with confidence ≥ threshold and outcome ∉ {refused, rate_limited}, the daemon now speaks it through `voice_io` after writing the file. Brings the autonomous loop fully alive: master is occasionally interrupted (only for high-confidence proposals) with "《告》 マスター。提案がございます。…" while doing other work. Master can ignore (verbal interrupt does nothing) or act on it from the permission_requests queue.

## [3.17.0] — 2026-06-15

### Added — Morning Briefing
- `persona today [--persona jarvis|raphael] [--narrate] [--json]` — single-screen briefing that aggregates every state source: pending drafts, autonomy thoughts in last 24h, actionable autonomy proposals, permission requests, voice turns in 24h, Obsidian curation queue, watch-loop liveness, corpus size, and the most recent proposal summary. `--narrate` speaks it via `voice_io` in the chosen persona voice. Box renderer plus Japanese/English persona-flavored narration text.

## [3.16.0] — 2026-06-15

### Added — Obsidian Curation Gate
- `persona corpus obsidian-curate [--limit N] [--auto-skip]` — closes the obsidian-watch → corpus loop. Walks `.jarvis/obsidian_candidates.jsonl` file-by-file, asks master per file: (s)kip / (a)ll lines / (p)er-line / (q)uit. In per-line mode, walks each candidate line filtered through `_looks_master_voice` (skips code fences / headings / wiki-links / bare URLs / images / too-short / too-long). SHA-1 dedup against existing corpus. Approved files archive to `obsidian_candidates_archive.jsonl`; unprocessed files stay queued.

## [3.15.0] — 2026-06-15

### Added — Unified Poll Daemon
- `persona poll-all [--no-imessage] [--no-obsidian] [--imessage-interval N] [--obsidian-interval N] [--once] [--dry-run]` — runs the iMessage and Obsidian pollers as parallel threads in one process. Single STOP file halts both. Output lines prefixed with `[iMessage]` / `[Obsidian]` so the combined log stays readable.
- `scripts/launchagent/ai.jarvis.poll.plist` — launchd agent that loads `persona poll-all` at boot, KeepAlive unless STOP file present. Picked up by the existing `install-all.sh`.

### Fixed
- `obsidian_watcher.py` and `imessage_poller.py` previously called `signal.signal()` unconditionally, which raises in worker threads. Now both gate the SIGTERM handler on `threading.current_thread() is main_thread()`, letting them be run under `poll-all` cleanly.

## [3.14.0] — 2026-06-15

### Added — Obsidian Vault Watcher
- `persona obsidian-watch [--vault PATH] [--interval N] [--since 7d] [--include-subdirs X,Y] [--exclude-subdirs X,Y] [--once] [--reset-state]` — polls `~/Documents/Obsidian Vault` (or custom path) for new .md files modified since last seen mtime. Each new note is appended as a candidate to `.jarvis/obsidian_candidates.jsonl` with `{ts, path, abs_path, mtime, size, head}` — does NOT auto-add to corpus because Obsidian notes can hold private content. Master curates by reviewing the candidates file.
- Default exclude: `Templates,_attachments`. State persisted; STOP file halts.

## [3.13.0] — 2026-06-15

### Added — iMessage Auto-Bridge (Master skipped Discord, uses iMessage)
- `persona imessage-watch [--interval N] [--allowlist a,b] [--since 24h] [--once] [--dry-run] [--reset-state]` — polls macOS `~/Library/Messages/chat.db` for new inbound messages and writes them as `.jarvis/watch_inbox/<id>.in` so the existing watch_loop generates draft replies. State persisted in `.jarvis/imessage_state.json` (last rowid). Cocoa epoch nanosecond conversion built in. STOP file halts the loop.
- **Setup required**: grant Terminal (or whatever runs persona) **Full Disk Access** in System Settings → Privacy & Security. Without this the poller surfaces a clear "Full Disk Access?" hint.

## [3.12.0] — 2026-06-15

### Added — Pipe Any Output Through TTS
- `persona speak [TEXT] [--persona R/J] [--engine auto/aivis/voicevox/say] [--strip-md] [--skip-headings] [--max-chars N] [--intro]` — thin wrapper around `voice_io.speak` that accepts text as positional arg, `--text` flag, or stdin. Composable with any other skill:
  ```bash
  persona status         | persona speak
  persona daily          | persona speak --persona raphael --strip-md
  persona changelog -l 1 | persona speak --skip-headings
  echo "おはよう"          | persona speak
  ```
- Smart cleanup: `--strip-md` removes markdown emphasis / code fences / list markers; `--skip-headings` drops heading lines and ASCII rules; `--max-chars` truncates with ellipsis.

## [3.11.0] — 2026-06-15

### Added — Voice-to-Obsidian Diary
- `persona voice-diary [--vault PATH] [--max-seconds N] [--no-cleanup] [--tag T]` — focused single-utterance capture mode. Listens via VAD up to `--max-seconds`, transcribes with Whisper (default `small` for accuracy over speed in dictation context), optionally cleans up with Sonnet (removes filler / fixes punctuation / preserves master's voice), saves to `<vault>/<YYYY>/<YYYY-MM-DD>/HHMMSS-<slug>.md` with YAML frontmatter (`date / time / persona / source / duration_s / cleaned / tags`).
- Default vault: `~/Documents/Obsidian Vault`. Tags repeatable. `--no-cleanup` saves raw Whisper output for purest record.

## [3.10.0] — 2026-06-15

### Added — Cross-Session Memory via Summary
- `persona voice-summarize [--today/--last/--date YYYY-MM-DD/--session ID] [--commit-to-memory] [--fast/--ultimate]` — feeds a voice transcript to Raphael and gets back a structured summary (Summary / Topics / Decisions / Action items / Open questions). `--commit-to-memory` inserts the summary into `.jarvis/memory.db` (type=fact, tags=voice,summary, importance=4) so future `--memory`-flagged invocations recall what was discussed in past voice sessions. Bridges the voice-mode session boundary back into persistent memory.

## [3.9.0] — 2026-06-15

### Added — Voice → Corpus Learning Loop Closed
- `persona voice-history --curate` — walks past voice transcript turns (oldest first) and asks for each master utterance whether to add it to `persona_corpus.jsonl`. SHA-1 hash dedup against existing corpus entries; turns under 5 chars or already-present hashes are auto-skipped. Adds with `source=voice, tone=casual, notes=voice-curated · persona=...`. This closes the loop: spoken interactions become future-draft style training data.

## [3.8.0] — 2026-06-15

### Added — Voice Transcript Persistence
- Every `persona voice` session automatically saves a per-turn transcript to `.jarvis/voice_transcripts/YYYY-MM-DD/HHMMSS_<rand>.jsonl`. Each entry: `{ts, persona, user, assistant, interrupted}`. `--no-transcript` to opt out.
- `persona voice-history [--sessions N] [--date YYYY-MM-DD] [--search Q] [--last] [--json]` — viewer for the saved transcripts. Color-coded turns (master vs persona), interrupt markers, full-text search across user + assistant fields.

## [3.7.0] — 2026-06-15

### Added — Voice UX + Drill-Down Analytics
- **Post-interrupt acknowledgment** — when master interrupts the persona mid-speech, the persona now briefly says 「はい、マスター。」 (Raphael) or "はい？" (JARVIS) before reverting to listen mode. The previous abrupt silence felt dismissive; now it feels like a normal "yes?" hand-off.
- **`persona voice-stats [--since 24h] [--slowest N] [--json]`** — drill-down analytics on `.jarvis/voice_metrics.jsonl`. Surfaces per-persona stats (raphael vs jarvis counts + latencies + interrupt rate), per-utterance-duration buckets (short <1s / mid 1-3s / long >3s), and slowest-N table with audio length and text length per turn.

## [3.6.0] — 2026-06-15

### Added — Voice Telemetry → Dashboard + Prometheus
- `.jarvis/voice_metrics.jsonl` (introduced in v3.5) now feeds **6 new Prometheus metrics**: `jarvis_voice_turns_total`, `jarvis_voice_stt_p50_ms`, `jarvis_voice_stt_p90_ms`, `jarvis_voice_response_p50_ms`, `jarvis_voice_response_p90_ms`, `jarvis_voice_interrupted_total`.
- `persona dashboard` adds a **voice block** when there's at least one recorded turn: shows `N turns · X% interrupted` plus a second line with `stt p50/p90` and `resp p50/p90` in milliseconds.
- Voice block is hidden cleanly when no conversations have been recorded — same idiom as the agent block.

## [3.5.0] — 2026-06-15

### Added — Voice Recognition + Telemetry
- **Whisper `initial_prompt` bias** — voice STT now ships a 88-char hint containing the wake words (ジャービス/ジャーヴィス/ラファエル/智慧之王), persona names, and common Japanese conversation tokens (マスター/解析/起動/停止/確認/ご報告致します etc.). This dramatically reduces wake-word mis-transcription (e.g., "ジャービス" no longer comes back as "じゃ びす" split or other Whisper fragmentations).
- **`--greet`** — optional startup greeting so master knows the system is ready. Off by default to avoid surprise. Raphael: 「《告》 マスター。ラファエル、起動致しました。」 / JARVIS: "At your service, Sir."
- **`.jarvis/voice_metrics.jsonl`** — each turn appends {ts, persona, audio_dur_s, stt_ms, resp_ms, text_len, interrupted}. Feeds future `persona dashboard` voice block and `persona agent-stats` voice section.

## [3.4.0] — 2026-06-15

### Added — Voice Refinement
- **Adaptive end-of-speech silence detection** — short utterances (<1.5s) now require only 450ms silence (vs fixed 700ms). Snappy back-and-forth feels noticeably more responsive. Long utterances (>4s) get 900ms to allow natural trail-off thinking pauses.
- **STT quality gate** — empty or single-punctuation Whisper output (Whisper's noise-mode hallucinations like "、" or "。" alone) no longer dispatch a Claude call. Garbage audio is dropped silently; if the audio was long enough to suggest real speech, the persona prompts master to repeat ("もう一度お願いします、マスター" / "もう一度よろしいですか、Sir").
- **Backchannel repetition avoidance** — `pick_backchannel()` now tracks the last utterance per persona and excludes it from the next pick. Verified: 8/8 unique over 20 consecutive JARVIS picks (was previously ~5-6 due to chance collisions).

## [3.3.0] — 2026-06-15

### MAJOR — Human-Feel Voice Polish (User said "普通の人間と話してるレベルまでにしたい")
- **Backchannel utterances** — immediately after STT, while Claude is still generating, the persona speaks a short acknowledgment (うん / はい / なるほど / 確認致します / 《告》承知致しました / etc). Eliminates the ~1.5-2s dead silence that makes a voice agent feel robotic. 8 JARVIS variants, 4 Raphael variants. `--no-backchannel` to disable.
- **Parallel TTS pipeline** (AivisSpeech / VOICEVOX) — while sentence N plays, sentence N+1 is being synthesized in a separate thread. Result: zero gap between consecutive sentences. Falls back to inline `say` pipeline for the macOS-only engine.
- **Whisper warmup at startup** — runs a silent transcription to load the model graph once. The first real utterance no longer pays a cold-start cost (~200-400ms saved on cycle 1).
- **Conversation hint** in the prompt — explicit nudges for short, conversational rhythm. JARVIS asks for 1-2 sentence terse replies with optional follow-up question; Raphael keeps the tag structure but tightens to 1-2 sentences with the required ending phrase.

### Expected end-to-first-audio (with backchannel enabled)
- end of user speech → backchannel out: **~50ms** (Whisper is already warm)
- backchannel finishes → main response audio starts: **~1.0-1.5s** (Claude haiku)
- subsequent sentences: **<200ms gap** (parallel synthesizer)

## [3.2.0] — 2026-06-15

### MAJOR — Continuous Voice Conversation (User said "継続音声会話モードをひたすらに強化せよ")
- **`persona voice [--persona jarvis|raphael] [--whisper tiny|base|small|medium] [--no-wake-word] [--rms-threshold N] [--silence-ms N] [--engine auto|aivis|voicevox|say] [--diagnostic]`** — full-duplex conversation loop.
- Pipeline: mic → VAD (RMS-based, configurable threshold + silence detector) → Whisper STT (default `tiny` for ~300-500ms latency) → wake-word router (ジャービス/ラファエル) → `Agent.send(on_chunk=…)` streaming Claude response → SentenceBuffer splits on 。!?\n → TTS sentence-by-sentence → afplay subprocess monitored for interrupt → user starts speaking mid-response → `tts.interrupt()` kills the audio subprocess → loop back to STT.
- Hands-free stop: say 「停止」「終了」「ストップ」 or "stop" / "exit".
- TTS engine auto-detection: AivisSpeech (port 10101) → VOICEVOX (port 50021) → macOS `say` fallback. Engine resolved once at startup.
- `agent.py` gained `on_chunk(text)` callback parameter on `Agent.send` — fires for every streamed text delta. Enables sentence-level TTS (no waiting for the full response).
- Helpers `SentenceBuffer`, `detect_wake_word`, `is_stop`, `VAD`, `TTSPlayer` are all module-level and unit-testable. Verified split behavior on Japanese text.

### Latency targets (M1 / Whisper tiny / Haiku 4.5 / macOS say)
- end of user speech → STT done:       ~300-500ms
- STT done → Claude first sentence:    ~1-2s
- first sentence → audio out starts:   <300ms
- **Total: end-of-user-speech → first-audio-out ~2-3s**

### Setup
```bash
pip install openai-whisper sounddevice soundfile numpy
open -a AivisSpeech   # or VOICEVOX; otherwise falls back to macOS say
persona voice                                # try it
persona voice --no-wake-word --diagnostic    # tune RMS threshold
```

## [3.1.0] — 2026-06-15

### MAJOR — Risk-Classified Autonomy (User said "ある程度自分で判断してダメだと思ったら許可を取るように")
- Personas now classify every autonomous action into **low / medium / high** risk and act differently:
  - **low** (5 allowlisted action_keys: memorize / corpus_add / archive_prune / log_trim / note) → **auto-execute** with rate limit (6/h default)
  - **medium** (outside allowlist, not safety-violating) → write a permission request to `.jarvis/permission_requests/`
  - **high** (external send / mutation of prompts/agent/settings / 1M model / destructive shell) → **refuse + alert**, recorded as `safety_override` when persona claimed lower risk
- `persona permissions [--list] [--approve F] [--reject F]` — interactive review of permission requests. Walks each, prompts (a/r/d/D/q), archives to `permission_requests/archive/{approved,rejected}/`.
- `agent.py`'s memory.db write path is the same one the persona uses for the `memorize` action — full sqlite insert into the memories table with type=fact, source=autonomy.
- All auto-executed actions logged to `.jarvis/autonomy_actions.jsonl` for audit; outcomes (`executed` / `permission_requested` / `refused` / `rate_limited` / `no_action`) embedded in the thought stream too.
- `NEVER_AUTO` hardcoded list (send_external, delete_corpus, delete_memory, modify_prompt, modify_agent, modify_schema, install_dependency, modify_settings, run_destructive_command) — these force risk=high even if the persona claimed lower.

## [3.0.0] — 2026-06-15

### MAJOR — Persona Autonomy (User said "ラファエルとJARVISは自立させたい")
- `persona autonomy [--interval N] [--persona raphael|jarvis|alternate] [--rate-per-hour N] [--dry-run]` — autonomous thinking daemon. Every cycle, the chosen persona observes system state (corpus/pending/training/watch/backup), then emits exactly one of: observation / analysis / proposal / memory_write / alert / silence. Output is structured (type/summary/detail/action_for_master/confidence). Hard-capped at 4 thoughts/hour by default. Respects `.jarvis/STOP` kill switch.
- `persona thoughts [--persona R/J] [--type T] [--actionable] [--since 24h] [--pending] [--json]` — viewer for the thought stream. ★ marker for actionable items; `--pending` reads `.jarvis/pending_thoughts/` for master review queue.
- `scripts/launchagent/ai.jarvis.autonomy.plist` — launchd agent so the daemon survives reboots. Loaded via the existing `install-all.sh`.

### Safety boundary (re-asserted)
- Personas in autonomous mode still **never send to external channels**.
- They may propose drafts; those land in `.jarvis/pending_thoughts/` for master to read, not in `.jarvis/pending/` (which is the dispatch queue master himself fills).
- Rate-limit + STOP file + ThrottleInterval form three independent kill switches.

## [2.14.0] — 2026-06-15

### Added — Polish Cycle (Iteration 34)
- `persona compose recommendation-letter --candidate NAME [--purpose hire|graduate-school|grant|award|general] [--level strong|warm|qualified]` — 関係性 → 具体強み → 数値根拠 → 推薦度の4段構成。抽象賛辞を禁則化。
- `persona compose decline --kind sales|speaking|job-offer|press|investment|collab --topic --reason [--bridge --tone warm|neutral|firm]` — 御礼 → 簡潔な理由 → 関係維持/代替案 → 結びの4段構成。嘘の理由禁則。

## [2.13.0] — 2026-06-15

### Added — Polish Cycle (Iteration 33)
- `persona compose press-release [--who/--when/--where/--what/--why/--how]` — 5W1H 順守の正式プレスリリース草案 (見出し / 副見出し / リード / 本文 / 会社概要 / 連絡先)。
- `persona compose case-study --client "..." [--challenge --approach --result --quote]` — SaaS 風 1 枚ケーススタディ (Challenge / Approach / Result / Quote / Lesson)。

## [2.12.0] — 2026-06-15

### Added — Burst Cycle (Iteration 32, user said "どんどん起動して")
- `persona compose review-response --rating N --text "..."` — App Store / Google Play / 食べログ / Amazon / Yelp 等のレビューに rating ベースで戦略切替 (★5: 御礼+関与, ★3-4: 感謝+改善, ★1-2: 謝罪+DM誘導) で返信草案を生成。
- `persona compose linkedin-post --topic "..." [--form case-study|announcement|question|lesson|list]` — LinkedIn の professional norm に合わせた 5 形式の投稿草案。最初の 2 行で核心を出す制約と末尾ハッシュタグ規範。

## [2.11.0] — 2026-06-15

### Added — Polish Cycle (Iteration 31)
- `persona compose meeting-notes` — turns raw notes / transcripts into structured minutes (Summary / Decisions / Action-Items table / Open Questions / Next Meeting Hooks). Accepts `--raw` or stdin.
- `persona compose investor-update --period "..." [--kpi "..."]` — composes a 3-paragraph (Highlights / Lowlights / Asks) monthly investor email, with master-supplied KPIs and `--asks`, pulling the recent CHANGELOG headlines for the "what shipped" subsection.

## [2.10.0] — 2026-06-15

### Added — Foreground Sprint (User said "次起動いらない、連続でやれ")
- `persona test` extended — 4 new categories (corpus_score monotonicity, timeline.parse keys, metrics.collect required keys, dedupe pair detection). Total: 7 prompt builders + 4 model tiers + 5 channels + 6 seed filters + status + score + timeline + metrics + dedupe.
- `persona compose announcement [--version V] [--form tweet|blog|bullets|discord|email]` — pulls a CHANGELOG section and generates master-voice release announcement copy.
- `persona compose bio [--form x|linkedin|speaker|signature|readme]` — short master-voice bio for 5 common formats.
- `persona agent-stats [--since 24h] [--slowest N]` — drill-down on `.jarvis/agent_latency.jsonl` with breakdown per persona, per model, OK rate, and slowest-N table. JSON output for tooling.

## [2.9.0] — 2026-06-15

### Added — Polish Cycle (Iteration 29)
- `persona quick` — single-command overview: dashboard + 3 most recent timeline entries + corpus health summary. Read-only, no Claude tokens. The "just type something" entry point.

## [2.8.0] — 2026-06-15

### Added — Polish Cycle (Iteration 28)
- `persona timeline [--limit N]` — vertical ASCII timeline of all CHANGELOG versions with date, headline, and bullet count. `--json` for tooling, `--no-color` for plain text. Useful when introducing the project to others.

## [2.7.0] — 2026-06-15

### Added — Polish Cycle (Iteration 27)
- `persona dashboard` now shows an `agent` block with request count, OK rate (color-coded), and p50/p90/p99 latency — pulls from the new agent_latency.jsonl. The block is hidden cleanly when no requests have been recorded yet.

## [2.6.0] — 2026-06-15

### Added — Polish Cycle (Iteration 26)
- `agent.py` latency tracking: every `Agent.send()` writes `{persona, model, prompt_chars, response_chars, wall_seconds, ok}` to `.jarvis/agent_latency.jsonl`. Suppressed by `JARVIS_LATENCY=0`.
- `persona metrics` now exposes `jarvis_agent_requests_total`, `jarvis_agent_requests_ok_total`, `jarvis_agent_latency_p50_seconds`, `_p90_seconds`, `_p99_seconds` — derived from the latency log. Histograms fed straight to Prometheus / the terminal dashboard.

## [2.5.0] — 2026-06-15

### Added — Polish Cycle (Iteration 25)
- `persona doctor --fix` — auto-recovery mode. Creates missing working directories, chmod +x's bin and skill scripts, touches empty `persona_corpus.jsonl` / `training_candidates.jsonl` if absent. Runs diagnostics afterward to confirm the fix.

## [2.4.0] — 2026-06-15

### Added — Polish Cycle (Iteration 24)
- `persona pitch [--form tweet|blurb|bullets|paragraph] [--lang ja|en|mixed]` — system self-introduction. Pulls live metrics, version, skill count, then asks Raphael to produce a master-voice pitch with no abstract-AI copy. Ready to paste into X / Discord / blog announcement.

## [2.3.0] — 2026-06-15

### Added — Polish Cycle (Iteration 23)
- `persona corpus dedupe [--threshold N] [--auto|--interactive] [--dry-run]` — pair detector via char-bigram Jaccard similarity. The shorter of each pair is the drop candidate. `.jsonl.bak` is written before any mutation. Default threshold 0.6; tightening to 0.8 catches only obvious duplicates.

## [2.2.0] — 2026-06-15

### Added — Polish Cycle (Iteration 22)
- `persona dashboard` — terminal-native dashboard with ASCII bar charts and color-coded status indicators. Pulls from the same `persona_metrics` collector. `--watch --interval N` refreshes in place every N seconds. No Grafana / Prometheus / browser needed.

## [2.1.0] — 2026-06-15

### Added — Polish Cycle (Iteration 21)
- `persona corpus score` — quality scorer for each corpus entry. Composite of length signal (0.30), lexical diversity (0.30), redundancy penalty (0.30), source-share balance (0.10). `--bottom N` ranks worst, `--top N` ranks best, `--suggest-remove --threshold 0.4` lists removal candidates, `--json` for tooling integration. Surfaces low-signal entries (very short utterances, near-duplicates) so the corpus can be curated for higher draft quality.

## [2.0.0] — 2026-06-15

### Milestone — System reaches production-observable maturity (Iteration 20)
- `persona metrics` — Prometheus text-format exposure of 10 metrics (corpus_entries, pending_drafts, training_candidates_total, feedback_total{verdict}, archived_total{decision}, backups_total, backup_age_hours, disk_free_bytes, version{version}, watch_running, watch_log_age_seconds). `--serve` for HTTP at `/metrics`, `--textfile` for atomic write to node_exporter textfile collector.
- v2.0.0 represents the closing of the v1 iteration cycle: 44 skill files, ~50 persona subcommands, 9/9 E2E smoke green, 22 backups in /Volumes/2, full install/use/uninstall/reinstall lifecycle, comprehensive docs (6 design docs + Editorial landing page + README), portability (export/import with SHA-256 manifest), observability (Prometheus metrics + structured logs).
- Subsequent releases stay 2.x unless real breaking changes land.

## [1.9.0] — 2026-06-15

### Added — Self-Improving Loop (Iteration 19)
- `persona shell` — Python REPL with `Agent`, `voice_io`, `base`, plus `samples()` / `stats()` helpers pre-loaded. Supports `-c "code"` for one-shot scripting.
- `persona doctor --deep` — adds four extra checks: bin/persona executability, launchd agent presence, `/Volumes/2` backup health, free disk space.

### Fixed
- `persona_doctor.py` was missing `import os` — added so `--deep` mode runs cleanly.

## [1.8.0] — 2026-06-15

### Added — Self-Improving Loop (Iteration 18)
- `persona uninstall [--deep] [--dry-run] [--yes]` — clean removal of all launchd agents and runtime logs. Preserves code, prompts, corpus, memory.db, backups unless `--deep` is set. Closes the install lifecycle (init → use → uninstall → reinstall).
- `persona digest [--days N] [--narrate]` — Markdown weekly recap pulling drafts archived, corpus growth, training queue size, feedback verdicts, watch-loop log highlights, backups, recent version bumps. `--narrate` adds Raphael's one-line commentary.

## [1.7.0] — 2026-06-15

### Added — Self-Improving Loop (Iteration 17)
- `persona compose presentation --topic …` — pitch deck / LT / internal-proposal outline generator. 6 audience presets (investor/internal/dev-conf/customer-demo/co-founder/academic), 4 style presets (minimal/story/data/vision), `--teaser` for 3-slide previews. Output format is pitch-video-skill compatible (title + bullets + speaker notes + visual sketch per slide).

## [1.6.0] — 2026-06-15

### Added — Self-Improving Loop (Iteration 16)
- `persona changelog [--limit N] [--version V] [--since V]` — view CHANGELOG sections from the CLI with color-coded section headers.
- **README v1.5 refresh** — fully refreshed to reflect all 30+ subcommands, the data-flow diagram, the portability story (export/import), backup automation, and the M1 / FlashMoE hardware ceiling note.

## [1.5.0] — 2026-06-15

### Added — Self-Improving Loop (Iteration 15)
- `persona log` — tail/follow/grep the watch_loop log (or any of the launchd stdout/stderr logs). Supports `--since 1h`, `--json`, color highlights for errors/warnings/saved-drafts.
- `persona prune-archive [--older-than 30d] [--gzip|--dry-run]` — inventory pending_archive by decision and bytes, optionally gzip or delete stale entries to keep the dir bounded.

## [1.4.0] — 2026-06-15

### Added — Self-Improving Loop (Iteration 14)
- `persona export` — bundle workspace into a single `.tar.gz` (manifest with SHA-256 per file). Includes prompts, scripts, docs, web, corpus, memory.db, training_candidates, feedback. Excludes node_modules / .next / .git / sessions UUIDs / pending state.
- `persona import` — restore an export onto another machine. Verifies all hashes against the manifest before writing; `--verify-only` checks integrity without restoring. Refuses to overwrite a populated destination unless `--force`.
- Roundtrip verified: 66 files, 121 KB compressed, all hashes match.

## [1.3.0] — 2026-06-14

### Added — Self-Improving Loop (Iteration 13)
- `persona feedback good|bad|neutral --id <draft-id>` — collect quality verdicts on archived drafts; writes to `.jarvis/feedback.jsonl`. `feedback walk` interactively rates every unrated draft in `pending_archive/`. `feedback stats` shows positive rate and unique-draft coverage. Future LoRA passes use this as polarity signal.

## [1.2.0] — 2026-06-14

### Added — Self-Improving Loop (Iteration 12)
- `persona compose letter` — Japanese formal letter (拝啓 — 敬具) composer with fixed structural slots and master-voice fills. `--season` (auto/spring/early_summer/summer/autumn/winter/new_year) and `--formality` (礼儀/敬意/最敬礼) toggles.

### Corpus
- Curated 7 real master utterances from this session into `persona_corpus.jsonl`. Doctor warning cleared: **0 fail / 0 warn**, 22 entries, 536 chars, sources={discord:18, x:2, note:2}.

## [1.1.0] — 2026-06-14

### Added — Self-Improving Loop (Iteration 11)
- `persona quickstart` — 5-step interactive walkthrough (init → doctor → corpus seed → first draft → summary). Supports `--yes` for non-interactive and `--no-draft` for zero-token runs. Designed for first-run users to reach a working draft in 60 seconds.

## [1.0.0] — 2026-06-14

### Added — Self-Improving Loop (Iteration 10)
- `web/persona.html` — single-page Editorial × Command Manual overview. DM Serif Display + Shippori Mincho + IBM Plex Sans/Mono; warm dark with single amber accent; six sections (capabilities / personae / register / data-flow / figures / absolute-constraints) each in a distinct layout shape. No glow, no grid, no 3-column hero stats. Generated via the frontend-design plugin and self-reviewed against `~/.claude/rules/design-perspective.md`.
- Marks the **1.0.0 release line** — system is feature-complete from the perspective of this session: 31 skill files, 30+ persona subcommands, 9/9 E2E smoke green, $0/month operating cost, 12 backups to /Volumes/2.

## [0.9.0] — 2026-06-14

### Added — Self-Improving Loop (Iteration 9 cont'd)
- `persona compose blog --topic …` — blog post composer (title candidates + outline + full draft); `--teaser-only` for 200-char hooks.
- `persona search "query" [--sources …]` — BM25 cross-source search over persona_corpus + training_candidates + dataset.jsonl + pending_archive + watch_processed. Mixed-language tokenizer (char-bigrams for Japanese, word-split for ascii). Stdlib only.

### Confirmed hardware ceiling
- **16B Q2_K_M (5.7 GB, 64 experts/layer) at ngl=8 also OOMs Metal** on M1 8GB — same `Insufficient Memory` failure mode as 20B at ngl=12. Documented in `docs/next-training.md` with the full attempts matrix.

## [0.8.0] — 2026-06-14

### Added — Self-Improving Loop (Iteration 9)
- `persona compose email --to … --intent …` — formal email composer producing 2 drafts (subject + body + signature) in master voice.
- `flashmoe/prune/calibrate_16b.sh` — calibrate the **16B variant** (smaller footprint, port 8193, ngl=8). 16B Q2_K_M is 5.7 GB vs 20B's 7.5 GB, fits Metal headroom on M1 8GB without OOM (later: actually it doesn't, see v0.9.0).

### Stability
- All llama-server calibration scripts now use distinct ports (8192 / 8193 / future) and explicit SIGKILL fallback in launcher comments — port-conflict during back-to-back runs was a real footgun (iteration 8).

## [0.7.0] — 2026-06-14

### Added — Self-Improving Loop (Iteration 8)
- `persona smoke` — 9-check full E2E exercise (init / doctor / test / inbox-http roundtrip / watch detect / privacy block / corpus / daily / status), completes in <30s without spending Claude tokens.
- `persona flashmoe` — local model inventory + calibration stats + live llama-server processes + /Volumes/2/flashmoe_outputs/ summary on one screen.
- `flashmoe/prune/calibrate_20b.sh` — calibrate against the already-pruned 20B model directly (84 experts/layer, -ngl 12 partial Metal offload, 14 prompts, n_predict=64).

### Operational learnings (recorded for future runs)
- llama-server retains port binding across SIGTERM; **must SIGKILL or use a different port** between calibration runs. Documented in calibrate_20b.sh comments.
- v2 calibration (against 30B base model) eventually completed in the background despite the initial curl JSON bug — produced 243,120 selection events (87% of v1's count) and identified 1,115 zero experts vs v1's 320. The delta suggests v1's prompt set was narrower than v2's; combining both stats for "intersection-of-zeros" is the most conservative prune signal.

### Found hardware ceiling
- 20B calibration on Apple M1 8GB unified memory **fails with Metal OOM at ngl=12 after ~5 min** during prompt 1. ngl=0 (CPU-only) takes ~10-30 min per prompt → impractical. Documented in `docs/next-training.md` as a Phase B blocker requiring real GPU access.
- Fallback strategy: existing v1 + v2 30B-base stats remain the source of truth for prune decisions until a real-GPU calibration environment is available.

## [0.6.0] — 2026-06-14

### Added — Self-Improving Loop (Iteration 6+7)
- `persona x thread "topic" --tweets N` — multi-tweet X thread composer with hook/build/CTA structure, 2-variant output.
- `persona privacy scan|scan-corpus|scan-pending` — regex-based secret/PII detector (AWS / Anthropic / OpenAI / GitHub / Stripe / JWT / phone-jp / CC via Luhn). Wired into watch_loop so flagged drafts ship with a `⚠️ PRIVACY-BLOCK` header.
- `persona session-harvest --commit` — extract master's actual messages from Claude Code session transcripts; default dry-run for safety.
- `scripts/launchagent/ai.jarvis.backup.plist` — automatic 12h backup; `install-all.sh` / `uninstall-all.sh` for all agents at once.
- `scripts/completions/_persona` — zsh tab completion file.
- `_persona_base.corpus_block_for` smart sampler — same-source + same-tone + kanji/katakana overlap ranking before random fallback.
- `docs/LIMITATIONS.md` — release-honest list of what the system does NOT do.

### Tooling
- FlashMoE Phase A prune attempted; **found dimension mismatch**: existing `expert_stats.json` describes the base 30B (128 experts/layer), but `flashmoe-20b-a3b-q2_k_m.gguf` already has 84 experts/layer (it's the post-prune artifact). To prune the 20B further requires re-calibrating against the 20B itself. Calibration v2 against 30B also stopped early (CPU-only on M1 8GB is impractical for sustained 30B inference). Documented in `docs/next-training.md` Phase A.1.

## [0.5.0] — 2026-06-14

### Added — Self-Improving Loop (Iteration 5)
- `persona inbox-http` — stdlib HTTP server on 127.0.0.1:7788 accepting `POST /draft`. Universal webhook adapter (Slack, IFTTT, Zapier, custom bots → watch_inbox).
- `persona pending-tui --voice` — JARVIS narrates each draft and listens for `送信`/`却下`/`編集`/`次` via Whisper STT.
- `persona daily` — terminal report on archived approvals/rejections by date and hour; `--narrate` adds Raphael commentary.
- `persona demo` / `persona demo --quick` — 60-second self-tour (no token spend).
- `persona backup` / `--list` / `--prune-older-than 7d` — first-class backup command.
- `docs/architecture.md` — layer diagram + invariants + failure-mode matrix.

### Fixed
- `calibrate_v2.sh` curl JSON construction (bash brace expansion was eating the dict literal).

## [0.4.0] — 2026-06-14

### Added — Self-Improving Loop (Iteration 4 of `/loop` session)
- `persona init` — idempotent first-run bootstrap (dirs, memory.db, chmod, corpus stub).
- `persona harvest` — pull master's authentic phrasing from claude-mem SQLite into persona_corpus.
- `persona pending-tui` — terminal interactive review (approve/edit-in-EDITOR/reject/copy).
- `persona seed-dir <path>` — bulk import .md/.txt files into persona_corpus with quality filters.
- `persona status` — live dashboard (corpus, pending, training queue, watch state, backup, disk).
- Channel skills (LINE / Slack / iMessage / Instagram DM / Facebook Messenger) via unified `channel_persona.py` + `_persona_base.py`.
- Next.js `/persona-pending` route + page (Next 16 / React 19) for browser-based approval.
- `scripts/launchagent/` — `ai.jarvis.watch.plist` + install/uninstall scripts for boot-time persistence.

### Changed
- `persona_doctor` now discovers skill files dynamically (no hardcoded list — 15 skills as of 0.4.0).
- README.md rewritten as a comprehensive index of the system.

## [0.3.0] — 2026-06-14 (Iteration 3)

### Added
- `gmail_persona` — Gmail summarize + master-voice draft reply using `mcp__gmail__*` tools.
- `training_capture` — pipeline to log real (user → assistant) turns as LoRA-candidates;
  `agent.py` writes to `.jarvis/training_candidates.jsonl` automatically.
- `agent.py --memory` flag — auto-inject related memory.db rows ahead of the user message.
- `agent.py --no-capture` flag — opt out for sensitive turns.
- `flashmoe/prune/calibrate_v2.sh` — 48-prompt expanded calibration (vs original 12).
- `prune_experts.py --threshold T` mode — zero-only / low-usage prune support.

### Changed
- /Volumes/2 backup pipeline established (`/Volumes/2/JARVIS_BACKUP/` + `/Volumes/2/flashmoe_outputs/`).

## [0.2.0] — 2026-06-14 (Iteration 2)

### Added
- `jarvis.md` v2 (1.6KB → 7KB) — parity with raphael.md v2.
- `watch_loop.py` — file-based MVP autonomous watcher; kill switch via `.jarvis/STOP`.

## [0.1.0] — 2026-06-14 (Iteration 1)

### Added
- `discord_persona.py` / `x_persona.py` — draft-only master-voice reply generators.
- `persona_corpus.py` — JSONL-based style sample DB.
- `persona_doctor.py` / `persona_test.py` — health-check + smoke test.
- `bin/persona` — unified CLI.
- `prompts/system/raphael.md` v2 (4.8KB → 12KB): 第二人格モード、記憶protocol、スキル自動選択、JARVISとの役割分担を明文化。
- `docs/second-self.md` / `docs/next-training.md` / `docs/watch-loop-design.md`.

### Design Constraint (永続)
- 第二人格モードは絶対に自動送信しない。常に草案提示まで。
