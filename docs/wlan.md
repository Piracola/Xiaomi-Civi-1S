# Civi 1S 无线唤醒统计

两份[公开原厂模块](https://github.com/mseoje05-cell/civi1s/tree/dec45d95f5ca563cc1614532ea6d150a5be75807/vendor_modules)的内部名称都为 `wlan`，直接依赖却不同。检查 ELF 的 `.modinfo`、`__versions` 和代码重定位后，确认应按硬件选择其中一个。

| 原厂文件 | 直接依赖 | 本机判定 |
| --- | --- | --- |
| qca_cld3_qca6750.ko | icnss2、mi_cnss_statistic | 实机记录为 `qcom,wcn6750`，基线[机型配置](https://github.com/Piracola/android_kernel_xiaomi_sm8350/blob/3ef794938be970de06b7d8f80e2cc12df53c57fa/arch/arm64/configs/vendor/zijin_QGKI.config#L39)与 [QCACLD 配置](https://github.com/Piracola/android_kernel_xiaomi_sm8350/blob/3ef794938be970de06b7d8f80e2cc12df53c57fa/drivers/staging/qcacld-3.0/configs/default_defconfig#L118-L131)均指向此路径 |
| qca_cld3_wlan.ko | cnss2、mi_cnss_statistic | QCA6490 的 PCIe 变体，使用独立构建目录，仅做离线对照，不改变本机 WCN6750 配置 |

**如何区分两种芯片。** 原厂两份 ELF 都含多种芯片名称及通用配置表。前者实际定义了 `hal_qca6750_attach`，依赖 `icnss_wlan_enable`。后者定义的是 `hal_qca6490_attach`，含 `HIF_TYPE_QCA6490` 与 `TARGET_TYPE_QCA6490` 标识，直接引用 `cnss_wlan_enable`、`cnss_pci_prevent_l1` 和 `cnss_set_pcie_gen_speed`。原厂 `cnss2.ko` 另有 `qcom,cnss-qca6490` 匹配项与 `qca6490/%s` 固件路径模板。这些信息能确认编译分支，无法确认固件版本或实际加载行为。

对照构建在独立配置中关闭 QCA6750 机型选项并选择 [QCA6490](https://github.com/Piracola/android_kernel_xiaomi_sm8350/blob/3ef794938be970de06b7d8f80e2cc12df53c57fa/drivers/net/wireless/cnss2/Kconfig#L82-L89)，保留 CNSS2 和 PCI_MSM。两者按 [Kbuild](https://github.com/Piracola/android_kernel_xiaomi_sm8350/blob/3ef794938be970de06b7d8f80e2cc12df53c57fa/drivers/staging/qcacld-3.0/Kbuild#L2346-L2357)分别链接自己的 HAL 实现。两个结果的内部名仍都为 `wlan`，不能混用模块、符号表或加载清单。

两个原厂文件都在 `pmo_core_psoc_bus_suspend_req` 引用 `wow_suspend_type`，在 `wma_wow_wakeup_host_event`、`wma_log_pkt_ipv4`、`wma_log_pkt_ipv6` 引用 `cnss_statistic_wow_wakeup`。这与同系开源代码的[挂起处理](https://github.com/LowTension/android_kernel_xiaomi_sm8475/blob/39382bf760ccf05a8fb4dddee7138ecac02d4a59/drivers/staging/qcacld-3.0/components/pmo/core/src/wlan_pmo_suspend_resume.c#L862-L889)、[事件类型和端口处理](https://github.com/Pzqqt/android_kernel_xiaomi_marble/blob/dafcc32109c5ada54b4cfe64347f2cd4c05c8188/drivers/staging/qcacld-3.0/core/wma/src/wma_features.c#L2249-L2362)以及[小米统计接口](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/7d08fb515ffb638ec39b317ff85ff2646520718c/drivers/net/wireless/mi_cnss_statistic/genl.c)吻合。

## 接入和限制

[无线补丁](../patches/wlan.patch)只接入固件的唤醒事件。正常系统挂起得到固件确认且剩余资源满足原驱动要求后，首个事件在通知恢复线程前原子取走本次统计资格。超时、无载荷、运行时挂起、单元测试与重新打开设备不会沿用旧资格。多事件唤醒中最多统计首个事件，因此计数可能低于原厂。

EAPOL、DHCP 和 ICMP 事件只提供原有协议子类型，两个端口填零。直接承载 TCP 或 UDP 的 IPv4、IPv6 事件按网络字节序读取端口。跳过不符合固定端口偏移的 IPv4 选项和非首片。新增统计路径不发送地址、包内容或设备标识。

[统计模块](../drivers/zijin/cnss.c)默认关闭。开关命令要求已有的 `CAP_NET_ADMIN`，保留原协议编号，移除了旧的无操作调试命令。5.4 的命令权限不会约束组播订阅者，因此借助[目标内核的发送过滤接口](https://github.com/Piracola/android_kernel_xiaomi_sm8350/blob/3ef794938be970de06b7d8f80e2cc12df53c57fa/net/netlink/af_netlink.c#L1420-L1547)，仅允许初始网络命名空间中由具备该能力的凭据打开的套接字接收。未更改网络核心、系统授权或安全策略。原厂服务是否有此权限仍需确认。

## 离线验收

在已应用补丁的临时内核树和对应输出目录上运行 `/usr/bin/python3 tests/wlan.py kernel out`，默认检查 6750。对照构建应指定自己的输出目录和 `--radio 6490`。[检查程序](../tests/wlan.py)编译六个实际包处理函数并用记录型接收端验证边界和端口字节序，再核对芯片配置、HAL 实现、设备别名、传输和唤醒依赖、调用位置、模块实际导出及同批符号表。

将检查程序中的消费者校验单独用于上述原厂 ELF，两种 WLAN 模块均与对应原厂提供方匹配。互换芯片参数、传入错误的导出 CRC 或改用缺少统计调用的旧基线模块，校验均失败。这组对照验证了检查程序的判别能力。现有 [WCN6750 与 QCA6490 四组验证](https://github.com/Piracola/Xiaomi-Civi-1S/actions/runs/51914175414)均已通过这些检查。后续[四组汇总](build-summary.csv)对应 51916861070。

主机模拟覆盖了非系统挂起、重复唤醒、空事件、错误事件、恢复线程先运行和监听者筛选。仍需通过实机独立确认无线固件、厂商模块选择、联网、休眠唤醒和服务计数。
