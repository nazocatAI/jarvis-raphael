#!/usr/bin/env python3
"""
《FlashMoE 状態》— Inventory of local model files, calibration stats,
and any running llama-server processes.

Usage:
    persona flashmoe              # full report
    persona flashmoe --json
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

FLASHMOE = Path("/Users/sou/flashmoe")
MODELS = FLASHMOE / "models"
PRUNE_DIR = FLASHMOE / "prune"


def _model_inventory() -> list[dict]:
    if not MODELS.exists():
        return []
    out = []
    for p in sorted(MODELS.iterdir()):
        if p.is_file() and (p.suffix in (".gguf",) or "gguf" in p.name):
            out.append({
                "name": p.name,
                "size_gb": round(p.stat().st_size / 1024**3, 2),
                "path": str(p),
            })
    return out


def _stats_inventory() -> list[dict]:
    out = []
    for p in sorted(PRUNE_DIR.glob("expert_stats*.json")):
        try:
            d = json.load(p.open("r", encoding="utf-8"))
        except Exception:
            continue
        if not isinstance(d, dict):
            continue
        layers = len(d)
        first = next(iter(d.values())) if d else []
        n_exp = len(first) if isinstance(first, list) else 0
        total = sum(sum(v) for v in d.values() if isinstance(v, list))
        zeros = sum(sum(1 for c in v if c == 0)
                    for v in d.values() if isinstance(v, list))
        out.append({
            "name": p.name,
            "layers": layers,
            "experts_per_layer": n_exp,
            "total_selections": total,
            "zero_experts": zeros,
            "size_kb": round(p.stat().st_size / 1024, 1),
        })
    return out


def _server_status() -> list[dict]:
    try:
        proc = subprocess.run(
            ["ps", "axo", "pid,etime,pcpu,pmem,command"],
            capture_output=True, text=True, timeout=5,
        )
    except Exception:
        return []
    out = []
    for line in proc.stdout.splitlines():
        if "llama-server" in line and "grep" not in line:
            parts = line.split(maxsplit=4)
            if len(parts) < 5:
                continue
            out.append({
                "pid": parts[0],
                "elapsed": parts[1],
                "cpu_pct": parts[2],
                "mem_pct": parts[3],
                "cmd_tail": parts[4][-100:],
            })
    return out


def _output_paths() -> list[dict]:
    out_root = Path("/Volumes/2/flashmoe_outputs")
    if not out_root.exists():
        return []
    out = []
    for p in sorted(out_root.iterdir()):
        if p.is_file():
            out.append({
                "name": p.name,
                "size_gb": round(p.stat().st_size / 1024**3, 2),
            })
        elif p.is_dir():
            out.append({"name": p.name + "/", "size_gb": None})
    return out


def collect() -> dict:
    return {
        "models": _model_inventory(),
        "stats": _stats_inventory(),
        "servers": _server_status(),
        "outputs": _output_paths(),
    }


def render(d: dict) -> str:
    L = []
    L.append("─ FlashMoE Status ──────────────────────────")
    L.append("[models]")
    if not d["models"]:
        L.append("  (none)")
    for m in d["models"]:
        L.append(f"  {m['name']:50}  {m['size_gb']:>6} GB")
    L.append("")
    L.append("[calibration stats]")
    if not d["stats"]:
        L.append("  (none)")
    for s in d["stats"]:
        L.append(f"  {s['name']:30}  L={s['layers']:>2}  E={s['experts_per_layer']:>3}  "
                 f"sel={s['total_selections']:>7}  zero={s['zero_experts']:>4}")
    L.append("")
    L.append("[live llama-servers]")
    if not d["servers"]:
        L.append("  (none running)")
    for s in d["servers"]:
        L.append(f"  pid={s['pid']}  elapsed={s['elapsed']}  cpu={s['cpu_pct']}%  mem={s['mem_pct']}%")
        L.append(f"    {s['cmd_tail']}")
    L.append("")
    L.append("[/Volumes/2/flashmoe_outputs]")
    if not d["outputs"]:
        L.append("  (none — volume unmounted or empty)")
    for o in d["outputs"]:
        size = f"{o['size_gb']} GB" if o.get("size_gb") is not None else "(dir)"
        L.append(f"  {o['name']:50}  {size}")
    L.append("────────────────────────────────────────────")
    return "\n".join(L)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()
    d = collect()
    if args.json:
        print(json.dumps(d, ensure_ascii=False, indent=2))
    else:
        print(render(d))
    return 0


if __name__ == "__main__":
    sys.exit(main())
