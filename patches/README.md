# layer-major + 缓存前缀里的图片（0.1.77 补丁）

## 它解决什么

引擎原本按「**整个请求里有没有图**」决定是否关闭 `layer-major` prefill 加速：

```
strata prefill: layer-major off for this prompt: an image prompt
```

但图片一旦进入前缀缓存（`pos0` 之前），本次实读区间里其实一个图片 token 都没有 ——
整条 100K+ 的 prompt 却因为几十个历史图片 token 被连带降级 2.5–3 倍。

补丁把判断从「整个请求有没有图」改成「**本次实读区间 `[pos0, pos0+n)` 有没有图**」。

## 改了什么（3 文件 / +18 −12）

| 文件 | 改动 |
|---|---|
| `engine/include/strata/prefill/prefill.hpp` | `run()` 增加 `bool allow_cached_images = true`；`lm_prepare` / `lm_prepare_chain` 增加 `bool has_img` |
| `engine/src/prefill/prefill.cpp` | 门禁由 `embd_rows != nullptr` 改为 `embd_rows != nullptr && (split \|\| has_img)`；`run()` 里按 `[pos0, pos0+n)` 重扫 `embd_rows` 得出 `has_img` |
| `engine/src/program/generate.cpp` | 单请求入口传 `admit_slot < 0`（只有非批槽请求启用重扫） |

门禁 `admit_slot < 0` 意味着：**批槽、多卡 layer split 仍然走旧逻辑**，行为不变。

## 应用

```bash
git clone https://github.com/Niko1221/Strata.git strata-src
cd strata-src
git checkout --detach 84b1e8307f54          # 与 0.1.77 引擎包一致的 commit
git apply ../patches/qwen4-layer-major-cached-images-0.1.77.patch
```

补丁针对 `84b1e8307f54`。其他 commit 上 `git apply` 可能失败（行号会漂），
逻辑本身与 0.1.73 的原作者版本一致，可手工适配。

## 生效前提

- 单请求（`parallel = 1`，即 `admit_slot < 0`）
- 单卡（无 layer split）
- 图片**已经在前缀缓存里**（`pos0` 之前）—— 这是常态，实测命中 98–99%

## 实测（RTX 3080 10 GB / mid 档 / 256K）

场景：先发 1 张 283×57 小图，再把**同一段历史（图仍在里面）**+ 长文本尾巴发出，
prompt 5719 token（48 复用 + 5671 实读）：

| 引擎 | 日志 | 速度 |
|---|---|---:|
| 原版 0.1.77 | 无 layer-major 行，整条慢路径 | **553.8 tok/s** |
| 本补丁 | `layer-major (layers 0..40): 5667 tokens in 1 super-chunk(s)` | **1973.8 tok/s** |

纯文本无退化：64K prefill 2330 tok/s、128K 2407 tok/s。

## 已知限制：KV cache 未命中时补丁无效（当前无解）

补丁的判断依据是「本次实读区间 `[pos0, pos0+n)` 有没有图」，所以**它只在图片位于前缀缓存里时生效**。

KV cache 未命中时 `pos0 = 0`，整段 prompt 重读，图片 token 必然落在实读区间内 → `has_img = true`
→ `layer-major` 仍整条关闭。**这是补丁的边界，不是 bug**：引擎的 layer-major 批次结构装不下
图片嵌入的形状，只能整条关。

触发场景（任一）：

- 引擎重启 / 冷加载
- 切换聊天窗口、KV 被覆盖（会话没被 park；`--conversation-cache-mib` 默认按空闲内存只给 1 GiB，
  147K 会话快照要 1.4–2.1 GiB，日志里会写 `conversation cache: skip parking`）
- 客户端改写历史（编辑消息 / 重新生成 / 换分支）→ 前缀对不上
- 上下文被截断、checkpoint 全丢

实测（RTX 3080 / mid 档，同一段 84.8K 含图历史）：

| 状态 | 日志 | prefill |
|---|---|---:|
| KV 命中（图在缓存前缀里） | `layer-major (layers 0..40): ...` | **1973.8 tok/s** |
| KV 未命中（整段重读、图在实读区间） | `layer-major off for this prompt: an image prompt` | **582.8 tok/s**（145 秒读完） |

582.8 就是这张卡「没有 layer-major」时的正常 prefill 水平（500–600）。decode 不受影响，只在读入阶段慢。

缓解手段（都不能根治）：

1. 加大 `--conversation-cache-mib` 让会话能 park，避免整段重读
2. 当前轮发图、之后把历史里的旧图换成文字描述（官方建议；替换那一次仍会 miss）
3. 客户端把旧上下文压成纯文本摘要（图片不再出现在 prompt 里，问题自然消失）
4. 批处理场景一次加载到底，不中途重启/换窗口

要根治需要改引擎：让 layer-major 的批次结构容纳图片嵌入行（图片行单独走 chunk-major、
其余位置继续 layer-major）。本补丁没有触及这部分。

## 上游

- issue [#7025](https://github.com/Niko1221/Strata/issues/7025) —— 维护者确认「It is a gap, not a limit of the model」
- PR [#6780](https://github.com/Niko1221/Strata/pull/6780) —— 未合并，且未触及 layer-major
- 补丁逻辑来源：`Sisyphbaous-DT-Project/qwen4-35b-a3b-8gb-vram-512k-146toks`（针对 0.1.73）
