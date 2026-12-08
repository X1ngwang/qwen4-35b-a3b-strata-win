# Strata Qwen4-35B-A3B 复刻项目 — 交接文件

> 生成时间：2026-12-09 00:20
> 目标：在 Windows + RTX 3080 10GB 上，复刻 `Sisyphbaous-DT-Project/qwen4-35b-a3b-strata-4070laptop` 的性能（prefill 500→1000+ tok/s，上下文 128K→512K）
> 状态：所有权重/草稿包已备齐且 SHA 校验通过；卡在"用项目 profile 参数直接启动引擎"的适配阶段
> 接手模型请从第 6 节继续，前 5 节是已完成的事实，不要重复劳动

---

## 0. 用户诉求（最重要，别跑偏）

用户**不需要"能跑起来"**（llama.cpp 已经能跑：128K 上下文、40-45 tok/s、prefill ~500 tok/s）。
用户要的是**更优解**：项目的 prefill 1100-1600 tok/s、512K 上下文、DFlash2 草稿加速。

用户机器：**没有 WSL**。所以无法用项目的 `qwen4-start.cmd`（它是 WSL 包装器）1:1 复刻 Linux 路径。
必须在 **纯 Windows + 官方 Strata 引擎**上达成。

---

## 1. 硬件与软件环境（已确认）

| 项目 | 值 |
|---|---|
| GPU | NVIDIA RTX 3080 **10 GB**（sm_86，Ampere），驱动 610.88，CUDA 13.3 |
| RAM | 32 GB（tuning 时会吃到只剩 3.8 GB，非常卡） |
| OS | Windows 10 专业版 64 位 |
| E 盘 | 733 GB，剩约 179 GB |
| Strata Terminal | `C:\Users\<你的用户名>\AppData\Local\Strata\terminal\0.1.77\`（strata 0.2.29 / build 0.1.77） |
| Strata 引擎 | `C:\Users\<你的用户名>\AppData\Local\Strata\components\shapes\q4_lite\engine\0.1.77-windows-x86_64-cuda\strata.exe` |
| 关键 | **官方 0.1.77 引擎已合并项目用的大部分参数**（见第 5 节验证），无需自编译 |
| llama-server | 已停（WorkBuddy 已切云端），显存空闲，Strata 可独占 |

---

## 2. 已备齐的文件（全部 SHA 校验通过，勿重下）

### 2.1 模型主目录：`E:\model\-Qwen4str\models\qwen4-35b-a3b\`

⚠️ 注意路径是 `--data-dir E:\model\-Qwen4str` 时 Strata 内部自动拼的 `models\qwen4-35b-a3b\`。
之前踩过坑：把文件放在 `-Qwen4str\qwen4-35b-a3b\`（少 models\ 一层），Strata 看不见，触发重下。

| 文件 | 大小 | SHA256 | 状态 |
|---|---|---|---|
| `Qwen4-35B-A3B-UD-IQ4_XS-00001-of-00002.gguf` | 20.5 GB | `513d029c8c267ee07c9d6742dd9958629bb73d4046604524ce3a6734b813120c` | ✅ |
| `Qwen4-35B-A3B-UD-Q4_K_XL-00002-of-00002.gguf` | 11.5 GB | `419b93856e79a6f2338160d98d3b6b75042c57786af92c3010405b7b808dc4b4` | ✅ PLE/Engram 表（IQ4_NL，所有量化共用），文件名带 Q4_K_XL 但字节与 IQ4_XS-00002 相同 |
| `mmproj-BF16.gguf` | 0.9 GB | `db3ccef727493272bd338ca87a3e186caaf5fe442118de1c561f7e07ac15a70e` | ✅ 视觉投影器 |
| `trunk40-UD-IQ4_XS.gguf` | 19.9 GB | — | ✅ Strata 客户端自动生成（原手工版在 `E:\model\qwen4-35B-A3B\prepared\trunk40.gguf`） |
| `packs\qwen4-35b-a3b-ud-iq4_xs\` | 0.8 GB | — | ✅ Strata 自动生成（原手工版在 `prepared\pack-UD-IQ4_XS\`） |
| `expert-profile-40x256.bin` | 小 | `2d2b771d...` | ⚠️ 这是**均匀分布** profile，项目用的 `expert-profile-iq4.bin` 是 `719c1f94...`（实测热谱），见第 5 节 |
| `mtp-rt\` | 553 MB | — | ✅ 正确的 Qwen4 MTP（256 专家/2048/512），从原始 shard1 的 blk.40 提取 |
| `mtp-rt.done` + 三个 GGUF 的 `.done` | 小 | — | ✅ 已打标记，`--plan` 显示 `Nothing to download` |
| `dflash2-selector-q4.pack` | 222.7 MB | `5998c27230a728413d0011a3f9522ea9f856b1ccd8d7f078c4a3335b62ff008b` | ✅ 与项目逐字节一致 |
| `dflash2-q4_0.pack` | 405.4 MB | `0396fbc9a0569ec33e3890408491ccb1dc7e5c2fc5e771a58763293beed21d29` | ✅ 与项目逐字节一致 |

### 2.2 DFlash2 源文件与产物
位置：`E:\model\qwen4-35B-A3B\dflash2\`
- `model.safetensors` 790 MB，SHA `50dd263ecee4e8e8ec26c1a7c3d3b9630450305483c35cad2f4b60cb7ad3dc9d` ✅（HF 镜像源下载）
- `config.json` 2 KB，SHA `62812584d0cb5a1824a8141d7996cd546a97df952fe785a8e6e0c07e96a0801f` ✅
- 构建命令（已执行成功）：
  ```
  python tools/dflash2_pack.py model.safetensors config.json dflash2-q4_0.pack --q4_0
  python tools/dflash2_pack.py --convert-selector dflash2-q4_0.pack dflash2-selector-q4.pack
  ```

### 2.3 源文件备份（原始 GGUF，llama.cpp 兜底）
位置：`E:\model\qwen4-35B-A3B\`（53 GB），三个 GGUF SHA 全部正确，别删。

---

## 3. 项目的关键配置文件（已从 GitHub 抓取，原文记录）

### 3.1 `profiles/run-q4-512k.json`（普通审查版，日用档）
```json
{
  "exe": "@STRATA_ROOT@/build-q4lite/strata",
  "args": [
    "--pack", "@MODEL_ROOT@/pack-iq4-xs-40",
    "--native", "@MODEL_ROOT@/trunk-iq4-xs-40.gguf",
    "--native-dense-gguf", "@MODEL_ROOT@/trunk-iq4-xs-40.gguf",
    "--ple-gguf", "@MODEL_ROOT@/engram-iq4-nl.gguf",
    "--ple-io", "mmap",
    "--expert-profile", "@MODEL_ROOT@/expert-profile-iq4.bin",
    "--expert-cache", "1000",
    "--prefill", "2048",
    "--max-context", "524288",
    "--kv", "int8",
    "--kv-resident", "20480",
    "--kv-grow",
    "--vram-reserve-mib", "512",
    "--suffix-draft", "3",
    "--lookup-max-t", "8",
    "--draft-model", "@MODEL_ROOT@/dflash2-selector-q4.pack",
    "--draft-conf", "0.55",
    "--prompt-cache-tail",
    "--ram-keep-gib", "2",
    "--resident-budget-gib", "10.5",
    "--adapt-every", "12",
    "--adapt-swaps", "64",
    "--adapt-decay", "0.90"
  ],
  "gpu": [0], "host": "127.0.0.1", "port": 18086,
  "env": {
    "STRATA_NO_ARENA_THP": "1", "STRATA_DF2_HEAD": "native",
    "STRATA_PREFILL_LAYER_MAJOR": "1", "STRATA_PREFILL_LM_R": "vram",
    "STRATA_PREFILL_LM_TOKENS": "6144", "STRATA_PREFILL_LM_MARGIN_MIB": "112",
    "STRATA_PF_FUSED": "0", "STRATA_RESIDENT_PIN": "0",
    "STRATA_PF_HC_REGION": "1", "STRATA_EMB_REUSE_ACCOUNT": "1",
    "STRATA_QSA_STAGE_REUSE": "1", "STRATA_STAGER_CPUS": "3,7,9,13"
  },
  "tokenizer": "@MODEL_ROOT@/pack-iq4-xs-40/tokenizer",
  "drafting": "dflash2",
  "model_name": "Qwen4-35B-A3B-UD-IQ4_XS-DFlash2-512K",
  "dflash2": { "pack": "@MODEL_ROOT@/dflash2-selector-q4.pack", "family": "qwen4", "tap": "block-input" },
  "backend": "cuda",
  "vision": { "gpu": false, "threads": 8, "max_tokens": 300, "min_tokens": 8 }
}
```
（vision 段的路径指向 SC117 模型，我们没有，建议先删掉 vision 段）

### 3.2 `scripts/serve.sh` 的本质
```
python -u "$STRATA_ROOT/terminal/serve/server.py" --engine strata --config "$config" --host "$host" --port "$port"
```
**这个 `serve/server.py` 我们本地就有**：`C:\Users\<你的用户名>\AppData\Local\Strata\terminal\0.1.77\serve\server.py`
→ 所以 Windows 上可以直接调用，不需要 WSL，只要把 profile JSON 里的路径改成 Windows 路径。

### 3.3 项目实测数据（4070 Laptop 8GB，作为目标参考）
| 上下文 | 首字 | prefill tok/s | 生成 tok/s |
|---|---|---|---|
| 32K | 19.53 s | 1629 | 51.5 |
| 64K | 39.10 s | 1648 | 50.1 |
| 128K | 83.99 s | 1552 | 45.0 |
| 512K | 471.12 s | 1112 | 30.6 |

---

## 4. 踩过的坑（别重复）

1. **MTP 拉错源**：`mtp_fetch.py` 默认源是 `Qwen3.8-Flash-Next`（2560/640/512），Qwen4 需要 2048/512/256 → 启动报 `experts.txt geometry does not match`。正确做法：从原始 shard1 的 blk.40 用 `qwen4_mtp_rt.py --gguf shard1 --out mtp-rt --experts native` 提取（已做对）。
2. **HF 官方源返回坏文件**：shard1 下下来 SHA 是 `9ac1d6...`（非官方 `513d029c...`），校验失败转 `.bad`，无限重下。已用本地已校验文件 + `.done` 标记绕过。DFlash2 用 `hf-mirror.com` 镜像下，SHA 正确。
3. **路径少一层**：Strata 找 `models\qwen4-35b-a3b\`，不是 `-Qwen4str\qwen4-35b-a3b\`。
4. **tuning 是浪费**：Strata 客户端 `--tune quick` 会把 32GB RAM 吃到只剩 3.8GB，电脑极卡，且测的是默认参数不是项目的深度优化参数。**必须 `--tune skip` 或绕过客户端**。
5. **残留进程**：失败启动会留 `strata.exe` 占 6GB 内存，导致新启动卡在 `Waiting for the PC to be quiet`。用 PID 精确 kill（PowerShell `Get-CimInstance Win32_Process` 查，`Stop-Process -Id N -Force`；不要用 Git Bash 的 `taskkill /PID`，`/PID` 会被当路径）。

---

## 5. 引擎参数兼容性验证（重要）

用 `strata.exe --help` 逐项验证项目 profile 的 21 个参数：

✅ **支持（18 个）**：`--pack --native --native-dense-gguf --ple-gguf --ple-io --expert-profile --expert-cache --prefill --max-context --kv --kv-resident --kv-grow --suffix-draft --lookup-max-t --draft-model --draft-conf --prompt-cache-tail --ram-keep-gib --adapt-every --adapt-swaps`

❌ **不支持（3 个，需处理）**：
- `--vram-reserve-mib` → 引擎用别的机制（Strata 客户端自动设 `--vram-reserve-mib 960`，Windows WDDM 底线）。可省略或查实际 flag 名。
- `--resident-budget-gib` → 用引擎实际支持的 resident 相关参数替代（查 `--help | grep resident`）。
- `--adapt-decay` → 可省略（默认值）。

⚠️ 另外 profile 里 `--draft dflash2` 需要显式加（默认 `--draft mtp`）。引擎 help 显示：
`--draft mtp|dflash2  dflash2 needs --draft-model PACK (tools/dflash2_pack.py)`
`--draft-fallback mtp|none`

---

## 6. 待办（接手从这里开始）

### 6.1 获取正确的 expert-profile-iq4.bin
项目 `profiles/q4/expert-profile-iq4.bin`，SHA `719c1f94a24abb31675fc58e7212624dfa2b0334be3c1b82a2c101a2b35b78c5`。
- 选项 A：从 GitHub raw 下载：`https://raw.githubusercontent.com/Sisyphbaous-DT-Project/qwen4-35b-a3b-strata-4070laptop/main/profiles/q4/expert-profile-iq4.bin`
- 选项 B：继续用现有的 `expert-profile-40x256.bin`（均匀分布，可能性能略差但能跑）
- 建议先试 A，校验 SHA 后放到模型目录。

### 6.2 写 Windows 版 profile JSON
基于 3.1 的原文，做这些修改：
- `exe` → `C:\\Users\\<你的用户名>\\AppData\\Local\\Strata\\components\\shapes\\q4_lite\\engine\\0.1.77-windows-x86_64-cuda\\strata.exe`
- `@MODEL_ROOT@` → `E:\\model\\-Qwen4str\\models\\qwen4-35b-a3b`
- `pack` → 实际的 `packs\qwen4-35b-a3b-ud-iq4_xs`
- `native` → 实际的 `trunk40-UD-IQ4_XS.gguf`
- `ple-gguf` → `Qwen4-35B-A3B-UD-Q4_K_XL-00002-of-00002.gguf`
- `expert-profile` → 6.1 的文件
- `draft-model` → `dflash2-selector-q4.pack`
- `tokenizer` → pack 目录下的 tokenizer
- 删掉不支持的 3 个参数，加 `"--draft", "dflash2", "--draft-fallback", "mtp"`
- 删掉 vision 段（没有 SC117 模型）
- `port` 建议先用 18086（项目同款）

### 6.3 直接启动引擎（绕过客户端 tuning）
```powershell
$env:PYTHONPATH = "C:\Users\<你的用户名>\AppData\Local\Strata\terminal\0.1.77"
& "C:\Users\<你的用户名>\AppData\Local\Strata\terminal\0.1.77\python\python.exe" `
  -u "C:\Users\<你的用户名>\AppData\Local\Strata\terminal\0.1.77\serve\server.py" `
  --engine strata --config "<6.2 生成的 profile 路径>" --host 127.0.0.1 --port 18086
```
先加 `--plan` 或看 server.py 是否有 dry-run 选项验证配置。

### 6.4 验证与调优
1. 启动后查 `http://127.0.0.1:18086/health`（API key 可选）
2. 查引擎日志：VRAM 占用、专家槽数、KV resident 是否生效、DFlash2 是否加载
3. 用短 prompt 测 prefill 速度，对比 llama 的 ~500 tok/s
4. 若 512K OOM：降到 256K 或 128K，调 `--kv-resident`（最小 20480）
5. 若 DFlash2 启动失败：用 `--draft-fallback mtp` 退化到 MTP

### 6.5 风险提示
- 项目靠"跨块续驻"补丁把重复 KV 搬运从 657 GiB 降到 220 GiB，**官方引擎没这个补丁** → 512K 首字可能远慢于项目的 471 秒
- 项目是 8GB 卡，你是 10GB，显存更宽裕，可适当加大 `--expert-cache`
- `--expert-cache 1000`（项目值）在 10GB 卡上应能容纳更多专家，可试 1200-1500

---

## 7. 关键文件速查

| 用途 | 路径 |
|---|---|
| 交接文件（本文件） | `E:\stratra\STRATA_QWEN4_HANDOFF.md` |
| 会话记录（前一版） | `E:\stratra\STRATA_QWEN4_SESSION.md` |
| 工作日志 | `E:\stratra\.workbuddy\memory\2026-12-08.md` |
| 桌面启动 bat（当前仍是 Strata 客户端版，含 tune skip 改法） | `E:\新建文件夹 (2)\启动Strata-Qwen4.bat` |
| Strata tools | `C:\Users\<你的用户名>\AppData\Local\Strata\terminal\0.1.77\tools\` |
| Strata serve | `C:\Users\<你的用户名>\AppData\Local\Strata\terminal\0.1.77\serve\server.py` |
| 原始 GGUF | `E:\model\qwen4-35B-A3B\` |
| 预处理产物（手工版） | `E:\model\qwen4-35B-A3B\prepared\` |
| Strata 模型目录 | `E:\model\-Qwen4str\models\qwen4-35b-a3b\` |
| DFlash2 源与产物 | `E:\model\qwen4-35B-A3B\dflash2\` |

---

## 8. 一句话交接

权重、预处理、DFlash2 草稿包（SHA 与项目逐字节一致）全部就位；官方 0.1.77 引擎支持项目 18/21 参数；**剩下的核心工作是：下载 expert-profile-iq4.bin → 写 Windows 版 profile JSON → 用 serve/server.py 直接启动 → 实测并调 512K**。不要再用 Strata 客户端的 tuning（浪费且南辕北辙）。
