# Xiaomi Civi 1S · zijin

本项目将 Xiaomi Civi 1S（K9E，SM7325）的硬件驱动移植到 5.4.302 qGKI，保留原厂 HyperOS V816.0.12.0.ULPCNXM 的用户空间和固件。

主线默认验收普通内核，使用模块版与内置版分别搭配 WCN6750、QCA6490。历史提交和补丁文件保留，实际应用范围以[构建工作流](.github/workflows/compat.yml)为准。

[回移清单与未决问题](docs/backports.md)跟踪原厂兼容性、可选优化、暂缓原因和逐项验收。可查[分批构建](docs/backport-builds.csv)和 [ARM64 测试](docs/backport-vm.csv)的输入、结果及反例。

**暂不可刷。** [02b3490](https://github.com/Piracola/Xiaomi-Civi-1S/commit/02b3490d4d8417fabda77d7f85d415d80a21ae25e6b1ab67016916c433e818ee) 把 [dc12b89](https://github.com/Piracola/Xiaomi-Civi-1S/commit/dc12b895ca27c11cd5511cac740f8a9d5043026ee8264b8cdc0950afbb78622e) 的[原厂监控延迟重试](docs/millet.md#原厂监控只登记一次)预算锁住，只由新请求重置；dc12b89 的[四组构建](https://github.com/Piracola/Xiaomi-Civi-1S/actions/runs/52253849139)和 02b3490 的[四组构建](https://github.com/Piracola/Xiaomi-Civi-1S/actions/runs/52306840105)均通过。此前的 [257a036](https://github.com/Piracola/Xiaomi-Civi-1S/commit/257a03614ce4fed188ba788fff435d6a993e3b59bdbf7c9011a310969050c5b8) [四组构建](https://github.com/Piracola/Xiaomi-Civi-1S/actions/runs/52154896541)和本地两个 WCN6750 版本均通过，四种配置合计覆盖 392 个原厂位置。[同批配套镜像](docs/assembly.md#257a036-配套复验)通过电脑恢复演练。额外的严格 SELinux 编译仍失败。还需确认本机是否接受签名、能否独立恢复、Greeze 是否完成冻解，以及[指纹局部高亮](docs/display.md#原厂指纹结束通知)能否可靠开关。

原厂 5.4.274 模块与新内核的版本校验值不匹配，单换 boot 无法更新整套驱动。本轮 WCN6750 模块版的 boot、vendor_boot、vendor 和 vbmeta 必须成套使用。离线测试公钥与原厂公钥互换时会被拒绝。只混用 vendor 也可能通过启动元数据检查，完整校验树会检出错配。仓库不分发原厂二进制、手机备份或刷机镜像。

## 验收记录

| 要核对的内容 | 说明与数据 |
| --- | --- |
| 本轮回移和验收 | [问题清单](docs/backports.md) · [Millet 通知](docs/millet.md) · [VIP 唤醒提示](docs/scheduling.md) · [高亮校准与撤销](docs/display.md) · [构建校验值](docs/backport-builds.csv) |
| 早期回移 | [系统服务、触控和显示](docs/framework.md) · [两批构建与校验值](docs/framework-builds.csv) · [ARM64 运行对照](docs/framework-vm.csv) |
| 前一轮移植 | [HyperOS 兼容性](docs/hyperos.md) · [四批构建与校验值](docs/hyperos-builds.csv) · [虚拟机对照](docs/hyperos-vm.csv) |
| 历史修复 | [强制关机、温度缓存和息屏显示](docs/runtime.md) · [此前的构建](docs/runtime-builds.csv) · [CPU 定时器与触控自检](docs/stability.md) |
| 镜像、签名和恢复条件 | [配套验收](docs/assembly.md) · [分批记录](docs/assembly.csv) · [实机准入](docs/assembly.md#恢复与实机准入) |
| 原厂文件与版本 | [来源和校验方法](docs/stock-sources.md) · [原厂清单](docs/stock-manifest.csv) |
| 驱动覆盖与风险 | [四组源码验收](docs/compatibility.md) · [逐项进度](docs/driver-progress.csv) · [构建摘要](docs/build-summary.csv) |
| 启动与恢复 | [装载与目录布局](docs/loading.md) · [装载顺序](docs/load-plan.csv) · [板级检查](tests/board.py) |

按硬件查阅 [K8 充电与温控](docs/charger.md)、[显示与高亮](docs/display.md)、[触控与指纹](docs/touch.md)、[无线](docs/wlan.md)、[DDR 与 UFS](docs/ufs.md)、[红外](docs/infrared.md)、[相机与音频](docs/media.md)。

## 编译与复核

[5.4.302 基线 3ef794938be9](https://github.com/Piracola/android_kernel_xiaomi_sm8350/tree/3ef794938be970de06b7d8f80e2cc12df53c57fa)已包含[首轮硬件补丁](patches/zijin-hardware.patch)。只有从 [0d964cde0625](https://github.com/Piracola/android_kernel_xiaomi_sm8350/commit/0d964cde06255c54f09c3d8c38485c4dbceda3df) 重建基线时才需应用一次。

手动运行 [GitHub Actions](.github/workflows/compat.yml) 可在独立目录应用补丁、导入[驱动](drivers/zijin/)和校验过的上游文件，编译 Image、模块和设备树，检查主机模拟、ARM64 ELF、符号版本与依赖。诊断报告保留 14 天。复核历史结果时按表中的提交、配置和版本串取同批文件。`-dirty` 来自临时内核树上的移植改动。

本机使用 WCN6750，优先核对 `modular-6750` 的早期显示装载。`builtin-6750` 将 `msm_drm`、`xiaomi_touch`、`synaptics_tcm_spi`、`synaptics_tcm_core_module` 和 `goodix_fod` 编入内核，用来对照探测时序。两组 QCA6490 配置只用于核对另一种无线芯片的驱动。

## 来源与许可

手柄、DTP 两端、开关机记录和内存碎片测试采用小米 [zijin-s-oss 同机型源代码](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/tree/0091b8a2fe6600c7056a0c7f93e1e45af7492c3e)。工作流按[文件路径和 SHA-256 清单](drivers/zijin/micode.sha256)核对上游文件，再应用[开关机原因读取补丁](patches/bootinfo-read.patch)。

无线统计改自小米 [redwood 的 genl.c](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/7d08fb515ffb638ec39b317ff85ff2646520718c/drivers/net/wireless/mi_cnss_statistic/genl.c)。相机日志参考 [redwood 的 cam_log](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/tree/7d08fb515ffb638ec39b317ff85ff2646520718c/techpack/camera/drivers/cam_log)。DDR 接口参考 [veux 的 mi-memory](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/tree/61397e524093d1ccb94769b5460825e2eaf8871e/drivers/misc/mi-memory)，板级读取位置按 zijin 样本单独核对。SLA 使用 [dada 候选实现](https://github.com/klarnet2009/dada-closed-modules/tree/3c6328d3485aa7a630fe39af99f5a7d3e6e4f58e/ported/sla)，只在临时构建目录取用。

本项目新增驱动和测试遵循 [GPL-2.0-only](LICENSE)。上游源码与补丁保留各文件原有的许可和版权声明。
