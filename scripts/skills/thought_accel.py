#!/usr/bin/env python3
"""
《思考加速》— Spawn N parallel reasoning agents on the same question,
then have Raphael synthesize the optimal answer.

Usage:
    python thought_accel.py "火星輸送ミッションの最適経路" [n_agents=5]
"""
import sys, concurrent.futures
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from agent import Agent

PERSPECTIVES = [
    "工学的視点：物理法則と既存技術の制約から最適解を導出してください。",
    "経済的視点：コスト・スケジュール・ROI観点で最適解を述べてください。",
    "リスク視点：失敗パターンを列挙し、リスク最小の案を提示してください。",
    "革新視点：既存常識を超える発想で代替案を提示してください。",
    "実装視点：すぐ実行可能な手順に分解してください。",
]

def parallel_think(question: str, n: int = 5) -> str:
    perspectives = PERSPECTIVES[:n]
    print(f"《詠唱》 思考加速発動。{n}並列で演算中…")

    def one(p):
        a = Agent(persona="raphael", model="claude-sonnet-4-6")
        return a.send(f"{p}\n\n問い: {question}")

    with concurrent.futures.ThreadPoolExecutor(max_workers=n) as ex:
        results = list(ex.map(one, perspectives))

    synthesis_prompt = (
        "以下の各視点の分析を統合し、ラファエルとして最終結論をご報告ください。\n\n"
        + "\n\n---\n\n".join(f"[視点{i+1}]\n{r}" for i, r in enumerate(results))
        + f"\n\n核心の問い: {question}"
    )
    final = Agent(persona="raphael", model="claude-opus-4-7").send(synthesis_prompt)
    return final


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("usage: thought_accel.py <question> [n=5]")
        sys.exit(1)
    q = sys.argv[1]
    n = int(sys.argv[2]) if len(sys.argv) > 2 else 5
    print(parallel_think(q, n))
