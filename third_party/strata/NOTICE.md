# NOTICE — 关于本仓库分发的 Strata 引擎二进制

`bin/strata.exe` 是 **Strata 引擎的非官方自编译版本**，用于本仓库的 Windows 部署。

## 来源与许可

- 上游：https://github.com/Niko1221/Strata
- 许可证：**MIT**（全文见同目录 `LICENSE`，Copyright (c) 2026 Niko1221 and the Strata contributors）
- 源码版本：commit `84b1e8307f54`（对应官方 0.1.77 引擎包）
- 构建机器：Windows 11 / MSVC 19.44 / CUDA 13.0.88 / 只编译 `sm_86`

## 相对上游的改动

只应用了本仓库 `patches/qwen4-layer-major-cached-images-0.1.77.patch`（3 文件，+18 −12），
其余为上游原样代码。没有其他改动、没有混淆、没有额外网络行为。

引擎自报版本 `strata 0.1.75.2`、几何 `q4_lite`（与上游构建一致的命名）。

## 未包含的东西

| 未包含 | 原因 |
|---|---|
| `cublas64_13.dll` / `cublasLt64_13.dll` | NVIDIA CUDA 运行库，请从你自己的 CUDA 13.0 安装目录取（`bin\x64\`） |
| `strata-q4-lite.exe`（369 MB） | 未被本仓库任何脚本使用，体积过大 |
| 模型权重（GGUF） | 版权与体积原因，按上游与量化作者的方式自行获取 |
| 签名 / `component` 清单签名 | 自编译产物，`engine-component.json` 的 `signature` 为 `null` |

## 声明

- 本仓库与 Strata 项目作者**无隶属或背书关系**，二进制仅供个人部署与本仓库文档配套使用。
- 若上游认为本分发方式不妥，请开 issue，作者会移除二进制、仅保留补丁与构建说明。
- SHA256 见 `bin/SHA256SUMS.txt`，构建元数据见 `bin/BUILD.json`。
- 二进制里留有 7 条 nvcc 记录的源文件路径（`D:/strata-build/src/strata-src/engine/src/...`），
  是 CUDA 编译器的正常产物，**不含用户名或其他个人信息**；介意的话请按 `BUILD-ENGINE.md`
  在自己的目录下重编（约 46 分钟）。
