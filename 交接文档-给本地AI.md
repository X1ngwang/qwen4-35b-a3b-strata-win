# Strata Qwen4 项目维护交接

> 给接手这个项目的 AI：你大概是个 35B-A3B，本地跑，能力有限。
> 这份文档按"你该做什么、按什么顺序、什么别碰"来写。**先读完再动手。**
> 真实参数和原理见 `README.md`，这里是操作手册。

---

## 0. 一句话现状

Qwen4-35B-A3B 已经跑起来了，官方 Strata 0.1.77 引擎，纯 Windows，256K 上下文 + DFlash2。
三档预设实测可用，桌面有快捷方式。**不要重新调参，除非用户明确要求。**

---

## 1. 最重要的三条铁律

### 铁律 1：显存预留只在启动时生效

Strata **不会**像 llama.cpp 那样显存不够时卸载 MoE 降速。它的显存是启动时一次性规划的，
运行中不会重新分配。显存被抢 → 引擎直接退出（`the GPU ran out of memory`）。

所以：
- 用户要玩重的游戏 → **必须先停模型**，不能边跑边玩
- 想改 `--vram-reserve-mib` → 必须重启才生效
- 引擎唯一的兜底是"启动失败时去掉 DFlash2 再试一次"，别指望它

### 铁律 2：一次只能跑一个档位

显存独占。切换档位的正确顺序是 **先停旧的，再启新的**。
`strata-tier.bat` 已经自动做了这件事，**不要绕过它直接起 server.py**。

### 铁律 3：别用 Strata 客户端的 `--tune`

它会把 32 GB 内存吃到只剩 3.8 GB，机器会非常卡，而且测的是默认参数、不是我们调好的参数。
要调参就直接改 `profiles/*.json` 然后重启。

---

## 2. 日常操作

### 启动 / 切换档位

```bat
E:\stratra\strata-tier.bat max      :: 全力，显存全给模型
E:\stratra\strata-tier.bat mid      :: 中速，桌面+浏览器+向日葵
E:\stratra\strata-tier.bat light    :: 轻量，能玩明日方舟
E:\stratra\strata-tier.bat stop     :: 停止
```

或者双击桌面 `E:\新建文件夹 (2)` 里的快捷方式。

**启动要等 60-90 秒**，期间机器会卡（引擎在把专家读进内存），这是正常的，别以为失败了。
看到这行才算好：
```
ready: http://127.0.0.1:18086/v1  (OpenAI: /v1/chat/completions, ...)
```

### 确认服务活着

```bash
nvidia-smi --query-gpu=memory.used --format=csv,noheader
curl -s --noproxy '*' http://127.0.0.1:18086/v1/models
```

### 端口对应表

| 档位 | 端口 | 显存空闲 | prefill | decode |
|---|---|---|---|---|
| max | 18086 | 699 MiB | 2311 | 112.6 |
| mid | 18086 | 1895 MiB | 2245 | 82.6 |
| light | 18086 | 2527 MiB | 2218 | 76.2 |

---

## 3. 进程管理（重要，容易搞错）

### 查谁在跑

```powershell
Get-CimInstance Win32_Process | Where-Object {$_.Name -eq 'strata.exe' -or ($_.Name -eq 'python.exe' -and $_.CommandLine -match 'server.py')} | Select-Object ProcessId,Name,CreationDate
```

### 精确杀掉

```powershell
Stop-Process -Id <PID> -Force
```

### 三个坑

1. **不要用 Git Bash 的 `taskkill /PID`** —— `/PID` 会被当成路径，报错。
   用 PowerShell 的 `Stop-Process -Id N -Force`。
2. **失败的启动会留下僵尸 strata.exe**（占 6-8 GB 内存），导致下次启动卡在
   `Waiting for the PC to be quiet`。启动前先确认没有残留。
3. **后台任务显示 exit 127 不是故障** —— 那是被我们主动 kill 的正常结果。
   看到这个别慌，去查端口和进程是否还在。

---

## 4. 共享显存 3.5 GB 是正常的

用户可能会问"共享显存怎么占了 3.5G"。
**这是 Strata 自己的 pinned KV 内存，不是游戏、也不是溢出。**

256K 上下文的 KV 会流式存到系统内存，Windows WDDM 把这块显示为"共享显存"。
日志里有 `KV streaming: 99.51% of block reads hit VRAM` 说明工作正常。

查是谁占的：
```powershell
Get-Counter '\GPU Process Memory(*)\Shared Usage' | ForEach-Object { $_.CounterSamples | Where-Object {$_.CookedValue -gt 50MB} | Select-Object InstanceName,CookedValue }
```
`InstanceName` 里的 `pid_NNNN` 对应进程号，用 `Get-Process -Id NNNN` 查名字。

---

## 5. 常见故障和处理

### 启动报 `experts.txt geometry does not match`

MTP 拉错源了。`mtp_fetch.py` 默认源是 `Qwen3.8-Flash-Next`（2560/640/512），
Qwen4 需要 2048/512/256。

正确做法是从原始 shard1 的 blk.40 提取：
```
tools/qwen4_mtp_rt.py --gguf <shard1> --out mtp-rt --experts native
```

### 启动触发重新下载模型

Strata 找的是 `<data-dir>/models/<model>/`，不是 `<data-dir>/<model>/`。
少一层 `models\` 它就看不见文件，会重下。

**另外 HF 官方源可能返回坏文件**（shard1 的 SHA 变成 `9ac1d6...` 而非官方 `513d029c...`），
校验失败转 `.bad` 后会无限重下。确认文件在正确位置、`.done` 标记齐全。

### 引擎无提示退出（exit 0xC0000409）

Windows 页面文件太小。引擎警告过 commit limit。
**建议用户把页面文件设为"系统托管"或 RAM 大小**（控制面板 → 系统 → 高级 → 虚拟内存）。

### 长 prompt 的 prefill 明显变慢

看引擎日志有没有这行：
```
WARNING: N of N lendable slots (100%) will read their experts from the pack during a long prompt
```
说明借出槽的专家没进 RAM，要读 SSD。可以调大 `--resident-budget-gib`，
但注意引擎会按可用内存自动封顶（实测约 9 GiB），设太大没用。

### 短 prompt 测速数字很难看

正常。少于 1.5K token 时 prefill 只有 100-600 tok/s，因为专家冷读的固定开销
（约 1.6 秒）摊不开。**测速要用长 prompt（3K+ token）才有意义。**

---

## 6. 想改参数时

### 改哪个文件

`E:\stratra\profiles\run-q4-256k-{max,mid,light}.json`

### 常见调整

| 想要 | 改什么 |
|---|---|
| 显存多留点给游戏 | 调大 `--vram-reserve-mib`，同时调小 `--expert-cache` |
| 模型更快 | 调大 `--expert-cache`（更多专家进显存），调小 `--vram-reserve-mib` |
| 上下文更长 | `--max-context`，但**超过 262144 需要 rope 缩放，质量会下降** |
| RAM 驻留更多专家 | `--resident-budget-gib`（引擎会按可用内存封顶） |

### 改了必须重启

参数都是启动时读的。改完停服务再启。

### 怎么验证没搞坏

```bash
# 看引擎有没有 WARNING / out of memory
grep -E "WARNING|out of memory" E:/stratra/logs/engine-<档位>.log | tail
# 看显存空闲
grep "free with everything" E:/stratra/logs/engine-<档位>.log | tail -1
```
`free with everything` 那行的数字必须 **大于 0**，且大于你要留的量。

---

## 7. 文件位置速查

| 用途 | 路径 |
|---|---|
| 三档预设 | `E:\stratra\profiles\run-q4-256k-{max,mid,light}.json` |
| 档位切换器 | `E:\stratra\strata-tier.bat` |
| 桌面快捷方式 | `E:\新建文件夹 (2)\Strata-*.lnk` |
| 图标 | `E:\stratra\icons\` |
| 引擎日志 | `E:\stratra\logs\engine-<档位>.log` |
| 服务标准输出 | `E:\stratra\logs\<档位>-stdout.log` |
| 模型文件 | `E:\model\-Qwen4str\models\qwen4-35b-a3b\` |
| 运行包 | `E:\model\-Qwen4str\packs\qwen4-35b-a3b-ud-iq4_xs\` |
| Strata 安装 | `C:\Users\<你的用户名>\AppData\Local\Strata\terminal\0.1.77\` |
| 引擎二进制 | `C:\Users\<你的用户名>\AppData\Local\Strata\components\shapes\q4_lite\engine\0.1.77-windows-x86_64-cuda\strata.exe` |
| 原理与数据 | `E:\stratra\README.md` |
| 接入指南 | `E:\stratra\接入指南.md` |

---

## 8. 什么别做

- ❌ 别用 Strata 客户端的 `--tune`
- ❌ 别绕过 `strata-tier.bat` 直接起 server.py（会漏掉"先停旧的"）
- ❌ 别删 `E:\model\qwen4-35B-A3B\`（53 GB 原始 GGUF，llama.cpp 兜底要用）
- ❌ 别删 `E:\model\-Qwen4str\models\qwen4-35b-a3b\` 里的 `.done` 标记（删了会触发重下）
- ❌ 别把上下文设超过 262144 又不配 rope 缩放（质量会掉）
- ❌ 别在模型运行时启动吃显存的程序（会崩引擎，不是降速）
- ❌ 别把 `--expert-cache` 调得太大却不管 `--vram-reserve-mib`（会 OOM）

---

## 9. GitHub

仓库：`https://github.com/<你的账号>/qwen4-35b-a3b-strata-win`（私有）

**注意：git push 走代理经常 502**，当时是用 GitHub API 逐文件上传的。
如果你要推送，遇到 502 就改用 API，或让用户检查代理。

账号实际是 `<你的账号>`（从 Windows 凭据管理器读到的），不是 `<你的账号>`。
