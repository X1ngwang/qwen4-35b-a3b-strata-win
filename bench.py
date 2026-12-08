#!/usr/bin/env python3
"""Qwen4-35B-A3B / Strata 基准测试

用法:
    python bench.py                      # 测当前档位（自动探测端口）
    python bench.py --port 18087         # 指定端口
    python bench.py --tier max           # 指定档位（自动映射端口）
    python bench.py --quick              # 快速版（只测 3.5K / 8.7K）
    python bench.py --sizes 1000 4000 16000
    python bench.py --out results.md     # 输出 Markdown 表格

输出会同时打印到终端（适合截图）并可选写入 Markdown 文件。

注意:
  * 短 prompt (<1.5K token) 的 prefill 会偏低 —— 专家冷读的固定开销约 1.6 s 摊不开。
    要看真实 prefill 能力请用 3K+ token 的档位。
  * 每档之间会自动插入一次 warmup，避免首个请求的冷启动污染数据。
  * 用服务端返回的 timings 字段，比自己掐表准。
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import subprocess
import sys
import time
import urllib.error
import urllib.request

# All three tiers share ONE port, so a client sees a single provider.
# Model names stay distinct per tier.
PORT = 18086
TIERS = {
    "max":   (PORT, "Qwen4-35B-A3B-UD-IQ4_XS-256K-MAX"),
    "mid":   (PORT, "Qwen4-35B-A3B-UD-IQ4_XS-256K-MID"),
    "light": (PORT, "Qwen4-35B-A3B-UD-IQ4_XS-256K-LIGHT"),
}

# 合成语料：重复同一段技术文本，token 数大致线性，可复现
BASE = ("请详细解释一下分布式系统中的一致性哈希算法，包括虚拟节点、"
        "节点增删时的数据迁移、以及它与普通取模哈希的区别。")

SIZES = {
    "1.2K":  40,
    "3.5K":  120,
    "8.7K":  300,
    "17K":   600,
    "35K":   1200,
    "70K":   2400,
    "140K":  4800,
}


def no_proxy():
    """本机回环不要走代理，否则会失败。"""
    for k in ("http_proxy", "https_proxy", "HTTP_PROXY", "HTTPS_PROXY"):
        os.environ.pop(k, None)
    os.environ["NO_PROXY"] = "127.0.0.1,localhost"


def detect_port():
    """探测服务是否在跑，并从模型名推断当前档位。"""
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/v1/models", timeout=3) as r:
            data = json.load(r)
    except Exception:
        return None, None
    for m in data.get("data", []):
        mid = (m.get("id") or "").upper()
        for tier in TIERS:
            if mid.endswith("-" + tier.upper()):
                return tier, PORT
    return "unknown", PORT


def gpu_info():
    try:
        r = subprocess.run(
            ["nvidia-smi", "--query-gpu=name,memory.total",
             "--format=csv,noheader"],
            capture_output=True, text=True, timeout=15)
        return r.stdout.strip().splitlines()[0] if r.stdout.strip() else "unknown"
    except Exception:
        return "unknown"


def ram_info():
    try:
        import ctypes
        class MEMORYSTATUSEX(ctypes.Structure):
            _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                        ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                        ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                        ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                        ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
        m = MEMORYSTATUSEX(); m.dwLength = ctypes.sizeof(m)
        ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
        return f"{m.ullTotalPhys / 1024**3:.1f} GB"
    except Exception:
        return "unknown"


def cpu_info():
    try:
        r = subprocess.run(
            ["powershell", "-NoProfile", "-Command",
             "(Get-CimInstance Win32_Processor).Name"],
            capture_output=True, text=True, timeout=15)
        return r.stdout.strip() or "unknown"
    except Exception:
        return "unknown"


def preflight(port):
    """测前检查：有没有别的进程在抢 GPU / CPU / 内存。"""
    import ctypes
    warns = []

    # 1) GPU 上是否有第二个模型引擎
    try:
        r = subprocess.run(
            ["powershell", "-NoProfile", "-Command",
             "(Get-Counter '\\GPU Process Memory(*)\\Local Usage').CounterSamples | "
             "Where-Object {$_.CookedValue -gt 300MB} | "
             "ForEach-Object { if ($_.InstanceName -match 'pid_(\\d+)_') { "
             "$p = Get-Process -Id $matches[1] -ErrorAction SilentlyContinue; "
             "if ($p) { \"$($p.ProcessName)|$([math]::Round($_.CookedValue/1MB,0))\" } } }"],
            capture_output=True, text=True, timeout=30)
        for line in r.stdout.strip().splitlines():
            if "|" not in line:
                continue
            name, mb = line.split("|", 1)
            if name.lower() not in ("strata",) and int(mb) > 300:
                warns.append(f"GPU 上有其他大进程: {name} ({mb} MB)")
    except Exception:
        pass

    # 2) CPU 占用（专家池靠 CPU 算，被占会掉速）
    try:
        r = subprocess.run(
            ["powershell", "-NoProfile", "-Command",
             "(Get-Counter '\\Processor(_Total)\\% Processor Time').CounterSamples[0].CookedValue"],
            capture_output=True, text=True, timeout=20)
        cpu = float(r.stdout.strip() or 0)
        if cpu > 35:
            warns.append(f"CPU 占用 {cpu:.0f}%（专家池靠 CPU 算，会掉速）")
    except Exception:
        pass

    # 3) 可用内存
    try:
        r = subprocess.run(
            ["powershell", "-NoProfile", "-Command",
             "[math]::Round((Get-CimInstance Win32_OperatingSystem).FreePhysicalMemory/1MB,1)"],
            capture_output=True, text=True, timeout=20)
        free = float(r.stdout.strip() or 0)
        if free < 4:
            warns.append(f"可用内存仅 {free:.1f} GB（专家驻留需要内存）")
    except Exception:
        pass

    if warns:
        print("\n  [!] 环境不干净，测速会偏低：")
        for w in warns:
            print(f"      - {w}")
        print("      建议：停掉其他占 GPU/CPU/内存的程序后重测。")
        print("      继续测也可以，但数字不能代表独占性能。\n")
    else:
        print("\n  [ok] 环境检查通过：GPU/CPU/内存无明显争用")
    return warns


def request(port, model, prompt, max_tokens, timeout):
    body = json.dumps({
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "max_tokens": max_tokens,
        "temperature": 0,
        "stream": False,
    }).encode()
    req = urllib.request.Request(
        f"http://127.0.0.1:{port}/v1/chat/completions",
        data=body, headers={"Content-Type": "application/json"})
    t0 = time.time()
    with urllib.request.urlopen(req, timeout=timeout) as r:
        d = json.load(r)
    return time.time() - t0, d


def main():
    ap = argparse.ArgumentParser(description="Qwen4-35B-A3B / Strata 基准测试")
    ap.add_argument("--port", type=int, help="服务端口（默认自动探测）")
    ap.add_argument("--tier", choices=list(TIERS), help="档位（自动映射端口和模型名）")
    ap.add_argument("--quick", action="store_true", help="只测 3.5K / 8.7K")
    ap.add_argument("--sizes", nargs="+", help="自定义 token 数，如 1000 4000 16000")
    ap.add_argument("--gen", type=int, default=256, help="每档生成 token 数（默认 256）")
    ap.add_argument("--out", help="输出 Markdown 文件路径")
    ap.add_argument("--timeout", type=int, default=3600, help="单次请求超时秒数")
    ap.add_argument("--cold", action="store_true",
                    help="冷启动模式：不 warmup，且每档 prompt 互不相同（不命中 prompt cache）。"
                         "要先重启引擎才真正冷：strata-tier.bat stop 然后启动。")
    args = ap.parse_args()

    no_proxy()

    # 解析档位 / 端口 / 模型名
    port = args.port or PORT
    if args.tier:
        tier = args.tier
        model = TIERS[tier][1]
    else:
        tier, _ = detect_port()
        if not tier:
            sys.exit("[!] 没有探测到运行中的 Strata 服务。\n"
                     "    先启动：strata-tier.bat mid")
        if tier == "unknown":
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/v1/models", timeout=5) as r:
                    model = json.load(r)["data"][0]["id"]
            except Exception:
                sys.exit(f"[!] 无法从端口 {port} 读取模型名")
        else:
            model = TIERS[tier][1]

    # 选择档位
    if args.sizes:
        plan = [(f"{int(s)/1000:.1f}K", max(1, int(s) // 30)) for s in args.sizes]
    elif args.quick:
        plan = [(k, SIZES[k]) for k in ("3.5K", "8.7K")]
    else:
        plan = list(SIZES.items())

    gpu = gpu_info()
    ram = ram_info()
    cpu = cpu_info()

    print("=" * 74)
    print("  Qwen4-35B-A3B 基准测试  |  Strata 引擎")
    print("=" * 74)
    print(f"  档位      : {tier}  (port {port})")
    print(f"  模型      : {model}")
    print(f"  GPU       : {gpu}")
    print(f"  CPU       : {cpu}")
    print(f"  RAM       : {ram}")
    print(f"  生成 token: {args.gen}")
    print("=" * 74)

    preflight(port)

    # warmup：首个请求要冷读专家，会污染数据。--cold 模式跳过它。
    if args.cold:
        print("\n  [cold] 跳过 warmup；每档用不同 prompt，不命中 prompt cache")
        print("  [cold] 提醒：引擎若已跑过一阵，专家缓存是热的。")
        print("         要真正冷启动，先 strata-tier.bat stop 再启动本档位。")
    else:
        print("\n  warmup ...", end="", flush=True)
        try:
            request(port, model, BASE, 32, args.timeout)
            print(" ok")
        except Exception as e:
            sys.exit(f"\n[!] warmup 失败: {e}\n    确认服务在跑：curl --noproxy '*' "
                     f"http://127.0.0.1:{port}/v1/models")
        time.sleep(2)

    rows = []
    print(f"\n  {'上下文':>8} {'prefill':>12} {'decode':>12} {'草稿命中':>12} {'首字':>9} {'总耗时':>9}")
    print("  " + "-" * 68)

    for i, (label, mult) in enumerate(plan):
        # 冷启动模式：每档加唯一前缀，避免 prompt cache 命中
        prompt = BASE * mult
        if args.cold:
            prompt = f"[bench-cold-{i}-{int(time.time())}]\n" + prompt
        try:
            wall, d = request(port, model, prompt, args.gen, args.timeout)
        except Exception as e:
            print(f"  {label:>8} {'FAILED':>12}  {str(e)[:40]}")
            continue
        u = d.get("usage") or {}
        t = d.get("timings") or {}
        pt = u.get("prompt_tokens", 0)
        ct = u.get("completion_tokens", 0)
        pps = t.get("prompt_per_second", 0) or 0
        dps = t.get("predicted_per_second", 0) or 0
        dn = t.get("draft_n", 0) or 0
        da = t.get("draft_n_accepted", 0) or 0
        ttft = (pt / pps) if pps else 0
        hit = f"{da}/{dn}" if dn else "-"
        print(f"  {label:>8} {pps:>10.0f}/s {dps:>10.1f}/s {hit:>12} "
              f"{ttft:>7.2f}s {wall:>7.1f}s")
        rows.append({
            "label": label, "prompt_tokens": pt, "gen_tokens": ct,
            "prefill": pps, "decode": dps, "draft": hit,
            "ttft": ttft, "wall": wall,
        })
        time.sleep(1)

    if not rows:
        sys.exit("\n[!] 没有成功的测试")

    # 汇总
    best_pf = max(r["prefill"] for r in rows)
    best_dc = max(r["decode"] for r in rows)
    print("  " + "-" * 68)
    print(f"  最佳 prefill : {best_pf:.0f} tok/s")
    print(f"  最佳 decode  : {best_dc:.1f} tok/s")
    print("=" * 74)

    if args.out:
        md = []
        md.append("# Qwen4-35B-A3B 基准测试结果\n")
        md.append(f"- **档位**：`{tier}`（端口 {port}）")
        md.append(f"- **模型**：`{model}`")
        md.append(f"- **GPU**：{gpu}")
        md.append(f"- **CPU**：{cpu}")
        md.append(f"- **RAM**：{ram}")
        md.append(f"- **引擎**：Strata 0.1.77（Windows CUDA），256K 上下文 + DFlash2 投机解码")
        md.append(f"- **每档生成**：{args.gen} token")
        if args.cold:
            md.append("- **模式**：冷启动（无 warmup，每档 prompt 唯一，不命中 prompt cache）")
        md.append("")
        md.append("| 上下文 | prompt tokens | prefill (tok/s) | decode (tok/s) | 草稿命中 | 首字 (s) | 总耗时 (s) |")
        md.append("|---|---:|---:|---:|---:|---:|---:|")
        for r in rows:
            md.append(f"| {r['label']} | {r['prompt_tokens']} | {r['prefill']:.0f} | "
                      f"{r['decode']:.1f} | {r['draft']} | {r['ttft']:.2f} | {r['wall']:.1f} |")
        md.append("")
        md.append(f"**最佳 prefill {best_pf:.0f} tok/s，最佳 decode {best_dc:.1f} tok/s**\n")
        md.append("> 短 prompt (<1.5K token) 的 prefill 偏低 —— 专家冷读的固定开销约 1.6 s 摊不开。")
        md.append("> 复现：`python bench.py --tier " + tier + "`")
        with open(args.out, "w", encoding="utf-8") as f:
            f.write("\n".join(md) + "\n")
        print(f"\n  Markdown 已写入: {args.out}")


if __name__ == "__main__":
    main()
