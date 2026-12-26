# Xiaomi Civi 1S · zijin

本项目把 Xiaomi Civi 1S（K9E，SM7325）的普通硬件驱动移植到 5.4.302 qGKI 内核。B 方案保留原厂 HyperOS V816.0.12.0.ULPCNXM 的用户空间与固件，内核、设备树和独立驱动需要配套重建。

**[四组驱动源码验证](https://github.com/Piracola/Xiaomi-Civi-1S/actions/runs/51916861070)均通过。** 设备树指向 WCN6750。本机对应的两套配置分别生成 110 和 105 个独立模块。另两套使用 QCA6490 做源码对照。原厂清单的 392 个位置在四组结果的并集中均有编译或内置证据。实机启动、充电、屏下指纹等功能仍待验证。本仓库只发布源码、补丁和验收记录，没有可直接使用的手机镜像。

[逐项进度](docs/driver-progress.csv) · [四组构建与摘要](docs/build-summary.csv) · [装载顺序](docs/load-plan.csv) · [风险与实机验证方案](docs/compatibility.md)

[四组构建](https://github.com/Piracola/Xiaomi-Civi-1S/actions/runs/51928385623)均通过模块目录和依赖的离线检查。本机模块版的 106 份常规模块及索引单独压缩后约占 12.9 MiB。这次测量只覆盖[模块目录](docs/integration.md)。

**[完整配套验收](docs/assembly.md)仍限离线，暂不可刷。** 新的[四组构建](https://github.com/Piracola/Xiaomi-Civi-1S/actions/runs/51939362824)补上电池认证传输、回写限流和存储相关配置。本地模块版已重建 boot、vendor_boot、vendor 和测试清单，保留原厂 DTBO。原厂完整更新包的 28 个分区、两套 AVB 签名链和接口兼容性检查均通过。额外的 SELinux 严格编译在原厂和候选上都未通过。设备是否接受测试签名、能否独立恢复仍待确认。版本和摘要见[分批记录](docs/assembly.csv)。

## 从哪里开始

| 要核对的内容 | 记录 |
| --- | --- |
| 版本、分区和文件身份 | [原厂输入与判据](docs/stock-sources.md) · [原厂清单](docs/stock-manifest.csv) |
| 早期启动、恢复、板型和模块依赖 | [加载限制](docs/loading.md) · [合并设备树检查](tests/board.py) |
| 充电、温度、限流与电量上报 | [K8 充电协议和显示曲线](docs/charger.md) |
| 屏幕、温控、息屏与指纹 | [面板与高亮](docs/display.md) · [HyperOS 显示服务](docs/display-hal.md) · [触控与指纹](docs/touch.md) · [GT9916](docs/gt9916.md) |
| 无线、存储、红外 | [无线唤醒和两种芯片](docs/wlan.md) · [DDR 与 UFS](docs/ufs.md) · [红外](docs/infrared.md) |
| 相机、闪光灯与音频 | [相机和声卡依赖](docs/media.md) · [相机日志](docs/camlog.md) |

## 编译与复核

工程固定在 [5.4.302 硬件分支 3ef794938be9](https://github.com/Piracola/android_kernel_xiaomi_sm8350/tree/3ef794938be970de06b7d8f80e2cc12df53c57fa)。该提交已经包含[第一轮硬件补丁](patches/zijin-hardware.patch)，从旧的 [0d964cde0625](https://github.com/Piracola/android_kernel_xiaomi_sm8350/commit/0d964cde06255c54f09c3d8c38485c4dbceda3df) 重建时才需要应用一次。

[GitHub Actions 工作流](.github/workflows/compat.yml)支持手工重跑。它在独立目录按顺序应用补丁，导入[驱动源码](drivers/zijin/)和经摘要校验的公开文件，编译 Image、模块及设备树，再检查主机模拟、ARM64 ELF、导入导出版本、板级连接和模块依赖。每组保留诊断报告 14 天，长期复核可用仓库中的 CSV 与对应提交。版本末尾的 `-dirty` 来自临时内核树上的移植改动。

内置版将 `msm_drm`、`xiaomi_touch`、`synaptics_tcm_spi`、`synaptics_tcm_core_module` 和 `goodix_fod` 编入内核。模块版将这五项单独编译。建议先评估本机的 `modular-6750`，便于比对原厂早期显示模块的位置，同时保留 `builtin-6750` 评估探测时序。两套配置都不能直接搭配原厂 5.4.274 模块。

## 来源

原厂对照来自[目标版本清单与同机型样本](docs/stock-sources.md)。原厂二进制、分区镜像和手机备份不随项目分发。

手柄、DTP 两端、开关机记录和内存碎片测试采用小米 [zijin-s-oss 同机型源代码](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/tree/0091b8a2fe6600c7056a0c7f93e1e45af7492c3e)。工作流按[文件路径和 SHA-256 清单](drivers/zijin/micode.sha256)核对上游文件，再应用[开关机原因读取补丁](patches/bootinfo-read.patch)。

无线统计改自小米 [redwood 的 genl.c](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/7d08fb515ffb638ec39b317ff85ff2646520718c/drivers/net/wireless/mi_cnss_statistic/genl.c)。相机日志参考 [redwood 的 cam_log](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/tree/7d08fb515ffb638ec39b317ff85ff2646520718c/techpack/camera/drivers/cam_log)。DDR 接口参考 [veux 的 mi-memory](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/tree/61397e524093d1ccb94769b5460825e2eaf8871e/drivers/misc/mi-memory)，板级读取位置按 zijin 样本单独核对。SLA 使用 [dada 候选实现](https://github.com/klarnet2009/dada-closed-modules/tree/3c6328d3485aa7a630fe39af99f5a7d3e6e4f58e/ported/sla)，只在临时构建目录取用。

本项目新增驱动和测试遵循 [GPL-2.0-only](LICENSE)。上游源码与补丁保留各文件原有的许可和版权声明。
