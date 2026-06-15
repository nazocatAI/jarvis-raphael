# JARVIS_WORKSPACE — J.A.R.V.I.S. / 智慧之王《ラファエル》

マスター（向井地奏）専属の常駐AI。Claude Code CLI (Max枠) を脳に使い、API課金ゼロで動作。

**v3.18.0** · 76 skill files · 30+ persona サブコマンド · $0/月 (Max加入者)

---

## 全体像

```
                          ┌──── persona voice ────────┐
                          │  Whisper STT → Claude →    │
                          │  AivisSpeech/VOICEVOX TTS │
                          │  バックチャネル / 割り込み      │
                          └────────────┬──────────────┘
                                       │
                          ┌────────────┴──────────────┐
                          │ corpus + memory.db +       │
                          │ feedback + transcripts     │
                          └────────────┬──────────────┘
                                       │
        ┌──────────┐  ┌────────────────┴──────────┐  ┌──────────┐
        │ iMessage │→ │      watch_inbox          │ ←│ Obsidian │
        │  poller  │  └────────────┬──────────────┘  │  watcher │
        └──────────┘               │                  └──────────┘
                          ┌────────┴──────────┐
                          │   watch_loop      │
                          │   Raphael 草案    │
                          │   privacy filter  │
                          └────────┬──────────┘
                                   │
                          ┌────────┴──────────┐
                          │ pending/*.draft   │
                          │ → TUI / Next.js   │
                          │ → 手動 master 送信 │
                          └───────────────────┘
                                   ↑
                          ┌────────┴──────────┐
                          │ autonomy daemon   │  (Raphael + JARVIS 交互)
                          │ low/medium/high   │  ↑ 提案を音声告知
                          │ permission gate   │
                          └───────────────────┘
```

---

## 主要コマンド

### 起動・診断
```bash
persona init                     # 初期化
persona doctor [--fix] [--deep]  # 設定診断 / 自動修復
persona test / smoke             # ユニット / E2E
persona quick                    # ダッシュボード + タイムライン + コーパス健康度
persona status / today           # 一括ステータス / 朝ブリーフィング
persona dashboard --watch        # ASCII リアルタイム
persona metrics --serve          # Prometheus 形式
```

### 草案 (チャンネル別)
```bash
persona discord     --from NAME --text "..."
persona x reply/post/read/thread
persona gmail       [--n N]
persona line / slack / imessage / instagram_dm / facebook_dm
persona compose email / blog / letter / presentation / announcement / bio
persona compose meeting-notes / investor-update / review-response
persona compose linkedin-post / press-release / case-study
persona compose recommendation-letter / decline
```

### コーパス・記憶
```bash
persona corpus add / list / sample / stats / score / dedupe
persona corpus seed-dir <path>
persona corpus obsidian-curate      # Obsidian → コーパスの review
persona harvest                      # claude-mem から抽出
persona session-harvest --commit     # Claude Code セッションから
```

### 自走 (Autonomous)
```bash
persona autonomy [--persona R/J/alternate] [--announce]   # 自走スレッド
persona thoughts [--actionable]      # 思考閲覧
persona permissions                  # 許可申請レビュー
```

### 監視・取り込み
```bash
persona watch                        # ファイルベース MVP
persona inbox-http --port 7788       # webhook
persona imessage-watch               # iMessage chat.db
persona obsidian-watch               # Obsidian Vault
persona poll-all                     # 統合ポーラ
persona pending / pending-tui [--voice]
```

### 音声会話 (v3.2+)
```bash
persona voice                                # 継続音声会話 (Whisper + Claude + TTS)
persona voice --no-wake-word --diagnostic    # チューニング
persona voice-history [--curate]             # 過去会話閲覧 + コーパス追加
persona voice-stats                          # latency p50/p90/p99
persona voice-summarize --today --commit-to-memory  # クロスセッション記憶
persona voice-diary                          # Obsidian へ 1 発話メモ
persona speak [TEXT] [--strip-md]            # 任意出力を TTS パイプ
```

### ライフサイクル・移植
```bash
persona quickstart [--yes]                   # 対話セットアップ
persona uninstall [--deep]                   # クリーン除去
persona backup [--list] [--prune-older 30d]  # rsync /Volumes/2
persona export / import [--verify-only]      # .tar.gz + SHA-256
bash scripts/launchagent/install-all.sh      # Mac 起動時 全自動開始
```

### 分析・可視化
```bash
persona timeline [--limit N]                 # CHANGELOG タイムライン
persona changelog [--version V]              # CHANGELOG 閲覧
persona daily [--days N] [--narrate]         # 日報
persona digest [--narrate]                   # 週次ダイジェスト
persona agent-stats / voice-stats            # latency 詳細
persona privacy scan-corpus                  # 秘密検出
persona pitch [--form tweet/blog/bullets]    # システム自己紹介
persona feedback good/bad/neutral            # 品質フィードバック
```

---

## 二つの人格

| | 智慧之王《ラファエル》 | J.A.R.V.I.S. |
|---|---|---|
| 担当 | 解析・鑑定・第二人格・記憶管理 | 日常常駐・先回り・軽い質問 |
| 口調 | 敬語固定、タグ付き応答 | 穏やか、乾いた間 |
| サンプル | 「《告》マスター。確度 96.4%、提案致します。」 | 「本日の予定は 3 件、Sir。」 |

切替: `bin/raphael` / `bin/jarvis` または音声で「ジャービス」「ラファエル」

---

## launchd 常駐 (4 デーモン)

`bash scripts/launchagent/install-all.sh` 一発で:

- `ai.jarvis.watch` — 監視ループ (ファイルベース)
- `ai.jarvis.backup` — 12h ごとに /Volumes/2 へ rsync
- `ai.jarvis.autonomy` — Raphael + JARVIS 交互 15分間隔
- `ai.jarvis.poll` — iMessage + Obsidian 統合ポーラ
- `ai.jarvis.morning` — 平日 7:00 に `today --narrate` を自動再生

停止: `touch ~/JARVIS_WORKSPACE/.jarvis/STOP`

---

## 絶対制約

- **自動送信なし** — どのチャンネルも下書きで止まる。master が手動で送る
- **シークレットコードなし** — Privacy filter (AWS / Anthropic / OpenAI / GitHub / Stripe / JWT / 電話 / CC Luhn) が常時走査
- **1Mトークンモデル禁止** (`claude-opus-4-5-20251101` 等)
- **`.jarvis/STOP` kill switch** — touch で全自走デーモン即停止
- **自走 high-risk アクションは拒否** — 外部送信 / 削除 / プロンプト編集 / 設定変更 / 1M モデル

---

## データ流れ (autonomy 時代)

```
1. inbound (iMessage / Obsidian / webhook / 直接 CLI)
   ↓
2. watch_inbox → watch_loop が pick up
   ↓
3. corpus 注入 → Raphael 草案
   ↓
4. privacy filter (秘密検出時は ⚠ ヘッダ付き)
   ↓
5. pending/*.draft → master review (TUI / Web / 音声)
   ↓
6. archive (approved / rejected / edited)

並行して:
- autonomy daemon が15分ごとに観察 → low-risk 自動実行 / medium-risk → permission_request / high-risk 拒否
- voice_metrics, agent_latency, autonomy_log すべて Prometheus に露出
```

---

## 設計ドキュメント

- [docs/architecture.md](docs/architecture.md) — v2.10 時点の layer diagram (v3 で autonomy / voice 追加)
- [docs/second-self.md](docs/second-self.md) — 第二人格システム概要
- [docs/watch-loop-design.md](docs/watch-loop-design.md) — Phase 2 設計
- [docs/next-training.md](docs/next-training.md) — FlashMoE 強化方針
- [docs/LIMITATIONS.md](docs/LIMITATIONS.md) — できないこと

---

## 課金

| 項目 | コスト |
|---|---|
| Claude (脳) | Max 枠で **$0** |
| AivisSpeech / VOICEVOX | 無料・ローカル |
| Whisper STT | 無料・ローカル |
| FlashMoE 推論 | 無料・ローカル |
| **合計** | **$0/月** (Max 加入者) |

---

## 規約注意

`claude -p` の subprocess 起動は公式 CLI の正規利用範囲だが、過剰自動化は将来塞がれる可能性あり。個人利用範囲で。
