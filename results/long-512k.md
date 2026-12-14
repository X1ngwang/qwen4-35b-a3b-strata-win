# long 档 512K 实测（2026-12-13）

`profiles/run-q4-512k-long.json`：
`--max-context 524288 --rope-scaling yarn --rope-scale 2 --kv k8v4 --kv-resident 20480`
`--expert-cache 1680 --vram-reserve-mib 1344 --resident-budget-gib 14 --draft-conf 0.55`

## 引擎日志（启动）

```
strata generate: rope scaling yarn, factor 2 (freq_scale 0.5, base 1e+07, mscale 1.069315),
                 --max-context 524288 against a trained context of 262144
strata generate: KV streaming: 20480 of 524288 cells per QSA layer in VRAM, the K/V in 3.98 GiB of pinned RAM
strata generate: expert cache 1680 slots, 2.67 GiB of VRAM
FileExpertSource: RAM budget 14.00 GiB: 8560 of the 13.58 GiB of experts the GPU cache does not hold
strata generate: resident RAM mode: 14.00 GiB of experts in RAM (pageable), 1680 in the GPU cache
strata serve: 1650 MiB of VRAM free with everything loaded
```

## 速度（每项 1 轮）

| 测试 | prompt tokens | prefill | decode | 结果 |
|---|---:|---:|---:|---|
| 短 prompt 中文（生成 1024） | 51 | 92.7 | **92.4** | — |
| 短 prompt 英文（生成 1024） | 48 | 77.4 | **86.7** | — |
| 短 prompt code（生成 1024） | 52 | 82.4 | **100.6** | — |
| 128K 上下文（生成 512） | 128,058 | 2079.3 | **77.9** | — |
| 350K 大海捞针（depth 0.5） | 350,054 | 1745.6 | 72.7 | **FOUND** |
| 505K 大海捞针（depth 0.5） | 504,782 | 1394.5 | 60.3 | **FOUND**（总耗时 362.7 s） |

350K 那次跑的是第一版（2000 槽 + 预留 1280 MiB）；其余都是最终配置（1680 槽 + 预留 1344 MiB）。

## 资源

| 项 | 值 |
|---|---|
| 启动后显存空闲 | 1650 MiB（`nvidia-smi` 1685 MiB） |
| 505K prefill 期间显存空闲 | 1291 MiB |
| 测完空闲 | 1627 MiB |
| strata 私有工作集 | 12.96 ~ 14.24 GB |
| strata 提交 | 28.89 ~ 29.30 GB |
| 系统可用内存 | 2.87 ~ 3.12 GiB |
| 已提交 / 提交上限 | 42.95 / 49.63 GiB |
| 专家池（RAM） | 13.58 GiB（全池，零读盘） |
| 锁页 KV | 3.98 GiB（256K 档是 1.99 GiB） |

## 对照 256K 的 long 档（2000 槽，预算 14）

| | 256K long | 512K long |
|---|---:|---:|
| 短 prompt（中 / 英 / code） | 115.5 / 106.9 / 127.2 | 92.4 / 86.7 / 100.6 |
| 128K 上下文 decode | 93.1 | 77.9 |
| 启动后显存空闲 | 1755 MiB | 1650 MiB |
| 系统可用内存 | ~5 GiB | ~3 GiB |
| 锁页 KV | 1.99 GiB | 3.98 GiB |

短 prompt 慢 18~20%，128K decode 慢 16%，换来 2 倍上下文。

## 注意

- **rope 缩放整个运行期生效**（短 prompt 也一样）。官方文档：训练范围内开了缩放就是「a slightly different model」。
- 上下文超过 262144 必须配 `--rope-scaling`，显式写 `--rope-scaling none` 会被引擎拒绝。
- 引擎的显存警告线：请求开始时显存空闲低于 **1024 MiB**，Windows 可能把显存挪到系统内存，decode 掉到几 tok/s。
  512K prefill 期间实测 1291 MiB，仍在线上；再往上加槽数就会踩线。
- 512K 的锁页 KV 翻倍（1.99 → 3.98 GiB），所以内存余量从 ~5 GiB 降到 ~3 GiB —— 这一档不适合同时开浏览器看视频。
