# Strata + Qwen4-35B-A3B：图片导致 prefill 永久降级的问题

> 写给场外援助。目标是找到绕过或缓解的路径。
> 所有数字来自本机实测（2026-12-09/10），日志保留在 `E:\stratra\logs\`。

---

## 一、硬件与软件环境

| 项 | 值 |
|---|---|
| GPU | NVIDIA RTX 3080 **10 GB**（sm_86），无第二张卡 |
| CPU | Intel i5-12600KF（10C/16T） |
| RAM | 32 GB DDR |
| 存储 | 三星 PM9A1 2TB NVMe |
| 系统 | Windows 11，**纯 Windows，无 WSL** |
| 引擎 | [Strata](https://github.com/Niko1221/Strata) 0.1.77（`0.1.77-windows-x86_64-cuda`） |
| 模型 | `Qwen4-35B-A3B-UD-IQ4_XS`（Unsloth UD-IQ4_XS，MoE，256 个专家/层 × 40 层 = 10240 专家） |
| 上下文 | **256K**（262144，模型训练长度，不做 rope 缩放） |
| KV | K8V4（四档统一；早期是 INT8），`--kv-resident 20480`（每 QSA 层 20480 cell 驻显存，其余流式到 1.99 GiB pinned RAM） |
| 投机解码 | DFlash2（`--draft dflash2 --spec 6 --draft-tap block-input`） |
| 视觉 | `strata-vision.exe` + `mmproj-BF16.gguf`（902 MB），**CPU 读取器**（`vision.gpu: false`，8 线程） |

四档预设（共用端口 18086，模型名各自独立）：

| 档位 | `--vram-reserve-mib` | `--expert-cache` | 运行中显存空闲 | code decode | 64K prefill |
|---|---:|---:|---:|---:|---:|
| max | 384 | 2700（实得 2680） | 558 MiB | 139.6 tok/s | 2398 tok/s |
| long | 1280 | 2000 | 1666 MiB | 127.2 tok/s | 2371 tok/s |
| mid | 1280 | 1900（实得 1880） | 1552 MiB | 130.0 tok/s | 2341 tok/s |
| light | 2048 | 1600 | 2314 MiB | 97.8 tok/s | 2329 tok/s |

（2026-12-13 最终实测，1024 token × 3 轮，四档统一 K8V4 + 专家全进内存；参数全表见 `参数与优化方案-20261213.md`）

---

## 二、部署方式

```
strata-tier.bat <max|mid|light>
   ↓
strata.exe --serve --pack <pack> --native <trunk40.gguf>
           --ple-gguf <shard2> --expert-profile <热谱>
           --expert-cache 1900 --max-context 262144
           --kv k8v4 --kv-resident 20480
           --vram-reserve-mib 1280 --resident-budget-gib 14
           --draft dflash2 --spec 6 --vision
```

关键机制（Strata 的三阶权重池）：

- **显存**：1900 个专家槽（2.98 GiB）
- **RAM**：13.92 GiB 常驻专家（`--resident-budget-gib 14`，引擎按「池子大小 / 可用内存」封顶，全池零读盘）
- **文件**：池子外的专家从 GGUF 分片读（`STRATA_UNBUFFERED_LOAD=0` 走系统文件缓存）

配置要点（踩过坑）：
- 引擎需要 `vision` 段 **和** `--vision` 参数，缺后者报
  `400 this server was started without the vision encoder`
- `vision.model` 必须指向**主权重 shard1**，不是 `trunk40.gguf`
- `gpu: false` = CPU 读取器，**不占显存**（这是 10 GB 卡的关键）

---

## 三、问题描述

### 现象

**prompt 里只要出现过图片，之后所有请求的 prefill 速度从 ~1700-2530 tok/s 掉到 ~600-680 tok/s，降级约 2.5-3 倍，且不会恢复。**

### 实测数据（mid 档，同一次会话内）

图片出现**之前**（layer-major 开启）：

| read tokens | prefill |
|---:|---:|
| 44859 | 2524.7 tok/s |
| 89632 | 2530.8 tok/s |
| 120457 | 1961.9 tok/s |
| 13359 | 1695.0 tok/s |

图片出现**之后**（layer-major 关闭）：

| read tokens | prefill |
|---:|---:|
| 36343 | 534.0 tok/s |
| 34020 | 669.6 tok/s |
| 54772 | 680.3 tok/s |
| 113452 | 675.8 tok/s |

**注意 read 量从 36K 涨到 113K，速率始终卡在 680** —— 这排除了"固定开销摊不开"的解释，
说明是**整条 prefill 路径**被换成了慢路径，而不是图片那几十个 token 本身慢。

### 引擎日志证据

```
# 图片出现前 —— layer-major 正常工作
strata prefill: layer-major (layers 0..40): 89628 tokens in 15 super-chunk(s) of up to 6144
  (R in VRAM, 1801 MiB VRAM free before), 78677 expert blobs streamed (134060.6 MB),
  8972 resident, 6253 expert groups; 34508 ms

# 图片出现的那一次
strata prefill: layer-major off for this prompt: an image prompt

# 之后第 16 个长 prompt（read 已达 113K）
strata prefill: layer-major still off, 16 long prompts in a row (now: an image prompt)
```

### 根因（已定位到引擎二进制）

`layer-major` 是 Strata prefill 的核心加速路径：按**层**组织处理，
"each layer's experts are read once per super-chunk of up to N tokens, not once per chunk"
（引擎自述）。我的配置显式开启了它：`STRATA_PREFILL_LAYER_MAJOR=1`。

引擎里关闭 layer-major 的原因是一组硬编码条件（从二进制提取的字符串）：

```
a short prompt          an image prompt          a prompt with pictures
the KV and expert caches  the KV cache has no block  the KV cache moved since bind
the KV format           the KV reservation       the KV streams
the KV window is ...    a continuation read (pos0 != 0)   a layer split
```

**只要 prompt 含图片 token，就命中 `an image prompt`，整条 layer-major 关闭。**

### 为什么"不恢复"

我最初以为日志里 `16 long prompts in a row` 是计数器衰减，**这是错的**。

关键在最后那句 `(now: an image prompt)` —— 第 16 个长 prompt 时，关闭原因**仍然是"有图片"**。

真正原因：**客户端每轮都重发完整对话历史，图片一直在历史里。**

Strata 确实按图片 hash 缓存了**编码结果**（`results are cached by the image's hash,
so a conversation that sends the same picture again encodes it once`），
但缓存的是 embedding 计算，**prompt 里仍然带着图片 token**，所以每个请求都仍是 image prompt。

服务端**没有**任何丢弃历史图片的机制（已 grep 确认）。

### 图片本身有多大

一张 283×57 的截图，**实测只占 47 token**（用全新构造的图验证，`cached_tokens: 0` 排除 hash 缓存干扰）。

也就是说：**47 个 token 的图片，导致 113K token 的 prompt 整体降级 2.5 倍。**

---

## 四、业务上为什么无法回避图片

用户的工作流是**整合 PDF**，agent 需要识图：

> 很多时候代码里显示的和真实肉眼看到的不一致，agent 需要识图然后去修改。

典型场景：agent 渲染 PDF → 截图 → 读图判断排版（对齐、字号、颜色、换行）→ 修改代码 → 再渲染验证。
这个循环里**每轮都需要看图**，所以 layer-major 会永久关闭。

---

## 五、已排除的方案

### ❌ 方案 A：定期重启引擎

layer-major 状态是引擎内存里的，重启会清零。但：

- **上下文里只要有图片，冷读也一样慢**（用户已实测）
- 重启后第一个请求要冷读全部 34K prompt（实测首字约 51 秒）
- KV / prompt cache 全丢，得不偿失

### ❌ 方案 B：让 agent 不读图

**业务上不可行**（见第四节）。

### ❌ 方案 C：两个实例分流（带视觉 / 不带视觉）

layer-major 状态是**引擎级**的，两个实例互不影响，理论上完美。

但**显存装不下**：10 GB 卡上 mid 档已占 8.4 GB（`1895 MiB of VRAM free with everything loaded`）。
两个实例需要各自独立的专家槽 + KV，10 GB 完全不够。
（用户原话：「我要是 16G 就不会才 600 的 prefill」）

### ❌ 方案 D：配置/环境变量绕过

已穷举引擎二进制里全部 `STRATA_PREFILL_*` 变量（30+ 个），**没有一个能阻止图片触发降级**：

- `STRATA_PREFILL_LAYER_MAJOR=0` → 只能整体关掉 layer-major（更慢）
- `STRATA_PREFILL_LM_FORCE` → 只对 layer split 有效
- `STRATA_PREFILL_LM_TOKENS` / `_R` / `_MARGIN_MIB` → 借出槽规模，不影响判定
- `STRATA_PF_SMALL` / `STRATA_PF_FUSED` → 小缓存路径，无关

引擎自述的开关说明（从二进制提取）：

```
strata prefill: layer-major prefill is on for this layer split (each layer's experts are read
once per super-chunk of up to %lld tokens, not once per chunk;
STRATA_PREFILL_LAYER_MAJOR=0 or STRATA_DEFAULTS=026 turns it off)
```

只能整体开关，**没有"带图片时也用 layer-major"的选项**。

### ⚠️ 方案 E（未实施）：图片转文字描述的中间层

思路：拦截带图请求 → 单独发短请求让模型描述图片 → 把描述注入原请求、替换掉图片 → 转发。
这样历史里只有文字，layer-major 保持开启。

**但用户指出一个致命问题**：

> 这样会导致原本很高的 KV 命中因为中间插入了新对话、新上下文而一下重新开始命中缓存，这得不偿失。

确实如此 —— prompt cache 是**前缀**匹配，在历史中间插入新内容会让之后的全部缓存失效。
113K 的 prompt 重算一次要 167 秒（实测 `read in 167882 ms`）。

---

## 六、我们需要什么帮助

理想目标是**任选其一**：

1. **引擎层面的开关**：让带图片的 prompt 也能走 layer-major（哪怕只对图片 token 特殊处理、其余走快路径）
2. **替代的快路径**：带图片时用另一种同样快的 prefill 组织方式
3. **服务端能力**：自动把历史里的旧图片替换为占位符（只保留最新 N 张），让后续请求不再是 image prompt
4. **配置技巧**：我们可能漏掉的参数组合

如果以上都不可行，退而求其次：

5. **降低 image prompt 慢路径的代价**：有没有参数能缓解（比如加大 `--prefill` chunk、调整 `--resident-budget-gib`）
6. **绕过 KV 前缀失效**：方案 E 的变体 —— 能否在不破坏前缀缓存的前提下处理图片

---

## 七、复现方法

```bash
# 1) 启动
E:\stratra\strata-tier.bat mid

# 2) 发一个纯文本长请求，观察 prefill（应该 ~1700-2500 tok/s）
# 3) 发一个带图片的请求（哪怕 283x57 的小图）
# 4) 再发纯文本长请求，观察 prefill（会掉到 ~600-680 tok/s，且不恢复）

# 查看引擎日志
grep -E "layer-major|prompt [0-9]+ tokens =" E:/stratra/logs/engine-mid.log | tail -20
```

日志关键行：
- 正常：`layer-major (layers 0..40): N tokens in M super-chunk(s)`
- 降级：`layer-major off for this prompt: an image prompt`
- 持续：`layer-major still off, 16 long prompts in a row (now: an image prompt)`

---

## 八、相关文件

| 文件 | 内容 |
|---|---|
| `E:\stratra\README.md` | 完整部署说明、四档实测、踩坑记录 |
| `E:\stratra\参数与优化方案-20261213.md` | 四档参数全表、今天的改动、根因 |
| `E:\stratra\接入指南.md` | API 接入、视觉模块用法 |
| `E:\stratra\基准测试指南.md` | 测试方法 |
| `E:\stratra\profiles\run-q4-256k-*.json` | 四档引擎配置（含完整 args 和 env） |
| `E:\stratra\logs\engine-mid.log` | 引擎原始日志（layer-major 关闭的完整上下文） |
| `E:\stratra\results\bench-results-k8v4.md` | 四档 × 3 轮基准结果（2026-12-13 最终口径） |

引擎位置：`C:\Users\<你的用户名>\AppData\Local\Strata\components\shapes\q4_lite\engine\0.1.77-windows-x86_64-cuda\strata.exe`
上游参考：https://github.com/Sisyphbaous-DT-Project/qwen4-35b-a3b-strata-4070laptop
本项目仓库：https://github.com/X1ngwang/qwen4-35b-a3b-strata-win
