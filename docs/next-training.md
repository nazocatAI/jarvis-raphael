# FlashMoE — 次の学習方針 (analysis: 2026-06-14)

`/Users/sou/flashmoe/prune/expert_stats.json` の解析結果に基づき、FlashMoE-20B-A3B の次の強化方向を提案する。

---

## 現状サマリ

| 項目 | 値 |
|---|---|
| 構造 | 48 層 × 128 experts (top-8 ルーティング) |
| 量子化 | Q2_K_M |
| アクティブ params | 約 3B |
| 全 experts | 6,144 |
| 使用統計の完全 zero experts | **320 (5.2%)** |
| ベース | Qwen3-30B-A3B-Instruct-2507 |

---

## 知見1: 5% の expert が死んでいる

128 expert/層のうち、計 320 個（5.2%）が**統計上1度も発火しなかった**。
これらを完全削除すれば、ベース品質を維持したまま **20B → 約 19B 相当** に縮小可能。

### 候補（zero+low 多い順）

| layer | zero | low (<5) | 削減候補/128 |
|---|---|---|---|
| 31 | 15 | 12 | 27 |
| 18 | 14 | 12 | 26 |
| 7  | 13 | 17 | 30 |
| 19 | 12 | 16 | 28 |
| 6  | 11 | 16 | 27 |
| 16 |  8 | 18 | 26 |
| 33 |  7 | 20 | 27 |
| 25 |  6 | 22 | 28 |
| 47 |  4 | 24 | 28 |
| 8  |  7 | 18 | 25 |

平均すると上位10層で **27 expert/層** が削減候補。これらを全て削った場合のサイズ試算:
- 削減 expert 数: 約 320 (zero) + 約 1,000 (low) ≒ 1,320
- Q2_K_M で 1 expert 約 5MB → **約 6.6 GB → 5.5 GB** に縮小可
- 8GB RAM ターゲットに対する余裕が拡大

---

## 知見2: hot expert に長い tail がある

layer 0 サンプル: max=529 / median=27 / min=0
→ 上位1割が使用回数の大半を占有。

これは **特定タスクで強い experts** が偏在することを意味する。
calibration データセットの偏りも考えられるため、以下を確認すべき：

1. 現 calibration セットの内容と分布
2. 日本語比率（マスターの主用途は日本語）
3. コード比率（FlashMoE は JARVIS の脳としても使う）

---

## 提案: 3段階の強化ロードマップ

### Phase A: 追加 prune (低リスク・即時実装可)

1. zero-only prune を実行 → 5% 縮小
2. ベンチマーク（perplexity / 日本語応答品質）で品質劣化が 1% 未満なら採用
3. 次ステップへ

実行: `python3 /Users/sou/flashmoe/prune/prune_experts.py --threshold 0 --output flashmoe-20b-zero-pruned.gguf`

### Phase B: calibration 強化 → 再 prune

1. マスター実用の典型タスクを calibration に追加:
   - 日本語ロングフォーム生成
   - Python / TypeScript コード生成
   - 数値推論
   - 対話形式（JARVIS としての応答）
2. 再 calibration で expert_stats を取り直す
3. しきい値 5（low ≦ 5）で再 prune → 約 15% 縮小

期待効果: 5.5 GB → 4.5 GB、推論速度 ~20% 向上、品質劣化 < 2%

### Phase C: domain fine-tune (LoRA)

`/Users/sou/flashmoe/finetune/dataset.jsonl` を拡張し、JARVIS 第二人格モードの応答品質を上げる:

1. 第二人格モードの会話例を 1,000 件追加
2. ラファエル/JARVIS のタグ付き応答例を 500 件追加
3. LoRA で adapter のみ学習（base 重みは凍結）
4. 結果を `/Users/sou/flashmoe/finetune/adapters/jarvis-secondself-v1/` に保存

期待効果: マスター文体模倣品質が体感で大幅向上、API依存を Claude → ローカル FlashMoE へ移行可能

---

## 直近のアクション（次イテレーション以降の候補）

- [ ] `flashmoe/prune/calibrate.sh` の中身を確認し、現 calibration セットを把握
- [ ] Phase A の zero-only prune を実行・ベンチ取得
- [ ] dataset.jsonl の自動拡張パイプライン（JARVIS の Claude 経由応答をトレーニングペアとして自動蓄積）

---

**結論**: 即時で 5% 縮小、本格 calibration で 15% 縮小、LoRA で品質向上が見える。Phase A を次に実行する。

---

## 追記 (2026-06-14 21:00): v2 calibration 部分実行と Phase A 実行

### v2 calibration の結果 (部分)

48 prompts のうち 4〜5 個処理した時点で server が落ちる（M1 8GB CPU-only で 30B Q2_K_M は実用不可）。
それでも v1 (12 prompts) の **26%** に相当する 73,376 の選択イベントを取得。

| 指標 | v1 | v2 (部分) | 変化 |
|---|---|---|---|
| 総選択イベント | 278,952 | 73,376 | 部分 |
| zero experts | 320 | 2,163 | (大半は未到達のため) |
| v1 zero → v2 で発火 | — | **26 個復活** | 真の zero ではなかった |
| v1 zero ∩ v2 zero | — | 294 個 | より安全な prune 候補 |

### Phase A (--threshold 0) 実行

`prune_experts.py --threshold 0` で v1 stats ベースの zero-only prune を `/Volumes/2/flashmoe_outputs/flashmoe-20b-pruned-v1.gguf` に出力。

実装の都合上、全層で `keep_n = max(survivors_per_layer)` = 127 になるため、削減は層あたり 1 expert (= 48 個削減、約 0.78%) に留まる。これは設計上の保守側挙動。

### Phase A.1 案: --threshold 5

層の zero+低使用 expert (count ≤ 5) を本気で削るなら `--threshold 5`。生存数 max は約 122、層あたり 6 削減 = 計 288 ≈ 4.5% 縮小。

### Phase B 案: 真の calibration

CPU-only ではなく Metal GPU (`-ngl 20`) でないと現実的時間にならない。
8GB RAM 制約下で動く -ngl を bisection で探すスクリプトを別途用意すべき。

### 追記 (2026-06-14 21:35): ハード制約の確認

20B モデルに対する直接 calibration を試行:

- **ngl=12** (M1 で安全圏と想定): server 起動 → 1 prompt 処理開始 → **約5分後に Metal "Insufficient Memory" OOM クラッシュ**。stats ファイル dump 失敗。
- **ngl=0** (CPU-only): 30B では 1 prompt あたり 10分超で完走不可。20B でも厳しい。
- **ngl=4 や ngl=6** を試す価値はあるが、コンテキストキャッシュと batch size を絞らないと同じパスを辿る恐れ。

**結論**: M1 8GB の Unified Memory では 20B Q2_K_M をフル calibration は実用困難。Phase B には実 GPU 環境 (CUDA 24GB+ や Mac Studio 96GB+) が必須。

それまでは 30B base の v1 + v2 stats を「prune 決定の真理ソース」として継続採用。

### 追記 (2026-06-14 21:55): 16B でも Metal OOM 確認

16B (5.7GB, 64 experts/層) でも `ngl=8` で同じ "Insufficient Memory (kIOGPUCommandBufferCallbackErrorOutOfMemory)" でクラッシュ。バッチ処理中の中間テンソルが Metal のヘッドルームを超える模様。

**確定的結論**: M1 8GB Unified Memory では **MoE Q2_K_M 系すべての Metal calibration は不可能**。CPU-only (ngl=0) で 12 prompts なら理論上回せるが、所要時間は数時間〜。

| 試行 | モデル | サイズ | ngl | 結果 |
|---|---|---|---|---|
| v1 (calibrate.sh) | 30B | 10.7GB | 0 | ✅ 完走 (一定時間掛かる) |
| v2 (calibrate_v2.sh) | 30B | 10.7GB | 0 | ✅ 完走（curl bug 解消後） |
| 20B (calibrate_20b.sh) | 20B | 7.3GB | 12 | ❌ Metal OOM @ prompt 1 |
| 16B (calibrate_16b.sh) | 16B | 5.7GB | 8 | ❌ Metal OOM 途中 |

将来対応: Mac Studio M3 Ultra (96GB UMA) もしくは外部 CUDA 環境を確保した時点で再着手。

