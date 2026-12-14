# Strata Qwen4 项目维护交接

> 给接手这个项目的 AI：你大概是个 35B-A3B，本地跑，能力有限。
> 这份文档按"你该做什么、按什么顺序、什么别碰"来写。**先读完再动手。**
> 真实参数和原理见 `README.md`，这里是操作手册。

---

## 0. 一句话现状

Qwen4-35B-A3B 已经跑起来了，官方 Strata 0.1.77 引擎，纯 Windows，DFlash2 投机解码。
四档预设实测可用，桌面有快捷方式（图标在 `E:\stratra\icons\`）：

| 档位 | 上下文 | 定位 | 配置文件 |
|---|---|---|---|
| max | 256K | 极限档，显存全给模型 | `profiles\run-q4-256k-max.json` |
| mid | 256K | 日常主力 | `profiles\run-q4-256k-mid.json` |
| light | 256K | 挂游戏 | `profiles\run-q4-256k-light.json` |
| **long** | **512K**（yarn ×2） | 贴超长文档，性能可以让 | `profiles\run-q4-512k-long.json` |

**不要重新调参，除非用户明确要求。** 参数全表和今天的改动见 `参数与优化方案-20261213.md`，
各档显存 / 内存总占用见 `各档位资源占用.md`。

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

### 铁律 4：decode 突然变慢 → 先查专家 RAM 预算，不是显存

引擎按启动时的 Windows 剩余提交量决定专家 RAM 预算：
`预算 = min(可用 RAM, 可用 commit) − 余量(2.5 GiB) − 0.25 GiB`。
预算被砍时，没进 RAM 的专家**每个 token 都从 SSD 硬读**，decode 直接腰斩。

查日志这一行（越大越好，13~14 GiB 是满的）：

```
FileExpertSource: RAM budget 14.00 GiB: 7560 of the 13.27 GiB of experts the GPU cache does not hold
```

| 看到的预算 | 原因 |
|---|---|
| 0.2 GiB | 切档太快，旧引擎内存还没释放（`strata-tier.bat` 已加等待，**别删**） |
| 4–5 GiB | 后台程序占着提交量（放视频、浏览器） |
| 6–9 GiB | 后台太多，或者页面文件被关了 |
| **13 / 14 GiB** | **正常**（max 13，其余 14，引擎按池子大小封顶） |

四档 profile 里已经加好的东西，**别随手删**：

- `STRATA_UNBUFFERED_LOAD=0`：文件层走系统文件缓存。改成 1 → decode 掉 30–50%
- `STRATA_PROMPT_DIRECT=1`：prefill 直读、不冲掉 decode 的文件缓存。删掉 → 长 prefill 后 decode 腰斩，
  max 实测 84/88/106 → 55/59/78，64K prefill 2525 → 2005（它依赖上一条，得一起留）
- `STRATA_RESIDENT_HEADROOM_GIB=2.5`：引擎自留余量。删掉预算少 1.5 GiB
- `--pool-affinity p-cores --host-core last`（max/long/mid）：池只跑 P 核，E 核留给别的程序
- `--kv k8v4`（四档）：比 int8 质量 KL 只差 0.003，decode 不变，主机 KV 省 0.6 GiB，代价是 prefill 慢 3~9%
- `STRATA_RESIDENT_PIN=0`（四档）：**预算 13 以上时锁页会让引擎起不来**（`pinned-memory-exhausted`），别改回 1
- `--resident-budget-gib`：max 13，long/mid/light 14。给 13 会留 0.3~0.7 GiB 专家在文件层反复读盘

要更快只能腾提交量：**D: 盘已经有 10 GB 页面文件**（提交上限 49.6 GiB），再要提升只能
关后台程序、清 C: 盘、或者调大页面文件上限。**别自己改页面文件 / 电源计划 / 注册表，先问用户。**

---

## 2. 日常操作

### 启动 / 切换档位

```bat
E:\stratra\strata-tier.bat max      :: 极限档，显存全给模型（运行中只剩 558 MiB）
E:\stratra\stratra-tier.bat mid      :: 中速（日常主力），桌面+浏览器+向日葵
E:\stratra\strata-tier.bat light    :: 轻量，能玩明日方舟
E:\stratra\strata-tier.bat long     :: 512K 长上下文（yarn ×2，K8V4，1680 槽，预算 14）
E:\stratra\strata-tier.bat stop     :: 停止
```

或者双击桌面 `E:\新建文件夹 (2)` 里的快捷方式（四档都有，long 是 `Strata-长上下文档.lnk`）。

**启动要等 60-90 秒**（切档时还会先等旧引擎内存释放，最多 120 秒），期间机器会卡
（引擎在把专家读进内存），这是正常的，别以为失败了。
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

| 档位 | 端口 | 定位 | 运行中显存空闲 | 64K prefill | decode（中 / 英 / code） | 128K 上下文 decode |
|---|---|---|---:|---:|---|---|
| max（256K） | 18086 | 极限档 | 558 MiB | 2398 | 125 / 116 / 140 | 98.4 |
| **long（512K）** | 18086 | 长上下文 | 1291~1627 MiB | — | 92 / 87 / 101 | 77.9 |
| mid（256K） | 18086 | 日常主力 | 1552 MiB | 2341 | 117 / 106 / 130 | 89.4 |
| light（256K） | 18086 | 挂游戏 | 2314 MiB | 2329 | 89 / 84 / 98 | 73.0 |

（256K 三档：1024 token × 3 轮；long 512K：每项 1 轮，2026-12-13，**D: 页面文件生效后 + 四档统一 K8V4**。
测速别用几百 token，波动太大。上一版 INT8 KV：max 117/107/132、mid 114/103/124、light 88/82/98。
页面文件之前：max 93/90/105、mid 74/74/90、light 58/58/69。
long 的 350K / 505K 大海捞针都 FOUND，明细 `results/long-512k.md`；各档显存 / 内存总占用见 `各档位资源占用.md`。）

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

## 4. 用户最爱问的两个「为什么」

### 4.1 共享显存 3.5 GB 是正常的

用户可能会问"共享显存怎么占了 3.5G"。
**这是 Strata 自己的 pinned KV 内存，不是游戏、也不是溢出。**

上下文的 KV 会流式存到系统内存，Windows WDDM 把这块显示为"共享显存"。
日志里有 `KV streaming: 99.51% of block reads hit VRAM` 说明工作正常。
（256K 档锁页 KV 1.99 GiB，long 的 512K 档是 3.98 GiB。）

查是谁占的：
```powershell
Get-Counter '\GPU Process Memory(*)\Shared Usage' | ForEach-Object { $_.CounterSamples | Where-Object {$_.CookedValue -gt 50MB} | Select-Object InstanceName,CookedValue }
```
`InstanceName` 里的 `pid_NNNN` 对应进程号，用 `Get-Process -Id NNNN` 查名字。

### 4.2 为什么内存只剩 3~5 GiB

用户算过「32G 内存 + 10G 显存 − 28G 提交 = 还剩 14G」，实际只剩 3~5 GiB。差在三处：

1. **提交里有一大块是显存，不是内存**。strata 的提交 ≈ 28~29 GB，其中 8.4~9.5 GB 是显存（CUDA 分配也算 Windows 提交量），
   剩下 13~16 GB 才是真正的内存。所以「32+10−28」剩下的 14 GB 里，有 1~1.6 GB 是**空闲显存，不能当内存用**。
2. **其他软件已经吃掉 7.3 GiB 物理内存**。引擎没跑时实测：可用 24.57 GiB、已提交 11.77 GiB
   （不是 32 GiB 全空着）。
3. **提交上限 49.6 GiB ≠ 可用内存**：其中 17.7 GiB 在页面文件上，只保证不会 OOM，不是能用的内存。
   引擎自己还按「可用内存 − 2.5 GiB 余量 − 0.25 GiB」规划专家池，不会吃满。

拆开算：14 GB − 1.6 GB（空闲显存）− 7.3 GB（其他软件）≈ 5 GB，和实测一致。
long（512K）因为锁页 KV 翻倍（1.99 → 3.98 GiB），只剩 ~3 GiB。

各档实测占用见 `各档位资源占用.md`；想自己复测：

```powershell
(Get-Counter '\Memory\Available Bytes','\Memory\Committed Bytes','\Memory\Commit Limit').CounterSamples |
  ForEach-Object { "{0} = {1:N2} GiB" -f $_.Path, ($_.CookedValue/1GB) }
```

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

Windows 提交上限（RAM + 页面文件）被打满。引擎会先警告 `Windows commit limit is X GiB and Y GiB of it is left`。
**D: 盘已经加了固定页面文件**（初值 10000 MB / 上限 16384 MB，提交上限 49.6 GiB），缓解了这个问题。
还出现的话先关后台程序；**别自己改页面文件，先问用户**。

### 长 prompt 的 prefill 明显变慢

看引擎日志有没有这行：
```
WARNING: N of N lendable slots (100%) will read their experts from the pack during a long prompt
```
说明借出槽的专家没进 RAM，要读 SSD。可以调大 `--resident-budget-gib`，
但注意引擎会按「池子大小 / 可用内存」取小者封顶（四档现在 13~14 GiB 已经是全池），设太大没用。

### 短 prompt 测速数字很难看

正常。少于 1.5K token 时 prefill 只有 100-600 tok/s，因为专家冷读的固定开销
（约 1.6 秒）摊不开。**测速要用长 prompt（3K+ token）才有意义。**

---

## 6. 想改参数时

### 改哪个文件

`E:\stratra\profiles\run-q4-256k-{max,mid,light}.json` + `E:\stratra\profiles\run-q4-512k-long.json`
（`strata-tier.bat` 里 long 单独映射到 512K 那份）。

### 常见调整

| 想要 | 改什么 |
|---|---|
| 显存多留点给游戏 | 调大 `--vram-reserve-mib`，同时调小 `--expert-cache` |
| 模型更快 | 调大 `--expert-cache`（更多专家进显存），调小 `--vram-reserve-mib` |
| 上下文更长 | `--max-context`，但**超过 262144 必须配 `--rope-scaling yarn --rope-scale <倍数>`**（long 现在是 524288 / ×2）；不配会被引擎拒绝 |
| long 档更快 | 调大 `--expert-cache`（现在 1680）。引擎硬线：请求开始时显存空闲低于 1024 MiB，Windows 会把显存挪到系统内存，decode 掉到几 tok/s |
| RAM 驻留更多专家 | `--resident-budget-gib`（引擎会按「池子大小 / 可用内存」封顶，14 就是全池） |
| 换 KV 精度 | `--kv int8 / k8v4`。四档现在是 k8v4：质量 KL 只差 0.003，decode 不变，主机 KV 省 0.6 GiB，prefill 慢 3~9% |

改完 `profiles/*.json` 记得**同步改 `profiles.template/*.json`**（`configure.py` 会用模板覆盖 profiles）。

### 改了必须重启

参数都是启动时读的。改完停服务再启。

### 怎么验证没搞坏

```bash
# 看引擎有没有 WARNING / out of memory
grep -E "WARNING|out of memory" E:/stratra/logs/engine-<档位>.log | tail
# 看显存空闲
grep "free with everything" E:/stratra/logs/engine-<档位>.log | tail -1
# long 档：确认 rope 缩放真的生效（没有这行 = 512K 没开成）
grep "rope scaling" E:/stratra/logs/engine-long.log | tail -1
```
`free with everything` 那行的数字必须 **大于 0**，且大于你要留的量；
long 档还要看请求开始时的空闲（引擎会警告低于 1024 MiB 的情况）。

---

## 7. 文件位置速查

| 用途 | 路径 |
|---|---|
| 四档预设 | `E:\stratra\profiles\run-q4-256k-{max,mid,light}.json` + `run-q4-512k-long.json` |
| 档位切换器 | `E:\stratra\strata-tier.bat` |
| 桌面快捷方式 | `E:\新建文件夹 (2)\Strata-*.lnk`（桌面目录就是 `E:\新建文件夹 (2)`） |
| 图标 | `E:\stratra\icons\`（long 是 `long-512k.ico`） |
| 图标 / 快捷方式生成器 | `tools\make_long_icon.ps1`、`tools\make_shortcuts.py`（需要 pywin32） |
| 引擎日志 | `E:\stratra\logs\engine-<档位>.log` |
| 服务标准输出 | `E:\stratra\logs\<档位>-stdout.log` |
| 模型文件 | `E:\model\-Qwen4str\models\qwen4-35b-a3b\` |
| 运行包 | `E:\model\-Qwen4str\packs\qwen4-35b-a3b-ud-iq4_xs\` |
| Strata 安装 | `C:\Users\<你的用户名>\AppData\Local\Strata\terminal\0.1.77\` |
| 引擎二进制 | `C:\Users\<你的用户名>\AppData\Local\Strata\components\shapes\q4_lite\engine\0.1.77-windows-x86_64-cuda\strata.exe` |
| 原理与数据 | `E:\stratra\README.md` |
| 参数全表 + 实验 | `E:\stratra\参数与优化方案-20261213.md` |
| 各档显存 / 内存总占用 | `E:\stratra\各档位资源占用.md` |
| 最终测速明细 | `E:\stratra\results\bench-results-k8v4.md`（256K 三档）/ `results\long-512k.md`（512K） |
| 接入指南 | `E:\stratra\接入指南.md` |

---

## 8. 什么别做

- ❌ 别用 Strata 客户端的 `--tune`
- ❌ 别绕过 `strata-tier.bat` 直接起 server.py（会漏掉"先停旧的"）
- ❌ 别删 `E:\model\qwen4-35B-A3B\`（53 GB 原始 GGUF，llama.cpp 兜底要用）
- ❌ 别删 `E:\model\-Qwen4str\models\qwen4-35b-a3b\` 里的 `.done` 标记（删了会触发重下）
- ❌ 别把上下文设超过 262144 又不配 rope 缩放（引擎会直接拒绝启动）
- ❌ 别把 long 的 `--expert-cache` 调回 2000 以上（512K 下显存空闲会跌破 1024 MiB 硬线，decode 可能掉到几 tok/s）
- ❌ 别在模型运行时启动吃显存的程序（会崩引擎，不是降速）
- ❌ 别把 `--expert-cache` 调得太大却不管 `--vram-reserve-mib`（会 OOM）

---

## 9. 2026-12-13 这一轮的结果（全部做完了）

1. **D: 页面文件已生效**（用户手动建：初值 10000 MB / 上限 16384 MB，已分配 10000 MB）。
   提交上限 39.4 → **49.6 GiB**，四档预算都拿满（max 13 / 其余 14），16.25 GiB 专家全部进内存、零读盘。
2. **全池 + 不锁页是最终配置**（四档都是）。实测对比：
   - mid：预算 9+锁页 85.7/81.1/100.3 → 预算 13 不锁页 113.9/103.4/123.7 → **预算 14 k8v4 116.6/106.2/130.0**
   - max：107.7/99.9/121.0 → 116.5/106.9/131.6 → **125.2/115.9/139.6**
   - 锁页 + 预算 13 会崩（`pinned-memory-exhausted`，引擎起不来），所以 `STRATA_RESIDENT_PIN` 全是 0。
3. **四档统一 K8V4**（原来是 int8）：官方文档实测质量 KL 只差 0.003（0.0070 → 0.0101），
   decode 差别在噪声内，代价是 prefill 慢 3~9%，换来主机锁页 KV 省 0.6 GiB。
4. **long 改成 512K 档**（用户要求）：`--max-context 524288 --rope-scaling yarn --rope-scale 2`，
   1680 槽 + 预留 1344 MiB，启动后显存空闲 1650 MiB；350K / 505K 大海捞针都 FOUND；
   短 prompt 92.4/86.7/100.6、128K decode 77.9；锁页 KV 3.98 GiB、内存余量 ~3 GiB。
   模型名是 `Qwen4-35B-A3B-UD-IQ4_XS-512K-LONG`（客户端要改），明细 `results/long-512k.md`。
5. **long 图标重画成 512K ctx**：`icons\long-512k.ico` + 桌面 `Strata-长上下文档.lnk`。
   图标文件名故意带版本号 —— Explorer 按路径缓存图标，改内容不换名字的话桌面还是旧图。
6. **各档资源占用单独成文**：`各档位资源占用.md`（显存 / 内存总占用，不含可卸载的 PLE 表）。
7. **锁页权限不用加**：引擎不锁页也能跑满预算，全池比锁页 PCIe 分担快 30%。
8. `tools/admin-pagefile-lockpages.ps1` 留着了（页面文件已经手动建好，不用再跑）。

**下次接手先看**：`E:\stratra\参数与优化方案-20261213.md`（四档参数全表 + 全部实验 + 下一步想法）。

---

## 10. GitHub

仓库：`https://github.com/X1ngwang/qwen4-35b-a3b-strata-win`（公开）

**注意：git push 走代理经常 502**，当时是用 GitHub API 逐文件上传的。
如果你要推送，遇到 502 就改用 API，或让用户检查代理。

账号实际是 `<你的账号>`（从 Windows 凭据管理器读到的），不是 `<你的账号>`。
