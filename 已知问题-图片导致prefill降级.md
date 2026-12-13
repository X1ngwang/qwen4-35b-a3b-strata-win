# 已知问题：prompt 含图片会让整个 prefill 降级约 2.5–3 倍

> 状态：**无解**，需等上游让 `layer-major` 支持图片 token。
> 相关上游 issue：[#7025](https://github.com/Niko1221/Strata/issues/7025)、PR [#6780](https://github.com/Niko1221/Strata/pull/6780)

## 现象

prompt 里只要带图片，**整个 prompt** 的 prefill 速度从 ~1700–2530 tok/s 掉到 ~600–680 tok/s。
图片本身只有几十个 token，代价却是全额的不按图片大小计。

## 实测（mid 档，256K 上下文，2026-12-09 旧配置）

> 详细版见 `问题-图片导致prefill降级.md`。下面的数字是旧配置测的（现在 mid 的纯文本 64K prefill 是 2423），
> 但「带图就整条关掉 layer-major」这个现象没变。

| prompt | layer-major | prefill |
|---|---:|---:|
| 纯文本 | on | 2524.7 tok/s |
| 纯文本（续读，pos0≠0） | on | 1888.4 tok/s |
| **含 1 张 47 token 的图** | **off** | **594.5 tok/s** |

关键证据：read 量从 5.6K 涨到 113K，速率始终卡在 600–680 —— 排除「固定开销摊不开」，
是整条 prefill 路径被换成了慢路径。

## 根因

`layer-major` 是 prefill 的核心加速路径（按层组织，each layer's experts are read once per super-chunk）。
引擎在进入 layer-major 前有一个硬编码拦截分支，关闭原因包括：

```
an image prompt      a prompt with pictures     a short prompt
a continuation read (pos0 != 0)    the KV and expert caches    ...
```

**只要 prompt 含图片 token，就命中 `an image prompt`，整条 layer-major 关闭。**

已穷举引擎二进制里 30+ 个 `STRATA_PREFILL_*` 环境变量，**没有任何一个能绕过**：
`STRATA_PREFILL_LAYER_MAJOR=0` 只能整体关掉（更慢），`STRATA_PREFILL_LM_FORCE` 只对 layer split 有效。

## 降级是「每请求」判定的，不是引擎级粘性

同一引擎实例内，不含图片的请求照样全速（实测 33840 token 冷读跑出 1957 tok/s）。

但客户端每轮重发完整历史，图片一直在里面 → 后续每个请求都是 image prompt → 表现为「永久降级」。

**所以新开一个不含图片的对话窗口是全速的。**

## 上游状态

维护者已在 [#7025](https://github.com/Niko1221/Strata/issues/7025) 确认这是引擎的缺口：

> a request with images skips the prefix match, the prompt-end checkpoint and the shared prefix,
> so every turn reads the whole prompt again and encodes every picture again.
> This is the same on all backends, because the check is in the shared serve loop.
> **It is a gap, not a limit of the model.**

PR [#6780](https://github.com/Niko1221/Strata/pull/6780)（未合并）解决的是**前缀复用**和**图片 embedding 缓存**，
**没有触及 layer-major**。所以这个问题目前没有 PR 在做。

## 官方建议的临时方案

> clients can avoid the slow turns by **not sending old pictures again
> (describe them in text once the picture work is done)**.

即：当前轮照常发图（用原生视觉），之后把历史里的旧图换成文字描述。

| 轮次 | 是否有图 | layer-major | 速度 |
|---|---|---|---|
| N（要看图） | 有 | off | 慢（必要） |
| N+1（旧图已转文字） | 无 | on | 全速 |

代价：替换历史时会破坏一次前缀缓存，之后重建并保持高位。

## 已排除的方案

| 方案 | 结论 |
|---|---|
| 重启引擎 | 上下文有图时冷读一样慢，且丢全部缓存 |
| 不发图 | 业务上不可行（PDF 排版检查必须看图） |
| 双实例分流 | 10 GB 显存装不下两个实例 |
| 配置/环境变量绕过 | 已穷举，无解 |
| 外挂小 VLM 识图（Sidecar） | 浪费 Qwen4 原生多模态，且抢内存 |

## 真正的解法

需要上游让 layer-major 支持图片 token（哪怕只对图片所在 chunk 回退慢路径、
其余文本部分仍走快路径）。目前只能提 Feature Request。

---

**注意**：本仓库的基准测试数据都是**纯文本**测的，不受此问题影响。
