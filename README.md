# Xiaomi Civi 1S · zijin

本项目将 Xiaomi Civi 1S（K9E，SM7325）的硬件驱动移植到 [Linux 5.4 系列最终版 5.4.302](https://kernel.googlesource.com/pub/scm/linux/kernel/git/stable/linux.git/+/refs/tags/v5.4.302) qGKI，内置 [BakaSU v1.0.0](https://github.com/Baka-SU/BakaSU/releases/tag/v1.0.0)，保留原厂 HyperOS V816.0.12.0.ULPCNXM 的用户空间和固件。

**仅供离线验收，暂不可刷。** 本分支以 BakaSU 和[两项稳定性修复](docs/stability.md)为对照，单独试验 Linux 5.6 的 zram 等值页判断。查看[性能回移计划与验证记录](docs/performance.md)，了解候选顺序、测试证据和回退条件。尚无本机性能数据。

原厂 5.4.274 模块与新内核的版本校验值不匹配，单换 boot 无法更新整套驱动。此前用 `aac5cf9557` 重建的 boot、vendor_boot、vendor 和测试签名清单不含 BakaSU、定时器和触控修复，也未应用 zram 补丁，不能与本轮产物混用。该批镜像和原厂均通过接口兼容性检查及各自公钥下的 AVB 验证，均未通过额外的 SELinux 严格编译。手机能否接受测试签名、正常启动和独立恢复仍未知。仓库不分发原厂二进制、手机备份或刷机镜像。

## 验收记录

| 要核对的内容 | 说明与数据 |
| --- | --- |
| 镜像、签名和恢复条件 | [配套验收](docs/assembly.md) · [分批记录](docs/assembly.csv) · [实机准入](docs/assembly.md#恢复与实机准入) |
| 原厂文件与版本 | [来源和校验方法](docs/stock-sources.md) · [原厂清单](docs/stock-manifest.csv) |
| 驱动覆盖与风险 | [四组源码验收](docs/compatibility.md) · [逐项进度](docs/driver-progress.csv) · [构建摘要](docs/build-summary.csv) |
| 启动与恢复 | [装载与目录布局](docs/loading.md) · [装载顺序](docs/load-plan.csv) · [板级检查](tests/board.py) |

按硬件查阅 [K8 充电与温控](docs/charger.md)、[显示与高亮](docs/display.md)、[触控与指纹](docs/touch.md)、[无线](docs/wlan.md)、[DDR 与 UFS](docs/ufs.md)、[红外](docs/infrared.md)、[相机与音频](docs/media.md)。

## 编译与复核

[5.4.302 基线 3ef794938be9](https://github.com/Piracola/android_kernel_xiaomi_sm8350/tree/3ef794938be970de06b7d8f80e2cc12df53c57fa)已包含[首轮硬件补丁](patches/zijin-hardware.patch)。只有从 [0d964cde0625](https://github.com/Piracola/android_kernel_xiaomi_sm8350/commit/0d964cde06255c54f09c3d8c38485c4dbceda3df) 重建基线时才需应用一次。

四组配置都用[同一份补丁](patches/bakasu.patch)将 [BakaSU 5a0e8dd6](https://github.com/Baka-SU/BakaSU/tree/5a0e8dd6cbfe62690d8060a3c3e98d35fe686eac)直接编入 Image。按[上游 5.4 指引](https://bakasu.org/guide/build)使用手动钩子，只接受 BakaSU 管理器签名，保留应用授权策略，关闭调试、多管理器和 SUSFS。[编译检查](tests/verify_inventory.py)在 `inventory.json` 的 `bakasu` 项记录驱动版本、内置状态、ARM64 预初始化程序和各调用点。实机启动、管理器识别和授权仍待验证。

手动运行 [GitHub Actions](.github/workflows/compat.yml) 可在独立目录应用补丁、导入[驱动](drivers/zijin/)和校验过的上游文件，编译 Image、模块和设备树，检查主机模拟、ARM64 ELF、符号版本与依赖。诊断报告保留 14 天。复核历史结果时按表中的提交、配置和版本串取同批文件。`-dirty` 来自临时内核树上的移植改动。

本机使用 WCN6750，优先核对 `modular-6750` 的早期显示装载。`builtin-6750` 将 `msm_drm`、`xiaomi_touch`、`synaptics_tcm_spi`、`synaptics_tcm_core_module` 和 `goodix_fod` 编入内核，用来对照探测时序。两组 QCA6490 配置只用于核对另一种无线芯片的驱动。

## 来源与许可

手柄、DTP 两端、开关机记录和内存碎片测试采用小米 [zijin-s-oss 同机型源代码](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/tree/0091b8a2fe6600c7056a0c7f93e1e45af7492c3e)。工作流按[文件路径和 SHA-256 清单](drivers/zijin/micode.sha256)核对上游文件，再应用[开关机原因读取补丁](patches/bootinfo-read.patch)。

无线统计改自小米 [redwood 的 genl.c](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/7d08fb515ffb638ec39b317ff85ff2646520718c/drivers/net/wireless/mi_cnss_statistic/genl.c)。相机日志参考 [redwood 的 cam_log](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/tree/7d08fb515ffb638ec39b317ff85ff2646520718c/techpack/camera/drivers/cam_log)。DDR 接口参考 [veux 的 mi-memory](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/tree/61397e524093d1ccb94769b5460825e2eaf8871e/drivers/misc/mi-memory)，板级读取位置按 zijin 样本单独核对。SLA 使用 [dada 候选实现](https://github.com/klarnet2009/dada-closed-modules/tree/3c6328d3485aa7a630fe39af99f5a7d3e6e4f58e/ported/sla)，只在临时构建目录取用。

本项目新增驱动和测试遵循 [GPL-2.0-only](LICENSE)。上游源码与补丁保留各文件原有的许可和版权声明。
