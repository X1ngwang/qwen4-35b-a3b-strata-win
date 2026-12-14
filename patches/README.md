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

## 已知盲区

**前缀缓存丢失时补丁无效**：整段重读（`prompt N tokens = 0 reused + N read`）时图片落在实读区间，
仍会关掉 layer-major。日志实测有一次 84.8K 全量重读 = 583 tok/s / 145 秒。
去治根因要看服务端会话缓存（`--conversation-cache-mib`，默认按空闲内存只有 1 GiB，
147K 会话的快照要 1.4–2.1 GiB，会 `skip parking`）。

## 上游

- issue [#7025](https://github.com/Niko1221/Strata/issues/7025) —— 维护者确认「It is a gap, not a limit of the model」
- PR [#6780](https://github.com/Niko1221/Strata/pull/6780) —— 未合并，且未触及 layer-major
- 补丁逻辑来源：`Sisyphbaous-DT-Project/qwen4-35b-a3b-8gb-vram-512k-146toks`（针对 0.1.73）
