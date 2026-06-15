#!/usr/bin/env python3
"""
《並列演算》— Run multiple distinct tasks concurrently, return all results.

Usage:
    python parallel.py "資料を要約して" "次回ミーティング議題を3つ提案して"
"""
import sys, concurrent.futures
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from agent import Agent

def parallel_run(*tasks: str) -> list[str]:
    print(f"《詠唱》 並列演算発動。{len(tasks)}タスク同時実行中…")
    def one(t):
        a = Agent(persona="raphael", model="claude-sonnet-4-6")
        return a.send(t)
    with concurrent.futures.ThreadPoolExecutor(max_workers=len(tasks)) as ex:
        return list(ex.map(one, tasks))

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("usage: parallel.py <task1> <task2> ...")
        sys.exit(1)
    for i, r in enumerate(parallel_run(*sys.argv[1:]), 1):
        print(f"\n━━━ タスク{i} ━━━\n{r}\n")
