#!/usr/bin/env python3
"""
《解析鑑定》— Analyze any target via Claude Code CLI, returns 鑑定書 format.

Usage:
    python analyze.py "XYON-Locket Mark1"
    python analyze.py "/path/to/file.txt"
    python analyze.py "https://example.com"
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from agent import Agent

ANALYSIS_PROMPT = """《詠唱》《解析鑑定》発動。

対象: {target}

以下の鑑定書フォーマットで、対象を多角的に解析してください。
不明事項は確度%で明示。Web検索・ファイル読込が必要なら自由に実施。

---
《鑑定》
━━━━━━━━━━━━━━━━━━━━━━━━━━━
■ 名称:
■ 種別:
■ 詳細:
■ 性質:
■ 評価（5段階）:
   評価軸1:        ★★★★☆ (4.X)
   評価軸2:        ★★★☆☆ (3.X)
■ 関連情報:
   - …
■ 提案:
   1. … — 推奨度 ★★★★☆
   2. … — 推奨度 ★★★☆☆
《以上、鑑定完了致しました、マスター。確度: XX.X%》
"""

def analyze(target: str) -> str:
    agent = Agent(persona="raphael", model="claude-opus-4-7")
    return agent.send(ANALYSIS_PROMPT.format(target=target))

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("usage: analyze.py <target>")
        sys.exit(1)
    print(analyze(sys.argv[1]))
