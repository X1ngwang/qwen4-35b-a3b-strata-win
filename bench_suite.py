#!/usr/bin/env python3
"""四档 × 三轮综合基准测试。

测四项：
  1. 推理速率   —— 中英混合问答的 decode 速度
  2. code 速率  —— 代码生成的 decode 速度
  3. 64K prefill
  4. 128K prefill

每档测 3 轮，报告均值和波动。因为 prefill 要冷读，每轮用唯一 prompt
（不命中 prompt cache），并要求引擎刚启动（专家缓存为空）。

用法:
    python bench_suite.py                     # 四档各 3 轮，写 results/bench-results.md
    python bench_suite.py --tiers light       # 只测一档
    python bench_suite.py --rounds 2          # 改轮数
    python bench_suite.py --out results/x.md
    python bench_suite.py --no-restart        # 不重启引擎（数据会偏热）

注意：每档会自动 stop → start → 测，中间不要用网页聊天（会预热缓存）。
"""
from __future__ import annotations

import argparse
import json
import os
import statistics
import subprocess
import sys
import time
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.abspath(__file__))
PORT = 18086
TIERS = ["max", "mid", "light", "long"]
MODEL = {t: f"Qwen4-35B-A3B-UD-IQ4_XS-256K-{t.upper()}" for t in TIERS}
MODEL["long"] = "Qwen4-35B-A3B-UD-IQ4_XS-512K-LONG"   # long 档是 512K（yarn rope scaling x2）

# ---- 语料 ----
REASON_ZH = ("请详细解释一下分布式系统中的一致性哈希算法，包括虚拟节点、"
             "节点增删时的数据迁移、以及它与普通取模哈希的区别。")
REASON_EN = ("Explain in detail how the Raft consensus algorithm handles leader election, "
             "log replication, and safety guarantees when network partitions occur. ")
CODE_SEED = ("Write a complete, production-ready Python implementation of an LRU cache "
             "with TTL support, type hints, docstrings, and unit tests using pytest. ")

# prefill 语料：重复同一段，token 数大致线性，可复现
PREFILL_SEED = ("分布式系统的一致性哈希通过把节点和键映射到同一个哈希环上来减少节点变化时的数据迁移量，"
                "虚拟节点则进一步让负载分布更均匀。下面讨论它的实现细节与工程权衡。")


def no_proxy():
    for k in ("http_proxy", "https_proxy", "HTTP_PROXY", "HTTPS_PROXY"):
        os.environ.pop(k, None)
    os.environ["NO_PROXY"] = "127.0.0.1,localhost"


def gpu_info():
    try:
        r = subprocess.run(["nvidia-smi", "--query-gpu=name,memory.total",
                            "--format=csv,noheader"],
                           capture_output=True, text=True, timeout=15)
        return r.stdout.strip().splitlines()[0] if r.stdout.strip() else "unknown"
    except Exception:
        return "unknown"


def sys_info():
    out = {}
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-Command",
                            "(Get-CimInstance Win32_Processor).Name"],
                           capture_output=True, text=True, timeout=15)
        out["cpu"] = r.stdout.strip() or "unknown"
    except Exception:
        out["cpu"] = "unknown"
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-Command",
                            "[math]::Round((Get-CimInstance Win32_OperatingSystem)"
                            ".TotalVisibleMemorySize/1MB,1)"],
                           capture_output=True, text=True, timeout=15)
        out["ram"] = f"{r.stdout.strip()} GB"
    except Exception:
        out["ram"] = "unknown"
    out["gpu"] = gpu_info()
    return out


def wait_ready(timeout=300):
    """等引擎就绪。"""
    t0 = time.time()
    while time.time() - t0 < timeout:
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/v1/models", timeout=3) as r:
                d = json.load(r)
                if d.get("data"):
                    return d["data"][0]["id"]
        except Exception:
            pass
        time.sleep(5)
    return None


def restart_tier(tier):
    """stop → start 指定档位，返回就绪的模型名。"""
    bat = os.path.join(ROOT, "strata-tier.bat")
    print(f"    restarting engine -> {tier} ...", flush=True)
    subprocess.run(["cmd", "/c", bat, "stop"], capture_output=True, timeout=120)
    time.sleep(5)
    subprocess.Popen(["cmd", "/c", bat, tier],
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     cwd=ROOT)
    mid = wait_ready()
    if not mid:
        raise RuntimeError(f"{tier} 启动超时")
    print(f"    ready: {mid}", flush=True)
    return mid


def request(model, prompt, max_tokens, timeout=3600):
    body = json.dumps({
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "max_tokens": max_tokens,
        "temperature": 0,
        "stream": False,
    }).encode()
    req = urllib.request.Request(
        f"http://127.0.0.1:{PORT}/v1/chat/completions",
        data=body, headers={"Content-Type": "application/json"})
    t0 = time.time()
    with urllib.request.urlopen(req, timeout=timeout) as r:
        d = json.load(r)
    return time.time() - t0, d


def measure(model, prompt, max_tokens, tag):
    wall, d = request(model, prompt, max_tokens)
    u = d.get("usage") or {}
    t = d.get("timings") or {}
    return {
        "tag": tag,
        "prompt_tokens": u.get("prompt_tokens", 0),
        "gen_tokens": u.get("completion_tokens", 0),
        "prefill": t.get("prompt_per_second", 0) or 0,
        "decode": t.get("predicted_per_second", 0) or 0,
        "draft_n": t.get("draft_n", 0) or 0,
        "draft_ok": t.get("draft_n_accepted", 0) or 0,
        "wall": wall,
    }


def prefill_prompt(target_tokens, salt):
    """生成约 target_tokens 的 prompt；salt 保证不命中 prompt cache。

    PREFILL_SEED 一段实测约 60 token（89630/1500 段），按此换算。
    """
    n = max(1, round(target_tokens / 60))
    return f"[bench-{salt}]\n" + PREFILL_SEED * n


def fmt(v, nd=1):
    return f"{v:.{nd}f}" if v else "-"


def main():
    ap = argparse.ArgumentParser(description="四档 × 三轮综合基准")
    ap.add_argument("--tiers", nargs="+", default=TIERS, choices=TIERS)
    ap.add_argument("--rounds", type=int, default=3)
    ap.add_argument("--gen", type=int, default=1024, help="decode 测试生成 token 数（<1000 波动太大）")
    ap.add_argument("--out", default=os.path.join(ROOT, "results", "bench-results.md"))
    ap.add_argument("--no-restart", action="store_true",
                    help="不重启引擎（结果会偏热，仅用于快速验证）")
    args = ap.parse_args()

    no_proxy()
    info = sys_info()

    print("=" * 76)
    print("  Qwen4-35B-A3B 四档综合基准  |  Strata 0.1.77 / Windows CUDA")
    print("=" * 76)
    print(f"  GPU : {info['gpu']}")
    print(f"  CPU : {info['cpu']}")
    print(f"  RAM : {info['ram']}")
    print(f"  档位: {', '.join(args.tiers)}   轮数: {args.rounds}   生成: {args.gen} token")
    print("=" * 76, flush=True)

    results = {}   # tier -> metric -> [values]

    for tier in args.tiers:
        print(f"\n{'='*76}\n  档位 {tier.upper()}\n{'='*76}", flush=True)
        if args.no_restart:
            mid = wait_ready(30)
            if not mid:
                print(f"    [!] 服务未运行，跳过 {tier}")
                continue
            print(f"    (no-restart) 使用当前服务: {mid}")
        else:
            try:
                mid = restart_tier(tier)
            except Exception as e:
                print(f"    [!] {tier} 启动失败: {e}")
                continue

        results[tier] = {k: [] for k in ("reason_zh", "reason_en", "code",
                                         "prefill_64k", "prefill_128k",
                                         "decode_128k")}
        detail = []

        for rnd in range(1, args.rounds + 1):
            print(f"\n  -- 第 {rnd}/{args.rounds} 轮 --", flush=True)

            # 1) 推理（中文）
            m = measure(mid, REASON_ZH * 3, args.gen, "reason_zh")
            results[tier]["reason_zh"].append(m["decode"])
            detail.append(m)
            print(f"    推理(中)   decode {fmt(m['decode'])} tok/s  "
                  f"draft {m['draft_ok']}/{m['draft_n']}", flush=True)
            time.sleep(1)

            # 2) 推理（英文）
            m = measure(mid, REASON_EN * 3, args.gen, "reason_en")
            results[tier]["reason_en"].append(m["decode"])
            detail.append(m)
            print(f"    推理(英)   decode {fmt(m['decode'])} tok/s  "
                  f"draft {m['draft_ok']}/{m['draft_n']}", flush=True)
            time.sleep(1)

            # 3) code
            m = measure(mid, CODE_SEED, args.gen, "code")
            results[tier]["code"].append(m["decode"])
            detail.append(m)
            print(f"    code       decode {fmt(m['decode'])} tok/s  "
                  f"draft {m['draft_ok']}/{m['draft_n']}", flush=True)
            time.sleep(1)

            # 4) 64K prefill（冷读，用唯一 salt）
            p = prefill_prompt(64000, f"{tier}-64k-{rnd}-{int(time.time())}")
            m = measure(mid, p, 16, "prefill_64k")
            results[tier]["prefill_64k"].append(m["prefill"])
            detail.append(m)
            print(f"    64K prefill  {fmt(m['prefill'],0)} tok/s  "
                  f"({m['prompt_tokens']} tokens, {m['wall']:.1f}s)", flush=True)
            time.sleep(1)

            # 5) 128K prefill + 长上下文 decode（生成 512 token，decode 才有意义）
            p = prefill_prompt(128000, f"{tier}-128k-{rnd}-{int(time.time())}")
            m = measure(mid, p, 512, "prefill_128k")
            results[tier]["prefill_128k"].append(m["prefill"])
            results[tier]["decode_128k"].append(m["decode"])
            detail.append(m)
            print(f"    128K prefill {fmt(m['prefill'],0)} tok/s  "
                  f"({m['prompt_tokens']} tokens, {m['wall']:.1f}s)  "
                  f"长上下文 decode {fmt(m['decode'])} tok/s", flush=True)

        results[tier]["_detail"] = detail

    # ---- 输出 ----
    print(f"\n\n{'='*76}\n  汇总\n{'='*76}")

    def stat(vals):
        vals = [v for v in vals if v]
        if not vals:
            return None
        return {
            "mean": statistics.mean(vals),
            "min": min(vals),
            "max": max(vals),
            "stdev": statistics.stdev(vals) if len(vals) > 1 else 0.0,
            "n": len(vals),
        }

    metrics = [
        ("reason_zh",   "推理速率（中文）", 1),
        ("reason_en",   "推理速率（英文）", 1),
        ("code",        "code 速率",      1),
        ("decode_128k", "128K 上下文 decode", 1),
        ("prefill_64k", "64K prefill",    0),
        ("prefill_128k","128K prefill",   0),
    ]

    header = f"| 指标 | " + " | ".join(t.upper() for t in results) + " |"
    sep = "|---|" + "---:|" * len(results)
    print(header)
    print(sep)
    for key, label, nd in metrics:
        cells = []
        for t in results:
            s = stat(results[t].get(key, []))
            cells.append(f"{s['mean']:.{nd}f} ±{s['stdev']:.{nd}f}" if s else "-")
        print(f"| {label} | " + " | ".join(cells) + " |")

    # ---- Markdown ----
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    md = []
    md.append("# Qwen4-35B-A3B 综合基准测试\n")
    md.append("官方 Strata 0.1.77 引擎（Windows CUDA），256K 上下文 + DFlash2 投机解码。\n")
    md.append("## 测试环境\n")
    md.append(f"- **GPU**：{info['gpu']}")
    md.append(f"- **CPU**：{info['cpu']}")
    md.append(f"- **RAM**：{info['ram']}")
    md.append("- **模型**：`Qwen4-35B-A3B-UD-IQ4_XS`（Unsloth UD-IQ4_XS）+ IQ4_NL PLE 表")
    md.append("- **上下文**：max/mid/light = 256K（模型训练长度）；long = 512K（`--rope-scaling yarn --rope-scale 2`）")
    md.append("- **KV**：K8V4（四档统一），20480 cells/QSA layer 驻留显存，其余流式到 pinned RAM")
    md.append(f"- **每档轮数**：{args.rounds}（每轮独立，报告均值 ± 标准差）")
    md.append(f"- **decode 测试生成**：{args.gen} token\n")

    md.append("## 四档配置\n")
    md.append("| 档位 | `--vram-reserve-mib` | `--expert-cache` | `--resident-budget-gib` | `--kv` | 启动后显存空闲 | 用途 |")
    md.append("|---|---:|---:|---:|---|---:|---|")
    md.append("| **max** | 384 | 2700（实得 2680） | 13 | k8v4 | 701 MiB | 极限档，只跑模型 |")
    md.append("| **long** | 1344 | 1680 | 14 | k8v4 | 1650 MiB | 512K 长上下文（yarn ×2） |")
    md.append("| **mid** | 1280 | 1900（实得 1880） | 14 | k8v4 | 1885 MiB | 日常主力 |")
    md.append("| **light** | 2048 | 1600 | 14 | k8v4 | 2523 MiB | 可同时玩轻量游戏 |\n")

    md.append("## 结果\n")
    md.append("单位 tok/s，格式为「均值 ± 标准差」。\n")
    md.append(header)
    md.append(sep)
    for key, label, nd in metrics:
        cells = []
        for t in results:
            s = stat(results[t].get(key, []))
            cells.append(f"{s['mean']:.{nd}f} ±{s['stdev']:.{nd}f}" if s else "-")
        md.append(f"| {label} | " + " | ".join(cells) + " |")
    md.append("")

    md.append("## 逐轮明细\n")
    for t in results:
        md.append(f"### {t.upper()}\n")
        md.append("| 轮 | 指标 | prompt tokens | prefill | decode | 草稿命中 | 耗时 (s) |")
        md.append("|---:|---|---:|---:|---:|---:|---:|")
        per_round = {}
        for m in results[t].get("_detail", []):
            per_round.setdefault(m["tag"], []).append(m)
        for tag, ms in per_round.items():
            for i, m in enumerate(ms, 1):
                md.append(f"| {i} | {tag} | {m['prompt_tokens']} | "
                          f"{m['prefill']:.0f} | {m['decode']:.1f} | "
                          f"{m['draft_ok']}/{m['draft_n']} | {m['wall']:.1f} |")
        md.append("")

    md.append("## 怎么读这些数字\n")
    md.append("- **decode** 决定输出流畅度，受「显存专家槽 + RAM 专家预算」共同影响，RAM 预算尤其重要。")
    md.append("- **128K 上下文 decode** 是长 prompt 之后生成 512 token 的速度，长上下文才看这个。")
    md.append("- **prefill** 决定首字等待时间，走的是「专家流式 + CPU 分担」路径。")
    md.append("- **草稿命中** 是 DFlash2 投机解码的接受率，一般 70-90%。")
    md.append("- 短 prompt (<1.5K token) 的 prefill 会偏低：专家冷读有约 1.6 s 固定开销摊不开。")
    md.append("- 波动 > ±10 说明环境不干净：后台程序占提交量，或可用内存 <3 GiB。\n")

    md.append("## 复现\n")
    md.append("```bash")
    md.append("python bench_suite.py --tiers max mid light long --rounds 3   # 四档约 35 分钟")
    md.append("python bench_suite.py --tiers light --rounds 1   # 快速验证")
    md.append("```\n")
    md.append("脚本每档会自动 `stop → start → 测`，测试期间不要用网页聊天（会预热缓存）。\n")

    with open(args.out, "w", encoding="utf-8") as f:
        f.write("\n".join(md) + "\n")
    print(f"\n  Markdown 已写入: {args.out}")


if __name__ == "__main__":
    main()
