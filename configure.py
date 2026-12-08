#!/usr/bin/env python3
"""从 profiles.template/ 生成本地 profiles/（填入真实路径）。

仓库里只放占位符模板，本地路径不入库 —— 避免泄露用户名和目录结构。

用法:
    python configure.py                      # 自动探测
    python configure.py --check              # 只检查，不写
    python configure.py --strata-terminal D:\\... --model-dir D:\\... --pack-dir D:\\...

占位符:
    <STRATA_ENGINE>   引擎目录（含 strata.exe）
    <MODEL_DIR>       模型目录（含 trunk40 / expert-profile / dflash2 pack / draft_vocab）
    <PACK_DIR>        运行包目录（含 dense.bin / tokenizer）
    <LOG_DIR>         日志输出目录
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
TPL = os.path.join(ROOT, "profiles.template")
OUT = os.path.join(ROOT, "profiles")


def find_strata_terminal():
    """在 %LOCALAPPDATA%\\Strata\\terminal\\ 下找含 serve/server.py 的版本目录。"""
    base = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Strata", "terminal")
    if not os.path.isdir(base):
        return None
    cands = [d for d in glob.glob(os.path.join(base, "*"))
             if os.path.isfile(os.path.join(d, "serve", "server.py"))]
    if not cands:
        return None
    # 版本号最高的排最后，取最后一个
    def key(p):
        name = os.path.basename(p)
        parts = []
        for x in name.replace("-", ".").split("."):
            parts.append(int(x) if x.isdigit() else 0)
        return parts
    return sorted(cands, key=key)[-1]


def find_engine(terminal):
    """从 terminal 版本号推引擎目录。"""
    ver = os.path.basename(terminal)
    base = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Strata",
                        "components", "shapes", "q4_lite", "engine")
    if not os.path.isdir(base):
        return None
    # 优先同名版本，其次任何含 strata.exe 的目录
    exact = os.path.join(base, f"{ver}-windows-x86_64-cuda")
    if os.path.isfile(os.path.join(exact, "strata.exe")):
        return exact
    for d in sorted(glob.glob(os.path.join(base, "*")), reverse=True):
        if os.path.isfile(os.path.join(d, "strata.exe")):
            return d
    return None


def prompt(label, default, must_contain=None):
    while True:
        v = input(f"{label}\n  [{default}] > ").strip() or default
        v = os.path.normpath(v)
        if not os.path.isdir(v):
            print(f"  [x] 不是目录: {v}")
            continue
        if must_contain:
            missing = [f for f in must_contain if not os.path.isfile(os.path.join(v, f))]
            if missing:
                print(f"  [x] 缺少文件: {', '.join(missing)}")
                continue
        return v


def main():
    ap = argparse.ArgumentParser(description="从模板生成本地 profiles")
    ap.add_argument("--strata-terminal", help="Strata terminal 目录（含 serve/server.py）")
    ap.add_argument("--engine-dir", help="引擎目录（含 strata.exe）")
    ap.add_argument("--model-dir", help="模型目录（含 trunk40*.gguf 等）")
    ap.add_argument("--pack-dir", help="运行包目录（含 dense.bin 和 tokenizer）")
    ap.add_argument("--log-dir", help="日志目录（默认 <项目>/logs）")
    ap.add_argument("--check", action="store_true", help="只检查环境，不写文件")
    args = ap.parse_args()

    print("=" * 70)
    print("  Strata Qwen4 配置生成")
    print("=" * 70)

    terminal = args.strata_terminal or find_strata_terminal()
    if not terminal:
        print("[x] 找不到 Strata 安装目录（%LOCALAPPDATA%\\Strata\\terminal\\）")
        sys.exit(1)
    print(f"  terminal : {terminal}")

    engine = args.engine_dir or find_engine(terminal)
    if not engine or not os.path.isfile(os.path.join(engine, "strata.exe")):
        print("[x] 找不到引擎目录（含 strata.exe）")
        sys.exit(1)
    print(f"  engine   : {engine}")

    model_dir = args.model_dir
    if not model_dir:
        model_dir = prompt("\n模型目录（含 trunk40-UD-IQ4_XS.gguf、expert-profile-iq4.bin、"
                           "dflash2-selector-q4.pack、draft_vocab.bin）",
                           "", ["trunk40-UD-IQ4_XS.gguf", "expert-profile-iq4.bin",
                                "dflash2-selector-q4.pack", "draft_vocab.bin"])
    print(f"  model    : {model_dir}")

    pack_dir = args.pack_dir
    if not pack_dir:
        pack_dir = prompt("\n运行包目录（含 dense.bin 和 tokenizer/）",
                          "", ["dense.bin"])
    if not os.path.isdir(os.path.join(pack_dir, "tokenizer")):
        print(f"  [x] 运行包目录缺 tokenizer/: {pack_dir}")
        sys.exit(1)
    print(f"  pack     : {pack_dir}")

    log_dir = args.log_dir or os.path.join(ROOT, "logs")
    os.makedirs(log_dir, exist_ok=True)
    print(f"  logs     : {log_dir}")

    if args.check:
        print("\n  [--check] 环境检查通过，未写文件。")
        return

    os.makedirs(OUT, exist_ok=True)
    # JSON 里反斜杠要转义；统一用正斜杠，Windows 和引擎都接受，最省事
    sub = {k: v.replace("\\", "/") for k, v in {
        "<STRATA_ENGINE>": engine,
        "<MODEL_DIR>": model_dir,
        "<PACK_DIR>": pack_dir,
        "<LOG_DIR>": log_dir,
    }.items()}
    print()
    n = 0
    for f in sorted(os.listdir(TPL)):
        if not f.endswith(".json"):
            continue
        txt = open(os.path.join(TPL, f), encoding="utf-8").read()
        for k, v in sub.items():
            txt = txt.replace(k, v)
        # 校验 JSON 合法
        try:
            json.loads(txt)
        except json.JSONDecodeError as e:
            print(f"  [x] {f}: JSON 非法 {e}")
            continue
        # 校验没有残留占位符
        leftover = [k for k in sub if k in txt]
        if leftover:
            print(f"  [x] {f}: 残留占位符 {leftover}")
            continue
        open(os.path.join(OUT, f), "w", encoding="utf-8").write(txt)
        print(f"  [ok] {f}")
        n += 1

    print(f"\n  生成 {n} 个配置到 {OUT}")
    print("  现在可以启动：strata-tier.bat mid")


if __name__ == "__main__":
    main()
