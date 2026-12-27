# HyperOS 模块装载与目录布局

单换 boot 无法同步更新 vendor_boot 的早期显示驱动和 vendor 的常规模块。下表区分原厂请求、早期测试与成套镜像，文件不能跨批混用。

| 核对范围 | 对应记录 |
| --- | --- |
| 原厂 5.4.274 的路径、请求和依赖 | [原厂分区](stock-sources.md) · [模块清单](stock-manifest.csv) |
| [51916861070](https://github.com/Piracola/Xiaomi-Civi-1S/actions/runs/51916861070) 隔离目录依赖模拟 | [驱动验收](compatibility.md) · [装载计划](load-plan.csv) |
| [51928385623](https://github.com/Piracola/Xiaomi-Civi-1S/actions/runs/51928385623) 分目录测量，提交 [4e3e770242](https://github.com/Piracola/Xiaomi-Civi-1S/commit/4e3e770242e6eba215df4958646e9eb0f44311759e83835b3dc24e6434b73c9c) | [集成摘要](integration-summary.csv) · [WCN6750 安装文件](integration-layout.csv) |
| `aac5cf9557` 本地配套镜像 | [适配后的启动脚本](assembly.md#启动时分别加载什么) · [分区验收](assembly.md#本地镜像的验收范围) · [恢复条件](assembly.md#恢复与实机准入) |
| `6bd4be13d2` 本地 WCN6750 模块版 | [同批分区与交叉验证](assembly.md#6bd4be1-配套复验) · [构建摘要](backport-builds.csv) |

## 启动阶段与文件位置

原厂 boot 和 vendor_boot 均用 v3 头、4,096 字节对齐和 gzip 压缩的 newc 归档。各阶段可见的文件不同，见 [Android 厂商启动分区](https://source.android.com/docs/core/architecture/partitions/vendor-boot-partitions)与[早期模块装载](https://source.android.com/docs/core/architecture/kernel/kernel-module-support)。

| 分区 | 原厂内容 | 5.4.302 模块版 |
| --- | --- | --- |
| boot | Image 为 51,450,368 字节，压缩启动盘 18,793,987 字节，含 5 个恢复模块 | 更新内核、恢复模块和相应脚本。 |
| vendor_boot | 启动盘压缩后 1,865,625 字节，多 DTB 区 4,223,378 字节 | 早期 `/lib/modules` 放同批 msm_drm 和索引。原 45 个 GKI 候选已内置，移除旧 5.4-gki 目录。 |
| vendor | EROFS 普通目录有 111 个模块，5.4-gki 有 230 个。fstab 指定早期挂载、逻辑分区、按槽选择并启用 AVB | 在 `/vendor/lib/modules` 建独立索引，保留同批 msm_drm 副本。 |
| dtbo | 37 项，索引 8 为 zijin | 配套镜像保留原厂表，更新 vendor_boot 中的基础树。 |

本批使用 [构建表](assembly.csv)中的 `5.4.302-qgki-modular-aac5cf9557-6750-local`。从最终 boot、vendor_boot 重新解出内核、6 个恢复模块和早期显示模块，逐份对照安装副本。早期与常规目录的 msm_drm 字节一致，恢复脚本中的 6 项依次满足直接依赖。

按最终 vendor 回读摘要核对 106 个常规模块和 4 份索引，逐项读取模块版本和 `depends` 字段。统一连字符和下划线后，86 项直接依赖均能在 modules.dep 中找到。按早期显示、101 个批量请求和 4 个独立请求检查，所需模块均排在使用者之前。这只验证文件和请求顺序，实际加载与探测结果待实机核实。

### 跨目录的显示依赖

[Android 14 第一阶段 init](https://android.googlesource.com/platform/system/core/+/refs/tags/android-14.0.0_r1/init/first_stage_init.cpp#166)先枚举主次版本号匹配的子目录，再尝试根目录。`5.4-gki` 能匹配 5.4.302。一旦某个子目录实际加载数大于零，函数就返回该次结果。原厂启动盘根目录只请求 `msm_drm.ko`。内置版不需要这一请求。

进入 vendor 后，`goodix_core`、`synaptics_tcm_core_module`、`qti_battery_charger_main`、`mi_thermal_interface` 直接依赖 msm_drm。加上间接使用者，移除 vendor 副本会让 10 个模块在该目录内找不到完整的依赖文件，包括相机和闪光灯。[AOSP 的加载函数](https://android.googlesource.com/platform/system/core/+/refs/tags/android-14.0.0_r1/libmodprobe/libmodprobe_ext.cpp#34)先打开文件，再尝试插入并处理已加载的返回值。不能把早期加载成功等同于后续进程一定能打开文件。

原厂早期与普通目录的两份 msm_drm 均为 4,350,256 字节，整文件摘要不同。逐节比对确认 `.text`、`.modinfo` 和 `__versions` 相同。按符号名称、所属节、类型、绑定、可见性、值及大小解析后，两边的 15,322 条符号记录及各自出现次数一致，75,880 条重定位记录的目标、类型、位置与加数也一致。为防止混批，新版要求两处使用同一次构建的同一个文件，并核对 SHA-256。

## 原厂启动脚本的实际行为

已从[小米 0.12.0 更新包](stock-sources.md)读取两个脚本，并确认以下公开 0.11.0 链接所指文件逐字节相同。

| 脚本 | 0.12.0 SHA-256 | 影响 |
| --- | --- | --- |
| [vendor_modprobe.sh](https://github.com/gm-stuffs/xiaomi_zijin_dump/blob/46e85ebfda2745999995caa6fbf67489b56eb6a3/vendor/bin/vendor_modprobe.sh#L8-L46) | `92d40f9514afe2b1a7c97bad06b1c1655e554dbcfc959d07b6cbdcd50f9c47a9` | 先列举普通目录并试装，失败则换到 5.4-gki。后台批量装载时跳过 qca_cld3_wlan、cnss2、fragmentize。 |
| [init.target.rc](https://github.com/gm-stuffs/xiaomi_zijin_dump/blob/46e85ebfda2745999995caa6fbf67489b56eb6a3/vendor/etc/init/hw/init.target.rc#L38-L40) | `227bf154a751d2c77a085b7b494457c6b707464082c1d569db58f24fc257eaa0` | early-init 执行上面的脚本，再主动请求 30 个音频和平台名称。[early-fs](https://github.com/gm-stuffs/xiaomi_zijin_dump/blob/46e85ebfda2745999995caa6fbf67489b56eb6a3/vendor/etc/init/hw/init.target.rc#L84-L87) 对两目录再次请求 cnss2、icnss2。[boot](https://github.com/gm-stuffs/xiaomi_zijin_dump/blob/46e85ebfda2745999995caa6fbf67489b56eb6a3/vendor/etc/init/hw/init.target.rc#L269-L271) 还请求 qca_cld3_wlan 和 qca_cld3_qca6390。 |

`vendor_modprobe.sh` 使用 `modprobe -l`。[AOSP 列表实现](https://android.googlesource.com/platform/system/core/+/refs/tags/android-14.0.0_r1/libmodprobe/libmodprobe.cpp#559)遍历依赖索引，即使常规 modules.load 未列 msm_drm 也可能再次请求。原厂 `/vendor/bin/modprobe` 指向 [toolbox](https://github.com/gm-stuffs/xiaomi_zijin_dump/blob/46e85ebfda2745999995caa6fbf67489b56eb6a3/vendor/bin/toolbox)，SHA-256 为 `d78afd626d80acd46b270bc0cb2e51c9ec1d2bfafe7230e5bb3f1a69f7efc23f`。原厂两个目录均有 modules.dep、modules.alias、modules.softdep 和 modules.load，未见 modules.blocklist。未运行厂商工具，实际并行顺序未知。

按 [Android 14 名称规则](https://android.googlesource.com/platform/system/core/+/refs/tags/android-14.0.0_r1/libmodprobe/libmodprobe.cpp#36)去掉目录和 .ko 后缀，将连字符转为下划线，再查文件名、内置表和模块别名。`init.target.rc` 第 40 行的 30 个名称中，28 个在原厂普通目录，`cdsprm` 在 GKI 目录，`tfa98xx_dlkm` 在原厂清单中缺失。K9E 使用两颗 AW882xx。第 40 行未显式请求 K8 充电模块。

计入第 86、87、270、271 行并去重后共 34 个名称。四组候选各有 30 个命中独立模块，`cdsprm` 已内置，`tfa98xx_dlkm`、`qca_cld3_wlan`、`qca_cld3_qca6390` 均无同名文件或别名。原厂两个目录也无 `qca_cld3_qca6390.ko`。

## vendor 其他脚本的请求

对 0.12.0 的 `/vendor/etc/init` 与 `/vendor/bin` 递归检查了 191 个普通文件，其中 157 个 .rc、34 个 .sh。以下只统计静态可见、明确指向 `/vendor/lib/modules` 的模块名，包括按属性触发的加载和卸载。同一名称跨目录、触发器重复时只算一次。公开链接中的相邻版本脚本均与目标版本逐字节相同。

| 文件 | 额外请求 | 核对结果 |
| --- | --- | --- |
| [netmgrd.rc](https://github.com/gm-stuffs/xiaomi_zijin_dump/blob/46e85ebfda2745999995caa6fbf67489b56eb6a3/vendor/etc/init/netmgrd.rc#L16-L77) | rmnet_ctl、rmnet_core、rmnet_shs、rmnet_offload、rmnet_perf | 前四项有独立模块。原厂和新版清单均无 rmnet_perf。第 55 至 69 行按 `persist.vendor.data.perf_ko_load` 选择参数、装入或卸载，未证明本机会触发。 |
| [exfat.rc](https://github.com/gm-stuffs/xiaomi_zijin_dump/blob/46e85ebfda2745999995caa6fbf67489b56eb6a3/vendor/etc/init/exfat.rc#L1-L2) | exfat | 原厂两个目录均有此文件。候选已内置 exFAT，原脚本会找不到 exfat.ko，配套镜像已移除这条请求。 |
| [slad.rc](https://github.com/gm-stuffs/xiaomi_zijin_dump/blob/46e85ebfda2745999995caa6fbf67489b56eb6a3/vendor/etc/init/slad.rc#L12-L14) | sla | 原厂有此模块。配套镜像只在 post-fs-data 单独请求，避免与批量装载重叠。 |

合计 41 个不同名称，四组候选各有 35 个独立模块匹配、2 个内置、4 个未匹配。内置功能无法保证原有 insmod 或 modprobe 命令成功。基线 [datarmnet-ext](https://github.com/Piracola/android_kernel_xiaomi_sm8350/blob/3ef794938be970de06b7d8f80e2cc12df53c57fa/techpack/datarmnet-ext/Makefile) 构建 offload 与 shs。rmnet_core 导出的 rmnet_perf 前缀符号不能证明存在同名独立驱动。

[旧平台视频](https://github.com/gm-stuffs/xiaomi_zijin_dump/blob/46e85ebfda2745999995caa6fbf67489b56eb6a3/vendor/bin/init.qcom.class_core.sh#L201-L205)、[QCA6234](https://github.com/gm-stuffs/xiaomi_zijin_dump/blob/46e85ebfda2745999995caa6fbf67489b56eb6a3/vendor/bin/qca6234-service.sh#L66-L72) 和[工厂 Wi-Fi 模式](https://github.com/gm-stuffs/xiaomi_zijin_dump/blob/46e85ebfda2745999995caa6fbf67489b56eb6a3/vendor/etc/init/hw/init.qcom.rc#L690-L691) 的引用指向 `/system/lib/modules`，未计入上述数字。扫描没有覆盖所有可执行文件、运行时拼接的名称或其他分区。

## 依赖与装载顺序

| 阶段 | 需要满足的依赖 |
| --- | --- |
| 早期 | PDC 用 IRQCHIP_DECLARE 进入早期中断表。内置版移除 msm_drm 加载请求。 |
| 充电与相机 | 原厂 `qti_battery_charger_main_k8` 在候选中由 `qti_battery_charger_main` 提供相应接口。候选依赖顺序为 hwid → qti_battery_charger_main → leds_qti_flash → camera。 |
| 无线 | 原厂 `qca_cld3_qca6750` 依赖 icnss2，`qca_cld3_wlan` 依赖 cnss2。两者内部名均为 wlan，不能同时加载。WCN6750 候选为 hwid → mi_cnss_statistic → icnss2 → wlan，需适配原脚本的跳过规则。 |
| 音频 | 先满足 mmhardware_sysfs_dlkm，再装 APR 和 WCD938x。machine_dlkm 对 bt_fm_slim 有前置软依赖，还需要[六组 MI2S 收发节点](media.md)。 |
| 恢复环境 | 依次列出 q6_pdr_dlkm、q6_notifier_dlkm、snd_event_dlkm、mmhardware_sysfs_dlkm、apr_dlkm、adsp_loader_dlkm。原厂 `init.recovery.qcom.rc` 第 28 至 33 行用绝对路径 insmod，第 4 项 `mmhardware_dlkm.ko` 缺失。新版第 4 项满足 APR 的实际导入，功能等价性未知。 |

上表的相机和无线顺序来自 [WCN6750 内置版模拟](https://github.com/Piracola/Xiaomi-Civi-1S/actions/runs/51916861070/job/160514687111)。独立分支可以换序，例如恢复图的 mmhardware_sysfs_dlkm 与 q6_pdr_dlkm 都须先于 apr_dlkm，彼此没有强制先后。

### 隔离装载验收

`inventory.json` 的 `dependency_order` 对所有独立模块检查缺项和循环。[装载计划](load-plan.csv)中 `normal` 对应 `load_plan.early` 和 `vendor_after_early`，`stage=early` 和 `stage=deferred` 分别是早期和末尾子集，不重复装载。`recovery` 单列。`excluded` 对应未自动请求的 fragmentize、g_webcam、mmhardware_others、qcom_edac，仍可能被其他调用方请求。表内构建路径不能直接写入 Android 的 modules.load。

[离线核验](../tests/load_metadata.py)根据同批 `inventory.json`，将正常、恢复以及模块版的早期模块分别复制到隔离目录。使用[depmod](https://man7.org/linux/man-pages/man8/depmod.8.html)与本次 System.map 实际生成依赖、别名和软依赖索引。逐个调用 [modprobe 的模拟模式](https://man7.org/linux/man-pages/man8/modprobe.8.html)（`--dry-run --show-depends`），检查每个文件都解析到该目录，所有硬依赖、前置软依赖与模块自身声明一致，计划中无漏项、重复或逆序。工作流只保存 `kmod.json` 中的核对结果及索引摘要，临时目录随测试退出清理。

51916861070 将正常启动所需模块放在同一目录，另查早期与恢复集合。未模拟跨挂载点查找、脚本回退、并行启动、真实别名触发、SELinux 或硬件响应。

## 安装副本的占用

[第一轮目录核对](https://github.com/Piracola/Xiaomi-Civi-1S/actions/runs/51925951665)发现原始编译文件带有大量调试信息。51928385623 的[离线测试](../tests/load_metadata.py)只对未签名的临时副本使用 `llvm-strip --strip-debug`，若输入已有模块签名标记则停止。检查副本没有遗留 .debug_ 或 .zdebug_ 节，逐节比对可分配节的内容、类型、标志、大小和对齐，再对照同批 Module.symvers、版本记录、模块名、别名及依赖重新验收。没有改变模块签名策略，也没有验证运行时重定位。

[安装文件表](integration-layout.csv)中 `build_` 字段记录编译文件，`bytes` 和 `sha256` 记录安装副本。`ordinal` 在各自环境的清单或显式请求内计数。下表单位为字节。vendor 目录用 [mkfs.erofs](https://manpages.ubuntu.com/manpages/jammy/man1/mkfs.erofs.1.html) 的 LZ4HC 压缩模块与四份文本索引，经 [fsck.erofs](https://manpages.ubuntu.com/manpages/jammy/man1/fsck.erofs.1.html) 解码。早期和恢复只计各自模块子目录的 newc 归档。

| 本机配置 | 内核 Image | vendor 原始模块 | vendor 安装副本 | vendor 目录 EROFS | 早期 gzip | 恢复 gzip |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| [modular-6750](https://github.com/Piracola/Xiaomi-Civi-1S/actions/runs/51928385623/job/160551576812) | 39,909,888 | 855,269,712 | 38,598,552 | 13,549,568 | 1,064,589 | 38,982 |
| [builtin-6750](https://github.com/Piracola/Xiaomi-Civi-1S/actions/runs/51928385623/job/160551576815) | 41,923,072 | 810,023,240 | 34,189,952 | 11,792,384 | 无 | 38,983 |

51928385623 这一轮模块版常规目录有 106 份文件，104 份进入 modules.load，另有显示副本与延后处理的 cnss2。内置版有 101 份，100 份进入清单，另有 cnss2。两种配置的恢复目录均有 6 份。QCA6490 对照还把 wlan 列入延后组。本机两个配置的内核均内置 UFS 控制器与 PHY、initrd 解压、设备映射、dm-verity、快照及 EROFS 支持。

上述测量仅覆盖模块目录，不能推算分区余量。后续脚本改用显式分组，批量请求数与本表所属批次不同，见[成套验收](assembly.md#启动时分别加载什么)。

## 设备树与启动限制

下列组合保留早期 libfdt 测量。后续[双库复核](charger.md#温控通知与设备树顺序)还检查 Android libufdt 的结果，重点核对温区、主屏电源和时序。[配套验收](assembly.md)说明了本批镜像使用的组合。

原厂 vendor_boot 中拼接了 10 份基础树。按根节点 compatible、qcom,msm-id、qcom,board-id 和存在时的 xiaomi,board-id 比较，基础树只有索引 7 与新版一致，覆盖树只有索引 8 与新版一致。索引从 0 起算。37 个表项的 id 和 rev 都是 0，单靠这两个字段无法选板。使用 [libfdt 1.6.1](https://github.com/dgibson/dtc/tree/b6910bec11614980a21e46fbccc35934b671bd81/libfdt) 合并后执行[板级检查](../tests/board.py)。本地复核使用同基线归档中的基础树，并在内存中对归档覆盖树应用红外 compatible 字符串变更后再比对。两份输入和最终合并结果的 SHA-256 均与 51928385623 的四组 CI 记录一致。

| 基础树 / 覆盖树 | 合并字节数 | 节点 | 60 / 120 Hz 各自的点亮指令数 | 60 / 120 Hz 退出低功耗指令数 |
| --- | ---: | ---: | --- | --- |
| 原厂 / 原厂 | 677,684 | 3,705 | 93 / 93 | 4 / 5 |
| 原厂 / 新版 | 675,980 | 3,705 | 70 / 70 | 7 / 8 |
| 新版 / 原厂 | 683,027 | 3,730 | 93 / 93 | 4 / 5 |
| 新版 / 新版 | 681,323 | 3,730 | 70 / 70 | 7 / 8 |

四组均通过板级连接检查。切换覆盖树会改变 [K9E 面板指令和属性](display.md#面板身份与证据)。[本地配套镜像](assembly.md#主屏充电和存储)在新版基础树上恢复原厂启动参数并保留原厂覆盖树，表中为早期交叉复核结果。

新版基础树在 `0xa9000000` 声明 2 MiB 的 ramoops。合并树中 reserved-memory 的固定 reg 范围未见重叠，未覆盖引导阶段新增保留区。默认主屏仍为模拟屏，[显示探测](https://github.com/Piracola/android_kernel_xiaomi_sm8350/blob/3ef794938be970de06b7d8f80e2cc12df53c57fa/techpack/display/msm/dsi/dsi_display.c#L6173-L6191)依赖启动加载器传入面板名。报告保留 `boot_panel_selection_verified=false`。实际选屏、内存布局和故障日志可用性仍未知。
