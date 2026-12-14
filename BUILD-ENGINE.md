# 自己编译 Strata 引擎（Windows · CUDA 13 · sm_86）

本仓库的 `bin/strata.exe` 就是这样编出来的。全流程脚本化，**编译全程不碰显存**（纯 CPU+内存），
但需要 **8–16 GB 空闲内存** —— 跑着模型时内存不够，必须先 `strata-tier.bat stop`。

## 0. 一次性的工具链

| 组件 | 版本 | 备注 |
|---|---|---|
| CUDA Toolkit | **13.0**（13.0.1 即可） | `nvcc --version` 要显示 `release 13.0`；**CUDA 13 的 DLL 在 `bin\x64\`**，不是 `bin\` |
| VS Build Tools 2022 | MSVC 14.44 | 需要「使用 C++ 的桌面开发」+ Windows SDK |
| CMake | ≥ 3.24 | 引擎要求 |
| Ninja | 1.13 | 构建脚本默认生成器 |
| Python | 3.10+ | 跑 `tools/packaging/*.py` |

## 1. 取源码并打补丁

```bash
git clone https://github.com/Niko1221/Strata.git strata-src
cd strata-src && git checkout --detach 84b1e8307f54
git apply ../patches/qwen4-layer-major-cached-images-0.1.77.patch
git diff --stat        # 应为 3 files, +18 −12
```

## 2. 环境变量

```bat
set CUDA_PATH_V13_0=C:\Program Files\NVIDIA GPU Computing Toolkit\CUDA\v13.0
set SHAPE=q4_lite
set ARCHS=86                  :: 只编 RTX 3080 需要的架构，时间砍到 1/3
set STRATA_KEEP_SYMBOLS=0     :: 不产 PDB
set BUILD_JOBS=5
set PATH=<cmake>\bin;<ninja>;%CUDA_PATH_V13_0%\bin\x64;%CUDA_PATH_V13_0%\bin;%PATH%
```

⚠️ **`bin\x64` 必须在 PATH 里**。CUDA 13 的 `cublas64_13.dll` / `cublasLt64_13.dll` 在这个子目录，
而 `strata.exe` 是静态导入它们的 —— PATH 缺了它，构建脚本最后那步
`strata.exe --geometry` 会输出空字符串并报 `says --geometry '', not 'q4_lite'`。

## 3. 编译

```bat
python tools\packaging\build_cuda_windows.py cuda13
```

流程：configure → 编 `strata`（主引擎）→ 校验 `--geometry == q4_lite` → 编 `strata-q4-lite`
→ 编 `strata-vision` → `package_engine.py`（从 CUDA 目录复制 cublas DLL、写 `engine-component.json`）
→ `binary_deps.py` 校验依赖。

输出：`out-engine-win-cuda13\<版本>-windows-x86_64-cuda-cuda13\`

> **目录名里是引擎的 `project(VERSION)`（`0.1.75.2`），不是客户端版本 `0.1.77`。** 别按 0.1.77 去找。

在 i5-12600KF / 32 GB / RTX 3080 上实测：**全量约 46 分钟**（q4lite 那段 4 架构 CUDA 占大半）。

## 4. 两个真实踩过的坑

### 4.1 `py` 启动器不存在 → 打包阶段 exit 1

`tools\packaging\build_vision_windows.bat` 末行是 `py -3 package_engine.py --stamp-vision ...`。
如果机器上只有某个嵌入版 Python（没有 `py` 启动器），编译本身全过、却死在最后一步。

做法：放一个垫片在最前面（纯 ASCII + CRLF）：

```bat
@echo off
setlocal EnableDelayedExpansion
set "PY=C:\path\to\python.exe"
set "A="
for %%x in (%*) do if /i not "%%~x"=="-3" set "A=!A! %%~x"
"%PY%" !A!
exit /b %ERRORLEVEL%
```

### 4.2 在沙箱 / 受限环境里 `reg.exe` 被拦 → vcvars 拿不到 Windows SDK

现象：`fatal error C1083: 无法打开包括文件 "stdio.h" / "crtdbg.h" / "stddef.h"`，
编译命令里只有项目 `-I`，**一条 UCRT/SDK 的 include 都没有**。

原因：`build_cuda_windows.py` 的 `msvc_env()` 调 `vcvars64.bat` 取环境，而 vcvars 找 Windows SDK
依赖 `reg query`。`reg.exe` 一旦被拦，MSVC 头在、SDK 头不在。

做法（不改脚本）：在启动编译的那个会话里显式把环境摆好，`msvc_env()` 会在
`shutil.which("cl")` 处直接短路返回，不再去跑 vcvars：

```powershell
$msvc = 'C:\Program Files (x86)\Microsoft Visual Studio\2022\BuildTools\VC\Tools\MSVC\14.44.35207'
$sdk  = 'C:\Program Files (x86)\Windows Kits\10'; $sv = '10.0.26100.0'
$cuda = 'C:\Program Files\NVIDIA GPU Computing Toolkit\CUDA\v13.0'
$env:INCLUDE = "$msvc\include;$sdk\Include\$sv\ucrt;$sdk\Include\$sv\shared;$sdk\Include\$sv\um;$sdk\Include\$sv\winrt;$cuda\include"
$env:LIB     = "$msvc\lib\x64;$sdk\Lib\$sv\ucrt\x64;$sdk\Lib\$sv\um\x64;$cuda\lib\x64"
$env:PATH    = "$msvc\bin\Hostx64\x64;$sdk\bin\$sv\x64;$cuda\bin\x64;" + $env:PATH
```

冒烟判据：`cl /std:c++20 /MT /c` 一个同时 `#include <cstdio>`、`<windows.h>`、`<cuda_runtime.h>` 的文件 → exit 0。
`cuda_runtime.h` 也必须在 INCLUDE 里（CMake 对纯 CXX 翻译单元不一定补 CUDA include）。

## 5. 换进现成安装

`profiles/*.json` 里 `exe` 是**绝对路径**，`server.py` 对绝对路径不做清单/签名校验 —— 直接覆盖文件即可：

```bat
:: 1) 备份（只需一次）
xcopy /E /I /H "<Strata>\components\shapes\q4_lite\engine\0.1.77-windows-x86_64-cuda" "<你的备份目录>"

:: 2) 停引擎后覆盖（目录名不要改，profile 指向原名）
strata-tier.bat stop
xcopy /E /I /H /Y "<构建输出>\*" "<Strata>\components\shapes\q4_lite\engine\0.1.77-windows-x86_64-cuda\"
```

## 6. 验收

```bash
strata.exe --geometry          # q4_lite
strata.exe --version           # strata 0.1.75.2
```

启动后：纯文本 prefill 应在 1700–2500 tok/s；发一张图、再发纯文本长请求，
日志应出现 `layer-major (layers 0..40): ...` 而不是 `an image prompt`。

## 7. 回滚

停引擎 → 把备份目录里的文件覆盖回去 → 重启。`engine-component.json` 会一并回滚，哈希自洽。
