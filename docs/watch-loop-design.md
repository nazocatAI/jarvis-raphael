# Watch Loop 設計 (Phase 2)

## 概要

「JARVIS が裏で Discord/X を常時監視し、来たメッセージに自動下書きを用意する」
仕組みの設計案。**自動送信は絶対なし**、提案までで停止。

---

## 構成

```
┌──────────────────────────────────────────┐
│ bin/persona watch                        │
│   ├─ Discord poller (30s 間隔)             │
│   ├─ X mention poller (5min 間隔, ROM)      │
│   └─ Email poller (オプション・15min)        │
└──────────────────────────────────────────┘
        ↓ unread detected
┌──────────────────────────────────────────┐
│ scripts/skills/persona_dispatcher.py      │
│   ├─ 内容を Raphael に転送                  │
│   ├─ 草案 + リスク評価生成                  │
│   ├─ macOS通知 + 端末ベル                   │
│   └─ 承認待ち (ファイル or webhook)          │
└──────────────────────────────────────────┘
        ↓ master approves
┌──────────────────────────────────────────┐
│ scripts/skills/persona_sender.py          │
│   ├─ 最終 diff を提示                      │
│   ├─ "y/n" 確認                           │
│   └─ Discord/X/SMTP に送信                 │
└──────────────────────────────────────────┘
```

## 監視対象と判定ルール

### Discord

- `~/.claude/channels/discord/access.json` の `allowFrom` に列挙された channel/user のみ
- 既読 vs 未読: `last_seen_message_id` を `.jarvis/watch_state.json` に永続化
- 草案生成条件:
  - DM すべて
  - mention（@JARVIS or @向井地）含む channel メッセージ
  - キーワード（事前定義: 「予定」「ご飯」「会議」等）

### X

- 自分のタイムライン（mention/reply のみ ROM）
- アカウントID未指定なら起動時にエラー
- 5分間隔で fxtwitter 経由（auth 不要）

### Email

- IMAP（環境変数 `JARVIS_IMAP_HOST` 等）
- 未読のうち sender が address-book にあるもののみ

## 承認 UX 案

3 案（要マスター判断）:

1. **ファイルベース**: `.jarvis/pending/<id>.draft` を生成 → マスターが手動で y/n
2. **TUI 一覧**: `bin/persona inbox` で一覧 → 矢印キーで承認
3. **音声**: JARVIS が音声で読み上げ → 音声で「送信」「却下」コマンド

ロードマップ的には 1 → 2 → 3 の順で段階的実装。

## 安全装置

- **kill switch**: `~/.jarvis/STOP` ファイルがあれば全 poller 即停止
- **rate limit**: 1日に送信できる draft 数の上限（デフォルト50）
- **emergency mode**: 24時間以内に「炎上」「誤送信」のキーワードを含む通知があれば自動停止
- **dry-run flag**: `--dry-run` で送信は一切せず stdout に書き出すだけ

## 未決定事項（マスター承認待ち）

1. watch 対象 Discord チャンネル ID（access.json に 2 候補あり）
2. ポーリング間隔（Discord: 30s / 5min / 1h ?）
3. 通知手段（macOS / 音声 / 両方）
4. 承認 UX のフェーズ（ファイル → TUI → 音声、どこから始める？）
5. Email 統合は v0.4 まで保留して良いか
