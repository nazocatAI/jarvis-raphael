# JARVIS Second-Self — マスター名義の代理発信システム

## なに

マスター（向井地奏）の文体で **Discord / X / メール の下書きを生成** するスキル群。
JARVIS / 智慧之王《ラファエル》のプロンプト基盤に「第二人格モード」を載せた構成。

**安全制約（絶対）**: いかなるモードでも自動送信しない。常に草案を提示し、マスターが手動で送る。

---

## ディレクトリ

```
JARVIS_WORKSPACE/
├── bin/
│   └── persona              # 統一CLI（discord / x / corpus / doctor）
├── scripts/
│   ├── agent.py             # claude -p subprocess wrapper
│   └── skills/
│       ├── discord_persona.py  # Discord 返信下書き
│       ├── x_persona.py        # X 返信/投稿/URL要約
│       └── persona_corpus.py   # 文体コーパス管理
├── prompts/system/
│   ├── raphael.md           # v2 — 第二人格モード明文化
│   └── jarvis.md            # 日常会話用
└── .jarvis/
    └── persona_corpus.jsonl # 文体サンプル DB
```

---

## 使い方

### 0. コーパスを育てる（最初に必須）

サンプルが少ないと「JARVIS風」しか出ない。マスターの過去文章を最低20件は投入する。

```bash
# 個別追加
persona corpus add --source x --tone casual --text "..."

# テキストファイル一括（1行=1サンプル）
persona corpus import-file ~/Documents/x_export.txt --source x

# 状態確認
persona corpus stats
persona corpus sample --n 5
```

### 1. Discord 返信下書き

```bash
# 友人DMの返信案
persona discord --from Alice --text "今度ご飯どう？"

# チャンネル/文脈つき
persona discord --from Bob \
    --channel "#general" \
    --context "前回は2週間前に渋谷で会った" \
    --text "今度ご飯どう？"

# 声色切替（master=代筆 / raphael=ラファエル本人 / jarvis=JARVIS本人）
persona discord --voice raphael --text "プロジェクト進捗は？"
```

### 2. X (Twitter) 返信/投稿/要約

```bash
# 返信下書き（マスター文体）
persona x reply "GPT-5.5 Proすごい" --context "AI界隈の知人"

# 新規投稿下書き
persona x post "JARVIS第二人格モードの進捗"

# URL要約（fxtwitter 経由・無認証）
persona x read https://x.com/YoneRai12/status/...
```

### 3. ラファエル/JARVIS 直接対話（既存）

```bash
~/JARVIS_WORKSPACE/bin/raphael "今日の進捗を解析鑑定して"
~/JARVIS_WORKSPACE/bin/jarvis "明日の予定は？"
~/JARVIS_WORKSPACE/bin/raphael --ultimate "アーキテクチャ判断"
```

---

## モデル選択

| フラグ | モデル | 用途 |
|---|---|---|
| `--fast` | Haiku 4.5 | 短い下書き、軽い質問 |
| なし | Sonnet 4.6 | デフォルト |
| `--ultimate` | Opus 4.7 | 深い分析・重要判断 |

1Mトークンコンテキストモデル (`claude-opus-4-5-20251101`) は使用禁止。

---

## 安全プロトコル

1. **送信は手動**: スキルは草案を表示するだけ。
2. **誤読防止**: 文体推定の根拠と確度を必ず提示。
3. **炎上ガード**: リスクが見えた草案は《警告》タグで明示。
4. **不明事実は空欄**: 日程・場所等の不明はマスター入力待ちで空欄維持。
5. **シークレット禁止**: コーパスに APIキー等を入れない（persona_corpus.py の検査対象に追加予定）。

---

## ロードマップ

| 段階 | 状態 |
|---|---|
| v0.1: Discord/X 草案生成 | ✅ 完了 |
| v0.2: 自走監視ループ（Discord ポーリング） | ⏸ 設計待ち |
| v0.3: アシスト送信（ワンクリック承認） | ⏸ 未着手 |
| v0.4: メール統合 | ⏸ 未着手 |
| v0.5: 音声承認（JARVIS音声で読み上げ→「送信」「却下」） | ⏸ 未着手 |

---

## トラブルシュート

```bash
persona doctor   # 設定診断（claude CLI / Python / コーパス / プロンプト）
```
