# Xiaomi Civi 1S · zijin

小米 Civi 1S（K9E / SM7325）普通内核驱动的离线移植工程。目标是保留 HyperOS，优先在内核源码层解决差异。允许研究厂商分区之间的依赖。这里没有可直接刷入的系统包，构建流程也不会连接设备。

**[最新双配置验证](https://github.com/Piracola/Xiaomi-Civi-1S/actions/runs/51637481198)通过。** 9 个候选模块在两套 5.4.302 构建中均通过编译与静态检查。K8 充电驱动仍未移植，内存模块只实现 DDR 部分。当前未做真机验证，不能据此判断可启动或可日用。

[查看构建明细](docs/build-results.csv) · [查看 111 个原厂文件对照](docs/module-map.csv) · [查看接口差异与后续任务](docs/compatibility.md)

## 构建基线

固定使用 [5.4.302 硬件分支 3ef794938be9](https://github.com/Piracola/android_kernel_xiaomi_sm8350/tree/3ef794938be970de06b7d8f80e2cc12df53c57fa)。该分支已包含 [第一轮硬件补丁](patches/zijin-hardware.patch)，从原始 [0d964cde0625](https://github.com/Piracola/android_kernel_xiaomi_sm8350/commit/0d964cde06255c54f09c3d8c38485c4dbceda3df) 重建时才需要应用一次。

[验证工作流](.github/workflows/compat.yml) 将本项目的 [驱动目录](drivers/zijin/) 叠加到临时内核树。两种配置的差别在于显示、触控和指纹这五个原有驱动采用内置还是模块方式。下表九个候选都以模块编译。对照范围和判定依据见[离线核对记录](docs/compatibility.md)。

| 模块 | 本轮范围 | 还需确认 |
| --- | --- | --- |
| mi_cnss_statistic | 适配小米无线唤醒统计接口 | 新 WLAN 驱动未引用这两个导出，不能推断统计服务已连通 |
| cameralog | 单条相机日志的写入、短读和轮询 | 厂商服务调用习惯、并发访问和 ioctl 行为 |
| mi_memory | 只读 DDR 容量、厂商编号和厂商名称，另有一个内置容量接口 | UFS 健康与描述符、错误统计和 /proc/mv 未实现 |
| sla | 固定公开候选文件的内容摘要，仅在 CI 测试编译 | 原厂用户态协议和运行行为未验证 |
| hid-aksys | AKSys 手柄的三个设备别名与力反馈接口 | 实际外设配对与反馈 |
| usb_f_dtp、usbdtp | 小米 DTP 设备端和主机端 | 系统是否启用该功能及其传输行为 |
| bootinfo | 开关机原因和参数类型 | 厂商传参及读回 |
| fragmentize | 核对内存碎片测试模块的参数和接口 | 仅编译，未加载或执行内存压力测试 |

使用 GitHub Actions 的 **Verify zijin driver candidates** 工作流可重做两组验证。它会核验内核版本、五个原有驱动的链接方式、九个候选的导入、三个导出的版本值及部分设备别名、参数类型与接口标识。工作流只保存报告和日志。版本值来自编译器和 Kbuild 的正常输出，原厂值只供测试比较。保留内核的正常模块检查。

主机上的便携逻辑测试可用 C 编译器运行。

```sh
cc -std=gnu11 -Wall -Wextra -Werror tests/compat.c -o /tmp/zijin-compat-test
/tmp/zijin-compat-test
```

## 来源

原厂对照来自 [公开的 5.4.274 样本](https://github.com/mseoje05-cell/civi1s/tree/dec45d95f5ca563cc1614532ea6d150a5be75807/vendor_modules)。本仓库没有原厂二进制或反编译输出。

手柄、DTP 两端、开关机记录和内存碎片测试采用小米 [zijin-s-oss 同机型源代码](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/tree/0091b8a2fe6600c7056a0c7f93e1e45af7492c3e)。工作流按[文件路径和 SHA-256 清单](drivers/zijin/micode.sha256)核对上游文件，再应用[开关机原因读取补丁](patches/bootinfo-read.patch)。

无线统计改自小米 [redwood 的 genl.c](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/7d08fb515ffb638ec39b317ff85ff2646520718c/drivers/net/wireless/mi_cnss_statistic/genl.c)。相机日志参考 [redwood 的 cam_log](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/tree/7d08fb515ffb638ec39b317ff85ff2646520718c/techpack/camera/drivers/cam_log)。DDR 接口参考 [veux 的 mi-memory](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/tree/61397e524093d1ccb94769b5460825e2eaf8871e/drivers/misc/mi-memory)，板级读取位置按 zijin 样本单独核对。SLA 使用 [dada 候选实现](https://github.com/klarnet2009/dada-closed-modules/tree/3c6328d3485aa7a630fe39af99f5a7d3e6e4f58e/ported/sla)，只在临时构建目录取用。

本项目新增驱动和测试遵循 [GPL-2.0-only](LICENSE)。上游源码与补丁保留各文件原有的许可和版权声明。
