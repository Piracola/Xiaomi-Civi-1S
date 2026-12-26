# 保留 HyperOS 的装载核对

[原厂清单](stock-manifest.csv)记录了文件位置。两套 5.4.302 都是 qGKI，需使用同一次构建的内核、配套设备树和独立模块。目标仍是保留原厂 Android 和 HyperOS。此页记录适配前的原厂请求和历史构建的离线依赖关系。后续启动脚本与完整镜像的检查见[配套验收](assembly.md)。

后续[分目录核对与回退评估](integration.md)将早期目录、普通 vendor 和恢复环境分开，记录同批安装副本的实际大小与摘要。

## 原厂启动脚本的实际行为

已从[小米 0.12.0 更新包](stock-sources.md)读取两个脚本，并确认以下公开 0.11.0 链接所指文件逐字节相同。

| 脚本 | 0.12.0 SHA-256 | 影响 |
| --- | --- | --- |
| [vendor_modprobe.sh](https://github.com/gm-stuffs/xiaomi_zijin_dump/blob/46e85ebfda2745999995caa6fbf67489b56eb6a3/vendor/bin/vendor_modprobe.sh#L8-L46) | `92d40f9514afe2b1a7c97bad06b1c1655e554dbcfc959d07b6cbdcd50f9c47a9` | 先列举普通目录并试装，失败则换到 5.4-gki。后台批量装载时跳过 qca_cld3_wlan、cnss2、fragmentize。 |
| [init.target.rc](https://github.com/gm-stuffs/xiaomi_zijin_dump/blob/46e85ebfda2745999995caa6fbf67489b56eb6a3/vendor/etc/init/hw/init.target.rc#L38-L40) | `227bf154a751d2c77a085b7b494457c6b707464082c1d569db58f24fc257eaa0` | early-init 执行上面的脚本，再主动请求 30 个音频和平台名称。[early-fs](https://github.com/gm-stuffs/xiaomi_zijin_dump/blob/46e85ebfda2745999995caa6fbf67489b56eb6a3/vendor/etc/init/hw/init.target.rc#L84-L87) 对两目录再次请求 cnss2、icnss2。[boot](https://github.com/gm-stuffs/xiaomi_zijin_dump/blob/46e85ebfda2745999995caa6fbf67489b56eb6a3/vendor/etc/init/hw/init.target.rc#L269-L271) 还请求 qca_cld3_wlan 和 qca_cld3_qca6390。 |

在 30 个显式名称中，28 个存在于普通 vendor 目录。另一个 `cdsprm` 在原厂 vendor 的 GKI 目录，目标已内置。`tfa98xx_dlkm` 不在任何一份原厂模块清单里，K9E 声卡有两颗 AW882xx。两个目录均无 `qca_cld3_qca6390.ko`。这些额外请求必须在系统集成时逐一核对，不能用空模块来让调用返回成功。批量逻辑存在并行加载，单照抄 modules.load 的行序不足以保证成功。

## 原厂名称能否直接解析

目标版本的 `/vendor/bin/modprobe` 是指向 [toolbox](https://github.com/gm-stuffs/xiaomi_zijin_dump/blob/46e85ebfda2745999995caa6fbf67489b56eb6a3/vendor/bin/toolbox) 的相对链接。提取的 toolbox 与公开版本一致，SHA-256 为 `d78afd626d80acd46b270bc0cb2e51c9ec1d2bfafe7230e5bb3f1a69f7efc23f`。可以确认模块依赖、软依赖、别名和 libmodprobe 的字符串。目标的两个模块目录均有 modules.dep、modules.alias、modules.softdep 和 modules.load，未见 modules.blocklist。

参考 Android 14 的[名称规范化和依赖表](https://android.googlesource.com/platform/system/core/+/refs/tags/android-14.0.0_r1/libmodprobe/libmodprobe.cpp#36)与[列表逻辑](https://android.googlesource.com/platform/system/core/+/refs/tags/android-14.0.0_r1/libmodprobe/libmodprobe.cpp#559)。核对时去掉目录和 .ko 后缀，将连字符转为下划线，再比对文件名、内置表及实际模块别名。AOSP 源码只作为比对依据，未假定厂商工具行为完全相同。

init.target.rc 第 40、86、87、270、271 行合计 34 个不同请求名，重复目录只计一次。四组新构建各有 30 个能按名称匹配独立模块，`cdsprm` 已内置。剩余 `tfa98xx_dlkm`、`qca_cld3_wlan`、`qca_cld3_qca6390` 均未匹配新文件或导出别名。其中后两项不能一律映射到本机 WLAN。原厂脚本跳过的名称与新文件 `wlan.ko` 不同，直接替换目录可能改变早期批量加载时机。脚本第 40 行也没有显式请求 K8 充电模块，仍须核对批量装载、依赖和服务侧使用的名称。

## vendor 其他脚本的请求

对 0.12.0 的 `/vendor/etc/init` 与 `/vendor/bin` 递归检查了 191 个普通文件，其中 157 个 .rc、34 个 .sh。以下只统计静态可见、明确指向 `/vendor/lib/modules` 的模块名，包括按属性触发的加载和卸载。同一名称跨目录、触发器重复时只算一次。公开链接中的相邻版本脚本均与目标版本逐字节相同。

| 文件 | 额外请求 | 核对结果 |
| --- | --- | --- |
| [netmgrd.rc](https://github.com/gm-stuffs/xiaomi_zijin_dump/blob/46e85ebfda2745999995caa6fbf67489b56eb6a3/vendor/etc/init/netmgrd.rc#L16-L77) | rmnet_ctl、rmnet_core、rmnet_shs、rmnet_offload、rmnet_perf | 前四项有独立模块。原厂和新版清单均无 rmnet_perf。第 55 至 69 行按 `persist.vendor.data.perf_ko_load` 选择参数、装入或卸载，未证明本机会触发。 |
| [exfat.rc](https://github.com/gm-stuffs/xiaomi_zijin_dump/blob/46e85ebfda2745999995caa6fbf67489b56eb6a3/vendor/etc/init/exfat.rc#L1-L2) | exfat | 原厂两个目录均有此文件。候选内核已内置 exFAT，改用候选目录后原脚本的 insmod 将找不到 exfat.ko，需随配置适配。 |
| [slad.rc](https://github.com/gm-stuffs/xiaomi_zijin_dump/blob/46e85ebfda2745999995caa6fbf67489b56eb6a3/vendor/etc/init/slad.rc#L12-L14) | sla | 文件存在。还要核对 post-fs-data 请求与批量装载重叠时的结果。 |

加上上文 init.target.rc 的 34 项，共 41 个不同名称。四组候选均有 35 项匹配独立模块、2 项有内置记录、4 项未按名称匹配。内置状态不能使原有 insmod 或 modprobe 命令自动成功。基线 [datarmnet-ext](https://github.com/Piracola/android_kernel_xiaomi_sm8350/blob/3ef794938be970de06b7d8f80e2cc12df53c57fa/techpack/datarmnet-ext/Makefile) 构建 offload 与 shs。rmnet_core 导出的若干 rmnet_perf 前缀符号不能证明存在同名独立驱动。先查实际触发条件和用户态需求，避免仅为补齐脚本名称引入另一平台的网络驱动。

[旧平台视频](https://github.com/gm-stuffs/xiaomi_zijin_dump/blob/46e85ebfda2745999995caa6fbf67489b56eb6a3/vendor/bin/init.qcom.class_core.sh#L201-L205)、[QCA6234](https://github.com/gm-stuffs/xiaomi_zijin_dump/blob/46e85ebfda2745999995caa6fbf67489b56eb6a3/vendor/bin/qca6234-service.sh#L66-L72) 和[工厂 Wi-Fi 模式](https://github.com/gm-stuffs/xiaomi_zijin_dump/blob/46e85ebfda2745999995caa6fbf67489b56eb6a3/vendor/etc/init/hw/init.qcom.rc#L690-L691) 的引用指向 `/system/lib/modules`，未计入上述数字。扫描没有覆盖所有可执行文件、运行时拼接的名称或其他分区。

## 可验证的依赖关系

[Android 的早期模块装载机制](https://source.android.com/docs/core/architecture/kernel/kernel-module-support)依赖可见目录、加载清单与依赖表。新构建应重新生成匹配文件名和内核的依赖、别名和软依赖元数据。原厂脚本的路径、文件名、内部模块名要分别验证。下列结果均为离线约束。

| 阶段 | 要核对的关系 |
| --- | --- |
| 最早期 | 原厂 vendor_boot 的 45 个 GKI 候选全部改为内置。PDC 用 IRQCHIP_DECLARE 进入早期中断表。模块版先提供同批的 msm_drm，内置版移除该加载请求，避免后续重复。 |
| 常规启动 | 闪光灯由新的 qti_battery_charger_main 提供电池读数，再供 camera 使用。原厂 K8 文件名改变。保留电池和温控路径，核对所有显式请求。 |
| 无线 | 本机按 WCN6750 走 icnss2 和 mi_cnss_statistic，另一个构建只用于 QCA6490 的对照。两份 WLAN 驱动的内部名均为 wlan，不能同时加载。原厂 6750 文件名和新产物 wlan.ko 存在差异。 |
| 音频 | 先满足 mmhardware_sysfs_dlkm，再装 APR 和 WCD938x。还要遵守 machine_dlkm 对 bt_fm_slim 的前置软依赖。声卡需要 [Yupik 基础设备树的六组收发节点](media.md)。 |
| 恢复环境 | 依次核对 q6_pdr_dlkm、q6_notifier_dlkm、snd_event_dlkm、mmhardware_sysfs_dlkm、apr_dlkm、adsp_loader_dlkm。原始恢复脚本第 4 项 `mmhardware_dlkm.ko` 缺失。新增的 `mmhardware_sysfs_dlkm.ko` 来自新版 APR 的实际导入，没有证据证明两者等价。 |

`inventory.json` 中 `dependency_order` 覆盖所有已编译独立模块，用于检测环和缺失项。`load_plan.early` 和 `vendor_after_early` 只描述从原厂需求推导的一种可行顺序。`deferred` 是后者的末尾子集，不能再加载一次。恢复环境另列。`not_requested` 保留未进入该计划的模块，包含内存压力测试 fragmentize。原厂 init、厂商 modprobe、ueventd 和 Android 服务均未运行。

## 隔离装载验收

[逐模块计划](load-plan.csv)的 `normal` 覆盖正常启动，`stage=early` 是其早期子集，`stage=deferred` 是末尾子集。恢复图单独列为 `recovery`。`excluded` 包括 fragmentize、g_webcam、mmhardware_others、qcom_edac。未进入自动计划只反映所核对的原厂请求，仍须检查设备自动匹配及其他用户态调用。CSV 中记录的是构建相对路径，不能直接写进 Android 的 modules.load。

[离线核验](../tests/load_metadata.py)根据同批 `inventory.json`，将正常、恢复以及模块版的早期模块分别复制到隔离目录。使用[depmod](https://man7.org/linux/man-pages/man8/depmod.8.html)与本次 System.map 实际生成依赖、别名和软依赖索引。逐个调用 [modprobe 的模拟模式](https://man7.org/linux/man-pages/man8/modprobe.8.html)（`--dry-run --show-depends`），检查每个文件都解析到该目录，所有硬依赖、前置软依赖与模块自身声明一致，计划中无漏项、重复或逆序。工作流只保存 `kmod.json` 中的核对结果及索引摘要，临时目录随测试退出清理。

例如 [WCN6750 内置版](https://github.com/Piracola/Xiaomi-Civi-1S/actions/runs/51916861070/job/160514687111)在模拟请求 camera 时解析出 hwid → qti_battery_charger_main → leds_qti_flash → camera，请求 wlan 时解析出 hwid → mi_cnss_statistic → icnss2 → wlan。恢复图里 mmhardware_sysfs_dlkm 与 q6_pdr_dlkm 之间没有强制先后，两者都必须先于 apr_dlkm。计划列出一种有效顺序，独立分支可能有不同的有效排列。

[首轮依赖检查](https://github.com/Piracola/Xiaomi-Civi-1S/actions/runs/51916861070)验证 Linux kmod 在隔离目录看到的依赖。它把正常启动所需文件合放进行核查，另外单独检查早期与恢复集合。它没有模拟 Android 跨挂载点查找、厂商 modprobe 的脚本回退、并行启动、真实别名触发、SELinux 或加载过程中固件和硬件的响应。生成分区包前，仍要核实 `msm_drm` 从早期环境向 vendor 阶段的交接、K8 与 WLAN 的原厂名称映射以及恢复脚本中的缺项。

## 设备树与启动限制

工作流直接使用 `fdtoverlay` 将本次构建的 yupik.dtb 与 zijin-sm7325-overlay.dtbo 合并，[核验程序](../tests/board.py)逐级检查父节点状态、UFS 控制器到 PHY 的引用、无线芯片、手指触控和指纹设备、两颗功放、红外、闪光灯以及充电散热映射。原厂对照来自校验过的 vendor_boot 中的基础树索引 7 和 dtbo.img 索引 8。两份索引从 0 起算。dtbo.img 的 SHA-256 为 `3eda69942e20bceff4c62041681869b850993a9a61cd985bbc3f44a63aebedcd`，与 0.12.0 的目标摘要一致。

两边都存在 K9E 面板，默认引用却是模拟面板。启动加载器仍需给出正确的主屏名称，[显示探测代码](https://github.com/Piracola/android_kernel_xiaomi_sm8350/blob/3ef794938be970de06b7d8f80e2cc12df53c57fa/techpack/display/msm/dsi/dsi_display.c#L6173-L6191)才会选中正确节点。离线合并不能证明启动时机、供电时序或实际选择，报告固定保留 `boot_panel_selection_verified=false`。
