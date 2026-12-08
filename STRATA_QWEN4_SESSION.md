# Strata Qwen4-35B-A3B 部署会话记录

> 生成时间：2026-12-08 23:29 | 会话即将重置，此文件用于跨会话保留关键上下文

---

## 一、硬件与环境

| 项目 | 值 |
|---|---|
| GPU | NVIDIA RTX 3080 **10 GB**（sm_86，Ampere），驱动 610.88，CUDA 13.3 |
| RAM | 32 GB |
| OS | Windows 10 专业版 64 位 |
| E 盘 | 733 GB，当前剩余约 212 GB（72% 已用） |
| 当前运行 | **llama-server**（PID 21116，占显存 8.3 GB / 10 GB），WorkBuddy 会话跑在其上 |
| ⚠️ 不可停 llama-server | 停了 = 自断会话。Strata 启动需要独占显存，与 llama 共存会 OOM |

---

## 二、Strata 安装位置与版本

- **Terminal**：`C:\Users\<你的用户名>\AppData\Local\Strata\terminal\0.1.77\`
  - 入口：`bin\strata.cmd`（已加入用户 PATH，重开终端生效）
  - 版本：strata 0.2.29（build 0.1.77，python 3.12.15 内置）
  - 自带 vendored gguf-py：`third_party\strata-gguf-py\`
  - 自带 tools：`tools\`（split/pack/mtp_fetch/mtp_pack/mtp_rt 等）
- **引擎**：`C:\Users\<你的用户名>\AppData\Local\Strata\components\shapes\q4_lite\engine\0.1.77-windows-x86_64-cuda\`
  - strata.exe（243 MB）、strata-q4-lite.exe（387 MB）、strata-vision.exe（1.2 MB）
  - CUDA 13，支持 sm_75/86/89/120，最低驱动 580.65
  - engine-component.json 有 ed25519 签名

---

## 三、模型文件状态

### 原始 GGUF（Unsloth，llama.cpp 可直接用）

位置：`E:\model\qwen4-35B-A3B\`

| 文件 | 大小 | SHA256 | 状态 |
|---|---|---|---|
| Qwen4-35B-A3B-UD-IQ4_XS-00001-of-00002.gguf | 20.5 GB | `513d029c8c267ee07c9d6742dd9958629bb73d4046604524ce3a6734b813120c` | ✅ 与 Strata 官方 pin 一致 |
| Qwen4-35B-A3B-UD-IQ4_XS-00002-of-00002.gguf | 11.5 GB | `419b93856e79a6f2338160d98d3b6b75042c57786af92c3010405b7b808dc4b4` | ✅ PLE n-gram 表（IQ4_NL，type 20，shape [128, 160003584]），与 Strata 期望的 Q4_K_XL-00002 字节相同 |
| mmproj-BF16.gguf | 0.9 GB | `db3ccef727493272bd338ca87a3e186caaf5fe442118de1c561f7e07ac15a70e` | ✅ 视觉投影器 |

### 预处理产物（Strata 引擎专用）

位置：`E:\model\qwen4-35B-A3B\prepared\`

| 产物 | 大小 | 生成方式 |
|---|---|---|
| trunk40.gguf | 19.9 GB | `tools/qwen4_split_gguf.py --gguf shard1 --out trunk40.gguf`（40 层主干，1021 张量，剔除 MTP 块 blk.40） |
| pack-UD-IQ4_XS/ | 0.8 GB | `tools/iq_pack.py --gguf trunk40.gguf --out pack --compat-bf16`（901 张量，arena 0.75 GiB，302 张量 Q8_0→BF16） |
| mtp-rt/ | ~~2.6 GB（错误，已废弃）~~ → **553 MB（正确）** | ⚠️ 之前用 `mtp_fetch.py` 默认源（Flash-Next，2560/640/512）拉错了！正确做法：**直接从原始 shard1 的 blk.40 提取**：`qwen4_mtp_rt.py --gguf shard1 --out mtp-rt-native --experts native`（维度 256专家/2048/512，553 MB）。当前正确版本在 `E:\model\qwen4-35B-A3B\prepared\mtp-rt-native\`，已复制到 Strata 目录。错误版本备份为 `mtp-rt.wrong-backup` |

### Strata 实际使用的目录（✅ 已就位）

位置：`E:\model\-Qwen4str\models\qwen4-35b-a3b\`（注意是 `models\` 子目录，不是 `-Qwen4str\` 根下）

- `--data-dir "E:\model\-Qwen4str"` 时，Strata 内部自动拼 `models\qwen4-35b-a3b\`
- 已把全部 6 项文件放到此目录：shard1、shard2（重命名）、mmproj、trunk40、pack、mtp-rt
- 三个 GGUF 的 SHA256 在此目录重新校验通过（与官方 pin 一致）
- **已打 `.done` 标记**：`shard1.gguf.done` / `shard2.gguf.done` / `mmproj.gguf.done`（内容任意文本即可）
- `--plan` 验证结果：`Nothing to download: the model is already on this computer.` ✅
- ⚠️ 旧的错误目录 `E:\model\-Qwen4str\qwen4-35b-a3b\`（无 models\）是冗余副本，可删
- ⚠️ HF 官方源下载的文件是**坏的**（shard1 SHA = `9ac1d6...`，非官方 `513d029c...`），下完也会校验失败转 `.bad`。这是之前一直重下的真正原因。已删掉 `.bad`/`.part`。绝不能让 Strata 从 HF 重下。

---

## 四、关键发现与踩坑记录

### 4.1 GGUF 可用性
- **GGUF 完全可用**，但 Strata 不是直接加载，需预处理：split→trunk40 + iq_pack→pack
- `--model-path` 直接指原始分片**不行**（报"not a model size Strata knows"）
- `--family qwen` 指向的是 **Qwen3.8-Flash-Next**（94 GB），不是 Qwen4-35B-A3B
- **正确 family/model**：`--family qwen4-35b-a3b --model UD-IQ4_XS`

### 4.2 iq_pack 踩坑
- `iq_pack.py --gguf` 必须喂 **trunk40.gguf**（预处理后的主干视图），不能喂原始分片
- 必须加 `--compat-bf16`（302 个 hyper-connection/ssm 张量 Q8_0→BF16，最大误差 0.0156）

### 4.3 MTP 踩坑（重要，导致过启动失败）
- ❌ **错误做法**：用 `mtp_fetch.py` 默认源（= `Qwen/Qwen3.8-Flash-Next`，revision `de4b8e4d...`）拉 MTP 张量，维度 2560/640/512、512 专家。启动报 `mtp: experts.txt geometry does not match`，exit code 1
- ✅ **正确做法**：Qwen4-35B-A3B 的 MTP 块 `blk.40` **就在原始 shard1 里**，直接从模型文件提取，无需下载：
  ```
  tools/qwen4_mtp_rt.py --gguf <shard1> --out <mtp-rt> --experts native
  ```
  生成 `experts.txt` 应为 `n_expert 256 / n_embd 2048 / n_ff 512`，experts.bin 553 MB
- 若必须从 HF 拉：正确 repo 是 `Qwen/Qwen4-35B-A3B`（revision `e45bb9529f2e6c3f4c2c91984926a3e1619f296d`），不是 Flash-Next
- 注：`STRATA_SOURCE=modelscope` 会忽略 `STRATA_MTP_REVISION`，且 repo 名仍是 Flash-Next——别用它拉 Qwen4 的 MTP

### 4.4 .done 标记机制
- Strata 用 `.done` 标记文件（基于路径+大小+修改时间的 SHA1 hash）判断"已下载"
- 手动复制文件**不会**触发识别，Strata 仍会重下
- 标记存在 `ROOT/marks/<hash>.done`

### 4.5 PLE 表说明
- shard2 = `per_layer_token_embd.weight`，type 20（IQ4_NL），只有 1 个 tensor
- **所有量化版本共用同一份 PLE 表**（字节相同），只是 Unsloth 文件名带量化名
- Strata 期望文件名 `Qwen4-35B-A3B-UD-Q4_K_XL-00002-of-00002.gguf`，与 IQ4_XS-00002 字节一致

---

## 五、推荐启动参数（RTX 3080 10 GB）

```cmd
strata launch --family qwen4-35b-a3b --model UD-IQ4_XS ^
  --context 128k --kv int8 --parallel 1 ^
  --mtp on --drafting mtp --vision off ^
  --data-dir "E:\model\-Qwen4str" --tune quick --open
```

| 参数 | 值 | 依据 |
|---|---|---|
| context | 128k | Strata 默认 DEFAULT_CONTEXT=131072；10 GB 卡建议 128K |
| kv | int8 | 官方默认，KL 0.0070 与 fp16 几乎无损；每 token 10,560 B |
| parallel | 1 | 10 GB 卡专家槽 ~2700/10240，多槽挤占专家缓存 |
| mtp | on | MTP_AUTO_MIN_VRAM_GIB=6.0，10 GB 满足；3080 实测 +27%（100→127 tok/s） |
| drafting | mtp | spec 3（MTP_SPEC_DEFAULT=3，3080 上 K=3 优于 K=4） |
| vision | off | mmproj 902 MB，10 GB 卡开视觉挤占专家缓存 |
| 引擎默认 | --expert-cache auto --prefill 4096 --vram-reserve-mib 512 | GGUF_RUN_ARGS；3080 WDDM 底线会抬到 960 MiB |
| kv-resident | 自动 32768 | ≥64K 上下文时引擎自动加（10 GB 卡 + ≥16 GB RAM），旧 KV 页流到 pinned RAM |

### 桌面启动 bat
- 路径：`E:\新建文件夹 (2)\启动Strata-Qwen4.bat`
- 内容已更新 data-dir 为 `E:\model\-Qwen4str`

---

## 六、待办与下一步

### 用户手动启动（当前阶段）
1. 双击桌面 `启动Strata-Qwen4.bat`（bat 内容已正确，data-dir=`E:\model\-Qwen4str`）
2. ✅ 下载已绕过（`.done` 标记 + `--plan` 确认 Nothing to download）
3. Strata 可能重新生成 trunk40/pack（几十秒，不下载，无妨）
4. 启动服务，浏览器开 `http://127.0.0.1:8080`

### ✅ 显存冲突已解除
- WorkBuddy 已被用户切到**云端**，不再依赖本地 llama-server
- llama-server 已停（PID 21116 不在了），显存仅占 1.2 GB / 10 GB，**Strata 可独占启动，不会 OOM**
- 当前模型身份：云端模型（非本地 llama.cpp）

### 待清理（启动成功后）
- 删 `E:\model\-Qwen4str\qwen4-35b-a3b\`（无 models\ 的冗余副本，约 35 GB）
- 原目录 `E:\model\qwen4-35B-A3B\`（53 GB）保留——里面有已校验的原始 GGUF，llama.cpp 兜底要用，别急着删

### 兜底方案（若 Strata 跑不通）
- 原始 GGUF（shard1 + shard2）llama.cpp 可直接用，无需预处理
- llama.cpp 参数：`--n-gpu-layers 99 --ctx-size 131072 --cache-type-k q8_0 --cache-type-v q8_0`
- 当前 llama-server 已在跑，说明 llama.cpp 路线已验证可行

---

## 七、关键文件路径速查

| 用途 | 路径 |
|---|---|
| Strata terminal | `C:\Users\<你的用户名>\AppData\Local\Strata\terminal\0.1.77\` |
| Strata 引擎 | `C:\Users\<你的用户名>\AppData\Local\Strata\components\shapes\q4_lite\engine\0.1.77-windows-x86_64-cuda\` |
| 原始 GGUF | `E:\model\qwen4-35B-A3B\` |
| 预处理产物 | `E:\model\qwen4-35B-A3B\prepared\` |
| Strata data-dir | `E:\model\-Qwen4str\` |
| 桌面 bat | `E:\新建文件夹 (2)\启动Strata-Qwen4.bat` |
| 工作日志 | `E:\stratra\.workbuddy\memory\2026-12-08.md` |
| Strata 工具 | `C:\Users\<你的用户名>\AppData\Local\Strata\terminal\0.1.77\tools\` |
| Strata 文档 | `C:\Users\<你的用户名>\AppData\Local\Strata\terminal\0.1.77\docs\TERMINAL_LAUNCH.md` |

---

## 八、会话重置注意事项

- **KV CACHE 全部 miss**：以 140K 上下文、500 token/s 计，预处理上下文需 ~5 分钟
- 重置后请先读本文件恢复上下文
- **当前 WorkBuddy 是云端模型**，llama-server 已停，显存空闲，Strata 可直接启动
- 若 Strata 已启动成功，检查 `http://127.0.0.1:8080` 是否可访问
- 若 Strata 启动失败，先看终端报错（可能 MTP 层重建失败或 pack 重生成问题）

---

## 九、最新进展（2026-12-08 23:53）

**问题**：用户手动启动 Strata 后，HF 官方源下载的 shard1 是坏文件（SHA `9ac1d6...` ≠ 官方 `513d029c...`），校验失败转 `.bad`，然后无限重下，速度仅 6 MB/s，32.9 GB 要下很久。截图显示 62% / 2.3 of 32.9 GB。

**诊断**：
1. 用户把文件复制到了 `E:\model\-Qwen4str\qwen4-35b-a3b\`，但 Strata 实际找的是 `E:\model\-Qwen4str\models\qwen4-35b-a3b\`（差 `models\` 一层）→ 看不到文件，触发重下
2. 手动复制的文件没有 `.done` 标记 → 即使位置对，Strata 也不认
3. HF 源本身返回坏文件 → 即使下完也是 `.bad`

**解决（已完成）**：
1. 用户按 `s` 停掉下载
2. 用户把 6 项文件挪到正确目录 `models\qwen4-35b-a3b\`
3. 校验三个 GGUF 的 SHA256 全部通过
4. 打三个 `.done` 标记（`文件名.gguf.done`）
5. `--plan` 验证：`Nothing to download` ✅

**下一步**：用户双击桌面 bat 启动，Strata 应从本地文件直接加载。