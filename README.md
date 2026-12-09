# Qwen4-35B-A3B on Windows · RTX 3080 10 GB · 三档预设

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

硬件：RTX 3080 10 GB（sm_86）、i5-12600KF（10C/16T）、32 GB RAM、NVMe。

三档 × 3 轮，每轮独立冷读，报告均值 ± 标准差（完整明细见
[`results/bench-results.md`](results/bench-results.md)）：

| 指标 | max 全力 | mid 中速 | light 轻量 |
|---|---:|---:|---:|
| 推理速率（中文） | **65.1** ±12.6 | 53.8 ±7.2 | 45.8 ±7.7 |
| 推理速率（英文） | **77.1** ±4.3 | 61.3 ±3.4 | 53.6 ±2.3 |
| code 速率 | **101.3** ±0.9 | 74.3 ±6.0 | 67.0 ±2.1 |
| 64K prefill | 1939 ±9 | **2525** ±4 | **2528** ±6 |
| 128K prefill | 1911 ±15 | **2531** ±1 | **2514** ±12 |

三档共用端口 18086，模型名各自独立。档位参数：

| 档位 | `--vram-reserve-mib` | `--expert-cache` | 显存空闲 | 模型名 |
|---|---:|---:|---:|---|
| max | 384 | 2700 | ~700 MiB | `Qwen4-35B-A3B-UD-IQ4_XS-256K-MAX` |
| mid | 1280 | 1900 | ~1820 MiB | `Qwen4-35B-A3B-UD-IQ4_XS-256K-MID` |
| light | 2048 | 1600 | ~2530 MiB | `Qwen4-35B-A3B-UD-IQ4_XS-256K-LIGHT` |

对照 llama.cpp（同硬件，IQ4 + Q4_1 KV）：prefill ~500、decode 40-45、上下文 128K。

> 短 prompt（<1.5K token）prefill 只有 100-600 tok/s —— 专家冷读的固定开销（约 1.6 s）摊不开。
> 表中 prefill 是长 prompt 的真实水平。

> **⚠️ 上表测速均为未加载视觉模块时的速率。** 加载视觉模块后对各速率**几乎无影响** ——
> 实测 light 档 A/B（视觉开 vs 关，同条件各 1 轮）：推理中 35.3 vs 32.9、推理英 45.9 vs 44.8、
> code 64.8 vs 62.8、64K prefill 2297 vs 2383、128K prefill 2373 vs 2393，差异都在 ±7% 内
> 且方向不一致，属单轮测量噪声。原因是视觉用 CPU 读取器（`vision.gpu: false`），不占显存，
> 编码进程只在有图片时才工作。代价是**多占约 1 GB 内存**，32 GB 机器上需要留意。

### 有趣的发现：prefill 和 decode 方向相反

**档位越重，decode 越快，但 prefill 反而越慢。**

- decode 严格递增：max 101.3 > mid 74.3 > light 67.0（code 场景，max 快 51%）
- prefill 反而递减：mid/light ~2525，max 只有 1939（慢 23%）

原因在于两者走**不同的路径**：

- **decode 靠显存里的专家槽** —— 槽越多命中率越高，所以 max 最快
- **prefill 靠「专家流式 + CPU 分担」** —— max 把 4.25 GiB 显存给了专家槽，
  prefill 阶段可借用的临时缓冲只剩 676 MiB；mid/light 分别有 1822 / 2527 MiB 空闲，
  chunk 处理和 CPU 分担能更充分地并行

引擎日志里三档要流式读取的专家数也能印证（max 7560 个不在卡上，light 8640 个），
但 light 留出的显存让 prefill 的并行度更高，所以反而更快。

**所以选档不是简单的「越重越好」：**

| 主要用途 | 选哪档 |
|---|---|
| 代码生成、长篇输出 | **max**（code 101 vs light 67） |
| 长文档读入、检索、总结 | **mid**（prefill 和 light 持平，decode 快 11%） |
| 挂后台 + 玩轻量游戏 | **light** |

mid 在 prefill 上和 light 持平，decode 却快 11% —— 不玩游戏的话 mid 比 light 更划算。

### 另一个坑：max 档需要预热

max 档中文推理标准差 ±12.6（最低约 45，最高 72.3）。前两轮专家缓存还在预热，
第三轮才稳定。**用 max 跑 agent 前先空跑一两轮**，否则第一轮会明显偏慢。

## 使用

```bat
strata-tier.bat max      :: 全力：显存全给模型
strata-tier.bat mid      :: 中速：桌面 + 浏览器 + 向日葵远控
strata-tier.bat light    :: 轻量：可同时玩明日方舟等轻量游戏
strata-tier.bat stop     :: 停止
```

切换档位会自动先停旧实例（显存独占，不能共存）。双击桌面快捷方式也一样。

**网页界面**：启动后浏览器打开 `http://127.0.0.1:18086/`
**API**：`http://127.0.0.1:18086/v1`（OpenAI 兼容 `/v1/chat/completions`，也支持 Anthropic `/v1/messages`）

三档共用 18086 端口，所以客户端（Harness 等）里只需要配**一个服务商**，
换档后只改模型名即可。

## 视觉模块（看图）

> ⚠️ **已知问题**：prompt 含图片会让**整个 prefill** 降级 2.5–3 倍（`layer-major` 被硬编码关闭）。
> 详见 [已知问题-图片导致prefill降级.md](已知问题-图片导致prefill降级.md)。
> 上游已确认是引擎缺口（[#7025](https://github.com/Niko1221/Strata/issues/7025)），目前无解。

三档预设都启用了视觉，用 `mmproj-BF16.gguf`（902 MB）做图像编码。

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

## 为什么 256K 而不是 512K

- 256K（262144）正好是模型的训练上下文长度，无需 rope 缩放，质量比 512K 更好
  （512K 会触发引擎警告：超出训练长度且无 rope scaling，位置编码会旋转到模型没见过的角度）
- pinned KV 从 5.16 GiB 降到约 2.6 GiB，省下的内存给 `--resident-budget-gib`（6.64 → 9 GiB），
  专家命中率上升 → **decode 从 37.6 提到 112.6 tok/s**

## 关键结论（省得后人重复踩）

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
profiles/run-q4-256k-{max,mid,light}.json   三档引擎配置
strata-tier.bat                              档位切换器
launch-{max,mid,light,stop}.bat              桌面入口
icons/{max,mid,light}.ico                    桌面图标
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
  建议把页面文件设为系统托管或 RAM 大小

## 致谢

- [Strata](https://github.com/Niko1221/Strata) 引擎
- [Unsloth](https://huggingface.co/unsloth) 的 UD-IQ4_XS 量化
- [Sisyphbaous-DT-Project/qwen4-35b-a3b-strata-4070laptop](https://github.com/Sisyphbaous-DT-Project/qwen4-35b-a3b-strata-4070laptop)
  的热谱 profile 与调优思路
