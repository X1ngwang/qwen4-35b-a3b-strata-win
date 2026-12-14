# Qwen4-35B-A3B on Windows · RTX 3080 10 GB · 四档预设

在 **纯 Windows**（无 WSL）上用官方 [Strata](https://github.com/Niko1221/Strata) 0.1.77 引擎跑
`Qwen4-35B-A3B-UD-IQ4_XS`，256K 上下文 + DFlash2 投机解码。

目标项目 [qwen4-35b-a3b-strata-4070laptop](https://github.com/Sisyphbaous-DT-Project/qwen4-35b-a3b-strata-4070laptop)
在 Linux + RTX 4070 Laptop 8 GB 上靠 4 个自编译补丁达成 512K / prefill 1100-1237 / decode 37.5。
本仓库验证：**官方 0.1.77 已内建其中大部分优化，不需要自编译**，Windows 直接可用。

> **⚠️ 关于路径**：仓库里的配置和文档中出现的绝对路径（如 `C:\Users\<你的用户名>\...`、
> `E:\model\...`）来自原作者的电脑，**请根据本地实际情况修正**。
> 想自动生成可运行配置，用 `python configure.py`（从 `profiles.template/` 填入真实路径）。
> `strata-tier.bat` 会自动探测 Strata 安装位置，不需要手改。

## 实测数据

硬件：RTX 3080 10 GB（sm_86）、i5-12600KF（6P+4E）、32 GB RAM、NVMe。

各档 × 3 轮，每轮独立冷读，**decode 每次生成 1024 token**（几百 token 波动太大，见
[2026-12-13 优化](#2026-12-13-优化decode-提升-3050max-9390105)）。均值 ± 标准差，
完整明细见 [`results/bench-results-k8v4.md`](results/bench-results-k8v4.md)（256K 三档同一轮测完）：

| 指标 | max 极限（256K） | mid 日常主力（256K） | light 轻量（256K） | long（512K，每项 1 轮） |
|---|---:|---:|---:|---:|
| 推理速率（中文） | **125.2** ±7.3 | 116.6 ±3.7 | 89.3 ±4.2 | 92.4 |
| 推理速率（英文） | **115.9** ±1.5 | 106.2 ±2.2 | 84.0 ±0.8 | 86.7 |
| code 速率 | **139.6** ±6.7 | 130.0 ±6.4 | 97.8 ±2.4 | 100.6 |
| 128K 上下文 decode | **98.4** ±1.5 | 89.4 ±2.6 | 73.0 ±1.0 | 77.9 |
| 64K prefill | **2398** ±4 | 2341 ±6 | 2329 ±14 | — |
| 128K prefill | **2368** ±1 | 2326 ±11 | 2321 ±7 | — |
| 启动后显存空闲 | 701 MiB | 1885 MiB | 2523 MiB | **1650 MiB** |

long 档是 **512K**（yarn rope 缩放 ×2），明细见 [`results/long-512k.md`](results/long-512k.md)：
350K 和 **505K 大海捞针都 FOUND**（505K：prefill 1394 tok/s、decode 60.3 tok/s、总耗时 363 s）。
它比 256K 的 long 慢 18~20%（rope 缩放 + 只有 1680 槽 + 内存余量 ~3 GiB），换来 2 倍上下文。

> 这组数字是 **D: 盘页面文件生效之后 + 四档统一 K8V4 KV** 测的（提交上限 39.4 → 49.6 GiB，
> 专家预算拿满 13~14 GiB，16.25 GiB 专家全部进内存、零读盘）。
> 各档显存 / 内存总占用见 [`各档位资源占用.md`](各档位资源占用.md)，
> 参数全表和全部实验见 [`参数与优化方案-20261213.md`](参数与优化方案-20261213.md)。
> 上一个版本（INT8 KV，预算 13）：max 116.5/106.9/131.6、mid 113.9/103.4/123.7；
> 换 K8V4 后 decode 差别在噪声内（±3%），代价是 prefill 慢 3~9%，换来主机 KV 省 0.6 GiB。
> 页面文件之前：max 93/90/105、mid 74/74/90、light 58/58/69。

四档共用端口 18086，模型名各自独立。档位参数：

| 档位 | `--max-context` | `--vram-reserve-mib` | `--expert-cache` | `--resident-budget-gib` | `--kv` | 启动后 / 运行中显存空闲 | 模型名 |
|---|---:|---:|---:|---:|---|---:|---|
| max | 262144 | 384 | 2700（实得 2680） | 13 | k8v4 | 701 / 558 MiB | `Qwen4-35B-A3B-UD-IQ4_XS-256K-MAX` |
| long | **524288**（yarn ×2） | 1344 | 1680 | 14 | k8v4 | 1650 / 1291~1627 MiB | `Qwen4-35B-A3B-UD-IQ4_XS-512K-LONG` |
| mid | 262144 | 1280 | 1900（实得 1880） | 14 | k8v4 | 1885 / 1552 MiB | `Qwen4-35B-A3B-UD-IQ4_XS-256K-MID` |
| light | 262144 | 2048 | 1600 | 14 | k8v4 | 2523 / 2314 MiB | `Qwen4-35B-A3B-UD-IQ4_XS-256K-LIGHT` |

四档都**不锁页**（`STRATA_RESIDENT_PIN=0`）：预算 13 以上时锁页会把锁页内存耗尽，引擎直接起不来。

对照 llama.cpp（同硬件，IQ4 + Q4_1 KV）：prefill ~500、decode 40-45、上下文 128K。

> 短 prompt（<1.5K token）prefill 只有 100-600 tok/s —— 专家冷读的固定开销（约 1.6 s）摊不开。
> 表中 prefill 是长 prompt 的真实水平。

> **⚠️ 上表测速均为未加载视觉模块时的速率。** 加载视觉模块后对各速率**几乎无影响** ——
> 实测 light 档 A/B（视觉开 vs 关，同条件各 1 轮）：推理中 35.3 vs 32.9、推理英 45.9 vs 44.8、
> code 64.8 vs 62.8、64K prefill 2297 vs 2383、128K prefill 2373 vs 2393，差异都在 ±7% 内
> 且方向不一致，属单轮测量噪声。原因是视觉用 CPU 读取器（`vision.gpu: false`），不占显存，
> 编码进程只在有图片时才工作。代价是**多占约 1 GB 内存**，32 GB 机器上需要留意。

### 选档建议（2026-12-13 最终口径）

| 主要用途 | 选哪档 | 为什么 |
|---|---|---|
| 只跑模型，榨干最后几个百分点 | **max**（256K） | 2680 槽最快（125/116/140），但运行中只剩 558 MiB 显存，浏览器都别开 |
| **贴超长文档（>256K）** | **long**（512K） | 唯一能吃到 512K 的档；350K / 505K 大海捞针都 FOUND，代价是慢 18~20%、内存余量 ~3 GiB |
| **日常主力**（微信 / 网盘 / 浏览器 / 视频） | **mid**（256K） | 116.6/106.2/130.0，留 1.5 GiB 显存给桌面，内存余量 ~5 GiB |
| 挂后台 + 玩明日方舟 | **light**（256K） | 留 2.3 GiB 显存，专家池可换页（游戏要内存时系统会换出冷专家） |

> 全池之后显存槽数的影响是 **+7~9%**（max 2680 槽 125.2 vs mid 1880 槽 116.6）。
> long 只有 1680 槽（512K 的 KV + rope 表吃掉了约 0.6 GiB 显存），所以它比其他档慢。
>
> 旧结论「档位越重 prefill 越慢」已经不成立：那是 2026-12-09 的配置（max 把 4.25 GiB 显存给了专家槽，
> prefill 可借用的临时缓冲只剩 676 MiB，64K prefill 只有 1939）。现在 256K 三档 prefill 都在 2329~2398。

### 每轮第一题偏慢是正常的

每轮第一题是冷的（专家缓存和文件缓存都要重新热），max 尤其明显（实测第一轮 55、第二轮 70、第三轮 78）。
**跑 agent 前先空跑一两轮**，否则第一次回复会明显偏慢。

## 2026-12-13 优化：decode 提升 30–50%（max 93/90/105）

> 这一节是**第一阶段**（页面文件之前）的记录，最终状态见本节末尾「页面文件补上之后」。
> 最终四档数字见上面「实测数据」。

### 先看清一件事：decode 快慢不由显存决定，由「专家在 RAM 里的份数」决定

引擎启动时按 **Windows 剩余提交量（commit）** 决定专家 RAM 预算（`--resident-budget-gib 9`）：

```
预算 = min(可用 RAM, 可用 commit) − 余量(4 GiB，我们用 STRATA_RESIDENT_HEADROOM_GIB=2.5) − 0.25 GiB
```

32 GB 机器上这个数很容易被砍，砍了之后没进 RAM 的专家**每个 token 都从 SSD 硬读**
（实测一次会话读了 1.3 TB），decode 直接腰斩：

| 启动时的状态 | 实际预算 | mid decode（256 token 测） |
|---|---:|---:|
| 切档太快（旧引擎内存还没释放） | 0.22 GiB | 12–19 |
| 后台在放视频 | 4.75 GiB | 24–39 |
| 干净启动 | 6.0 GiB | 30–48 |
| 预算 7.5 GiB（第一阶段） | 7.56 GiB | 61–93 |
| **预算 13~14 GiB（现在，全池零读盘）** | **13~14 GiB** | **116 / 106 / 130**（1024 token 测） |

这也是「别人 8 GB 显存都比我快」的原因：他们 16.25 GiB 专家全在内存里，一个字节都不读盘。

### 五个改动（全部进程内，不动系统设置）

1. **`strata-tier.bat`**：停掉旧引擎后等提交量稳定（最多 120 s）再启动新的。
   以前只 `ping -n 7` 等 6 秒，旧引擎的 ~15 GiB 提交还没释放，新引擎就把预算砍到 0.22 GiB。
2. **`STRATA_UNBUFFERED_LOAD=0`**（四档）：文件层走系统文件缓存。
   引擎默认在「缓存放不下」时改成 unbuffered 硬读；其实热专家很集中，缓存放一部分就够。
   实测 30/36/48 → 45/53/69。
3. **`STRATA_RESIDENT_HEADROOM_GIB=2.5`**（mid/max）：引擎自留余量 4 → 2.5 GiB，
   预算 6.06 → 7.56 GiB。实测 45/53/69 → 61/70/93。
4. **`--pool-affinity p-cores --host-core last`**（mid/max）：专家池只跑 5 个 P 核，
   E 核留给看视频/桌面。英文和 code 再快 7–9%，prefill 不掉。
5. **`STRATA_PROMPT_DIRECT=1`**（mid/max，**收益最大**）：prefill 的专家改直读，不经过文件缓存。
   以前长 prefill 要流过 70–130 GB 专家，把 decode 正在用的热页全冲掉，
   于是 prefill 慢、prefill 之后的 decode 也慢（max 实测第二轮直接腰斩）。
   改完 max：decode 55/59/78 → **93/90/105**，64K prefill 2005 → **2469**。
   前提是第 2 条（文件层本身得是 buffered，`STRATA_PROMPT_DIRECT` 才会生效）。
   light 档没加：它的 RAM 预算最大（8.41 GiB）、文件层最小，加了没收益，prefill 反而略掉。

### 页面文件补上之后（当前状态）

**显存也算进 Windows 提交量。** 页面文件之前，max 把 8.7 GiB 显存给了专家槽，留给 RAM 预算的只剩 6.06 GiB
（mid 7.56、light 8.41）—— 预算被砍，剩下的专家只能读盘。

**现在 D: 盘有 10 GB 页面文件**（初值 10000 MB / 上限 16384 MB），提交上限 39.4 → **49.6 GiB**，
四档预算都拿满：max 12.65 / long 13.73 / mid 13.92 / light 14.00 GiB 专家常驻内存，**全池零读盘**。

| 配置 | mid decode（中/英/code） |
|---|---|
| 预算 9 + 锁页 PCIe 分担 | 85.7 / 81.1 / 100.3 |
| 预算 13 不锁页（int8） | 113.9 / 103.4 / 123.7 |
| **预算 14 不锁页（k8v4，最终）** | **116.6 / 106.2 / 130.0** |

两个必须记住的坑：

- **锁页 + 预算 13 以上会让引擎起不来**：`verify: mapped staging allocation failed [pinned-memory-exhausted]`。
  所以四档都是 `STRATA_RESIDENT_PIN=0`。
- **预算 13 会留 0.3~0.7 GiB 专家在文件层**（mid 实测一次会话 13574 次 blob 读 ≈ 25 GB），
  所以 mid/long/light 给 14，让引擎按池子大小封顶。

要再腾提交量只能：关后台程序、清 C: 盘、或者把 D: 页面文件上限调大（**这些都要先问用户**）。

### 回滚

```powershell
Copy-Item E:\stratra\profiles.bak\*.json E:\stratra\profiles\ -Force
```

`strata-tier.bat` 的等待逻辑建议留着（只会让切档慢 10–20 秒）。

## 使用

```bat
strata-tier.bat max      :: 极限（256K）：显存全给模型（运行中只剩 558 MiB）
strata-tier.bat long     :: 512K 长上下文：yarn ×2，留 1.6 GiB 显存，内存余量 ~3 GiB
strata-tier.bat mid      :: 日常主力（256K）：桌面 + 浏览器 + 向日葵远控
strata-tier.bat light    :: 轻量（256K）：可同时玩明日方舟等轻量游戏
strata-tier.bat stop     :: 停止
```

切换档位会自动先停旧实例（显存独占，不能共存）。双击桌面快捷方式也一样。

**网页界面**：启动后浏览器打开 `http://127.0.0.1:18086/`
**API**：`http://127.0.0.1:18086/v1`（OpenAI 兼容 `/v1/chat/completions`，也支持 Anthropic `/v1/messages`）

四档共用 18086 端口，所以客户端（Harness 等）里只需要配**一个服务商**，
换档后只改模型名即可。

## 视觉模块（看图）

> ✅ **已修复（自编译补丁）**：本仓库分发了一个打了补丁的引擎（`bin/strata.exe`，3 文件 +18/−12），
> 让「图片只在前缀缓存里」时 `layer-major` 仍然开启 —— 同一段含图历史续聊 **553.8 → 1973.8 tok/s（3.6×）**。
> 见 [`patches/`](patches/) 与 [`BUILD-ENGINE.md`](BUILD-ENGINE.md)；二进制许可见
> [`third_party/strata/NOTICE.md`](third_party/strata/NOTICE.md)。
> 原始问题分析仍保留：[已知问题-图片导致prefill降级.md](已知问题-图片导致prefill降级.md)
> （上游确认是引擎缺口：[#7025](https://github.com/Niko1221/Strata/issues/7025)）。

### ⚠️ 已知限制：KV cache 未命中时补丁无效（当前无解）

补丁把判断从「整个请求有没有图」改成「**本次实读区间 `[pos0, pos0+n)` 有没有图**」。
所以它只在**图片落在前缀缓存里**（`pos0` 之前）时起作用。

一旦 KV cache 未命中，`pos0 = 0`，整段 prompt 都要重读 —— **图片 token 必然落在实读区间内**，
`has_img = true`，`layer-major` 照旧整条关闭。这不是补丁失效，是它的适用边界：
引擎的 layer-major 批次结构装不下图片嵌入的形状，只能整条关。

| 会触发的情况 | 说明 |
|---|---|
| 引擎重启 / 冷加载 | 缓存全空，第一次读 prompt 必走慢路径 |
| 中途切换聊天窗口、覆盖 KV | 会话没被 park（`--conversation-cache-mib` 默认按空闲内存只给 1 GiB，147K 会话快照要 1.4–2.1 GiB → `skip parking`）|
| 客户端改写历史（编辑消息 / 重新生成 / 换分支）| 前缀对不上，从改动点之后全部重读 |
| 上下文超长被截断、checkpoint 全丢 | 同上 |

**表现**：prefill 回落到该卡「无 layer-major」的水平 —— RTX 3080 上就是 **500–600 tok/s**。
实测一次 84.8K 全量重读：`layer-major off ... an image prompt` → **582.8 tok/s / 145 秒**，
而同一段历史在缓存命中时是 **1973.8 tok/s**。decode 不受影响（慢只慢在读入）。

**能做的只是缓解，不是修复**：

1. 让会话尽量能 park：加大 `--conversation-cache-mib`，别让快照超过预算（日志里 `skip parking` 就是信号）
2. 长会话里别留历史图片：当前轮发图，之后把旧图换成文字描述（官方建议的做法，
   代价是替换那一次必然 miss 一次）；或者让客户端把旧上下文压成纯文本摘要
3. 需要稳定 prefill 的批处理：一次加载后不要中途重启/切窗口
4. 真要根治得改引擎 —— 让 layer-major 的批次结构支持图片嵌入行（图片行单独走 chunk-major、
   其余继续 layer-major），属于上游级别的改动，本仓库的补丁没有触及

四档预设都启用了视觉，用 `mmproj-BF16.gguf`（902 MB）做图像编码。

配置里需要两样 —— `vision` 段 + 引擎参数 `--vision`（缺了 `--vision` 会报
`400 this server was started without the vision encoder`）：

```json
"vision": {
  "exe":    "<STRATA_ENGINE>/strata-vision.exe",
  "mmproj": "<MODEL_DIR>/mmproj-BF16.gguf",
  "model":  "<MODEL_DIR>/Qwen4-35B-A3B-UD-IQ4_XS-00001-of-00002.gguf",
  "gpu":    false,
  "threads": 8,
  "max_tokens": 300,
  "min_tokens": 8
}
```

`model` 字段要指向**主权重 shard1**，不是 trunk40 —— 编码器用它取词表和架构信息。

启动日志出现 `images on` 才算成功：
```
ready: http://127.0.0.1:18086/v1  (... context 262144 tokens, images on)
```

**`gpu: false` 是刻意的**：CPU 读取器不占显存，对 10 GB 卡友好，
且实测对推理速率几乎无影响（见「实测数据」末尾的 A/B）。代价是多占约 1 GB 内存。
想用 GPU 编码（更快但占约 1 GB 显存），改成 `"gpu": true` 并相应加大 `--vram-reserve-mib`。

### ⚠️ 警告：prompt 里有图片会让整个 prefill 降级 2.7 倍

> 打上本仓库的 `patches/` 后，这个降级只在**图片落在本次实读区间**时发生
> （前缀缓存命中、图在 `pos0` 之前时不再降级）。下面是无补丁时的原始现象，供对照。

**图片本身只有几十个 token，但它会让整个 prompt 关掉 `layer-major` 加速路径。**

实测（mid 档，34K token 的 agent 上下文）：

| prompt 类型 | layer-major | prefill |
|---|---|---:|
| 纯文本 | **on** | **~1800 tok/s** |
| 含 1 张图（47 token） | **off** | **~670 tok/s** |

引擎日志：

```
# 纯文本 —— layer-major 正常工作
strata prefill: layer-major (layers 0..40): 89628 tokens in 15 super-chunk(s) of up to 6144 ...

# 含图片 —— 整条路径降级
strata prefill: layer-major off for this prompt: an image prompt
strata prefill: layer-major still off, 16 long prompts in a row (now: an image prompt)
```

**注意 `still off, 16 long prompts in a row`** —— 这个状态有记忆性：
一旦某个 prompt 带过图片，**后面连续 16 个长 prompt 都会保持关闭**，
即使它们本身不含图片。

原因：`layer-major` 按「层」组织 prefill（一次处理多层），而图片嵌入的形状与文本不同，
无法塞进这个批次结构。引擎选择整条关闭，而不是只对图片那几十个 token 特殊处理。

**实用结论**：代价是全额的，不是按图片大小计的。283×57 的小截图和 4K 大图
造成的降级完全一样。如果你的 agent 任务不需要看图，**在客户端侧不要发送图片**，
prefill 能从 670 回到 1800，**快 2.7 倍**。

（基准测试数据都是纯文本测的，所以表里的 prefill 数字不受影响。）

## 重要：Strata 与 llama.cpp 的显存行为不同

Strata **不会**像 llama.cpp 那样在显存溢出时卸载 MoE 到内存、以降速换运行。它的显存是
**启动时一次性规划**的固定专家槽 + 固定 KV 容量，运行中不重新分配；显存被抢就直接
`the GPU ran out of memory` 退出。唯一兜底是启动期失败时去掉 DFlash2 重启一次。

当前是 resident RAM 模式，`--vram-elastic`（请求间隙动态归还显存）对它无效 —— 引擎明确说
这种模式下缓存不能收缩。

→ 所以 `--vram-reserve-mib` 必须给够，且**只在启动时生效**。想玩更重的游戏得先停模型。

## 为什么默认 256K，long 档才 512K

- 256K（262144）正好是模型的训练上下文长度，无需 rope 缩放，质量最好
  （超过它引擎会警告：超出训练长度且无 rope scaling，位置编码会旋转到模型没见过的角度）
- pinned KV 从 5.16 GiB 降到约 2.6 GiB，省下的内存给 `--resident-budget-gib`（6.64 → 9 GiB），
  专家命中率上升 → decode 从 37.6 提到 112.6 tok/s
  （这是 2026-12-09 旧配置的实测；现在 256K + K8V4 的 decode 是 125/116/140，
  K8V4 比 int8 再省 0.6 GiB 主机 KV，质量 KL 只差 0.003）
- **long 档开了 512K**：`--max-context 524288 --rope-scaling yarn --rope-scale 2`。
  官方 `DETAILS.md` 说 rope 缩放是实验性的，训练范围内开了就是「a slightly different model」，
  官方 needle 测试 yarn factor 2 在 512K 位置能找到针；我们实测 350K / 505K 都 FOUND。
  代价：锁页 KV 1.99 → 3.98 GiB、显存多吃 ~0.6 GiB（rope 表 + KV 缓冲）、decode 慢 18~20%。
  超过 262144 必须配 `--rope-scaling`，显式写 `--rope-scaling none` 会被引擎拒绝。

## 关键结论（省得后人重复踩）

### 推送到 GitHub：本机有三条路，行为不一样

| 情况 | 现象 | 做法 |
|---|---|---|
| 只有 Clash（127.0.0.1:10999 系统代理） | 好的时候能推，节点抖动就 `CONNECT tunnel failed, response 502` | 重试几次；`git -c http.version=HTTP/1.1 push` |
| 开了 Watt Toolkit（GitHub 加速） | DNS 指向 `127.0.0.1`，它用自签 CA 反代 → `schannel: CRYPT_E_NO_REVOCATION_CHECK` / OpenSSL `unable to get local issuer` | `GIT_SSL_NO_VERIFY=true git push`（此时**不要把** HTTP(S)_PROXY 指向 Clash，两条一起开会互相打） |
| 什么都不开 | `Failed to connect to github.com:443` | 直连不通，属于预期 |

Watt Toolkit 那条要点：它拦在本地 443，证书不是 GitHub 真证书，git 的证书校验必然失败；
`http.schannelCheckRevoke=false` 不够，得整个关掉校验。只对这台机器的 GitHub 推送用它。

### 官方引擎已内建项目的大部分补丁

项目靠 4 个自编译补丁。用 `grep -a -c "VAR" strata.exe` 逐个核对官方 0.1.77：

| 已内建 | 缺失 |
|---|---|
| `STRATA_PF_FUSED_*`、`STRATA_KQ512_MIN`、`STRATA_KV_STAGE_OWN`、`STRATA_DF2_ATTN`、`STRATA_AUX_STAGER`、`STRATA_PLE_COPY_STREAM` | `STRATA_STAGER_CPUS`（用官方 `--aux-cpus auto` 替代）、`STRATA_QSA_STAGE_REUSE`、`STRATA_NO_ARENA_THP`（Linux THP，Windows 无关） |

缺的都不影响主路径。

### 项目 profile 的 21 个参数官方全部支持

`--vram-reserve-mib`、`--resident-budget-gib`、`--adapt-decay` 是 **serve 模式专属**参数，
`strata.exe --help` 只列 generate 模式所以看不到，容易误判为"不支持"。引擎二进制里都在。

### `--draft-conf` 按专家槽数自动分档

官方逻辑：≥12000 槽→0.35，≥7500→0.5，≥3000→0.7，否则 0.8。
项目那个 `0.55` 是 8 GB 卡 1000 槽场景，10 GB 卡要按实际槽数调。

### 项目的 Windows 文档不可用

`integration/q4-windows.md` 只是 WSL 包装器（`qwen4-start.cmd`）。Windows 上的正确做法是直接调
`serve/server.py --engine strata --config <profile>` —— 项目 `scripts/serve.sh` 的本质就是这个，
而 `server.py` 在 Strata 安装目录里本来就有。

### server.py 会自动生成 DFlash2 flag

profile 里写 `"drafting": "dflash2"` + `"dflash2": {...}` 段，server.py 自动补
`--draft dflash2 --draft-fallback none --spec 6 --draft-tap block-input` 和 `--mtp-draft-vocab`。
不需要手写这些。

## 目录结构

```
profiles/run-q4-256k-{max,mid,light}.json      三档 256K 引擎配置
profiles/run-q4-512k-long.json                 long 档（512K，yarn ×2）
profiles.template/                               同上，但用占位符（configure.py 的模板）
strata-tier.bat                                  档位切换器（会等旧引擎内存释放）
launch-{max,mid,light,long,stop}.bat             桌面入口
icons/{max,mid,light,stop}.ico + long-512k.ico  桌面图标（long 的由 tools/make_long_icon.ps1 生成；文件名带版本号是为了绕开 Explorer 的图标缓存）
bench_suite.py                                   主力测速（四档 × 多轮 × 1024 token）
bench.py                                         旧测速（单档扫上下文长度）
tools/admin-pagefile-lockpages.ps1               管理员：D: 页面文件 + 锁页权限（页面文件已手动建好，不用跑）
参数与优化方案-20261213.md                        四档参数全表、今天的改动、根因、明天要做的事
各档位资源占用.md                                 各档显存 / 内存总占用（不含可卸载的 PLE 表）
基准测试指南.md                                   怎么测、怎么读、怎么查慢的原因
交接文档-给本地AI.md                              维护手册
bin/strata.exe                                   自编译引擎（0.1.75.2 / q4_lite / sm_86，含 layer-major 图片补丁）
bin/{SHA256SUMS.txt,BUILD.json}                   校验和与构建元数据
patches/                                         补丁与说明（3 文件 +18/-12）
BUILD-ENGINE.md                                  自己编译引擎：工具链、三个坑、替换与回滚
third_party/strata/{LICENSE,NOTICE.md}            上游 MIT 许可全文与非官方构建声明
接入指南.md                                       客户端接入
results/                                         历次测速结果（bench-results-k8v4.md 是最终四档）
```

## 权重准备

模型文件不放进仓库（约 32 GB）。需要：

| 文件 | 说明 |
|---|---|
| `Qwen4-35B-A3B-UD-IQ4_XS-00001-of-00002.gguf` | 主权重（Unsloth） |
| `Qwen4-35B-A3B-UD-Q4_K_XL-00002-of-00002.gguf` | PLE/Engram 表（IQ4_NL，所有量化共用，文件名带量化名但字节相同） |
| `trunk40-UD-IQ4_XS.gguf` | `tools/qwen4_split_gguf.py` 从 shard1 拆出的 40 层主干（剔除 MTP blk.40） |
| `packs/qwen4-35b-a3b-ud-iq4_xs/` | `tools/iq_pack.py --compat-bf16` 生成的运行包 |
| `expert-profile-iq4.bin` | 实测热谱，SHA `719c1f94a24abb31675fc58e7212624dfa2b0334be3c1b82a2c101a2b35b78c5` |
| `dflash2-selector-q4.pack` | DFlash2 草稿包（Q4_0 selector，比 bf16 省 174 MiB） |
| `draft_vocab.bin` | 草稿词表，官方 `data/draft_vocab.bin` 已含全部 CJK（106299 ids） |
| `mtp-rt/` | Qwen4 MTP（256 专家/2048/512），从原始 shard1 的 blk.40 提取 |

### 踩坑

- **MTP 拉错源**：`mtp_fetch.py` 默认源是 `Qwen3.8-Flash-Next`（2560/640/512），Qwen4 需要
  2048/512/256 → 启动报 `experts.txt geometry does not match`。正确做法：
  `tools/qwen4_mtp_rt.py --gguf shard1 --out mtp-rt --experts native`
- **`iq_pack.py --gguf` 必须喂 trunk40.gguf**，不能喂原始分片；必须加 `--compat-bf16`
- **Strata 找的是 `<data-dir>/models/<model>/`**，不是 `<data-dir>/<model>/`，少一层会触发重下
- **HF 官方源可能返回坏文件**（shard1 SHA 变成 `9ac1d6...`），校验失败转 `.bad` 后无限重下
- **别用 Strata 客户端的 `--tune`**：会把 32 GB RAM 吃到剩 3.8 GB，且测的是默认参数不是优化参数
- **页面文件**：引擎警告过 Windows commit limit 偏小，长跑可能 `0xC0000409` 无提示退出。
  C: 只剩 19 GB 所以系统托管的页面文件长不大（提交上限卡在 40 GiB）——
  **已在 D: 盘手动加了固定页面文件**（初值 10000 MB / 上限 16384 MB，已分配 10 GB，重启生效），
  提交上限 39.4 → 49.6 GiB。`tools/admin-pagefile-lockpages.ps1` 不用再跑。

## 致谢

- [Strata](https://github.com/Niko1221/Strata) 引擎
- [Unsloth](https://huggingface.co/unsloth) 的 UD-IQ4_XS 量化
- [Sisyphbaous-DT-Project/qwen4-35b-a3b-8gb-vram-512k-146toks](https://github.com/Sisyphbaous-DT-Project/qwen4-35b-a3b-8gb-vram-512k-146toks)
  —— **本仓库能做到如今这些优化，离不开这个仓库的调优思路**：专家槽 / resident RAM / DFlash2 投机解码 /
  layer-major 的取舍，以及 `patches/qwen4-layer-major-cached-image-tail.patch` 的原始版本都出自这里。
  **如果你觉得这套调优方案好用，请去给原作者点个 star。**
- [Sisyphbaous-DT-Project/qwen4-35b-a3b-strata-4070laptop](https://github.com/Sisyphbaous-DT-Project/qwen4-35b-a3b-strata-4070laptop)
  的热谱 profile 与调优思路
