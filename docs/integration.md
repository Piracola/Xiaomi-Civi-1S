# WCN6750 模块版的镜像集成与回退评估

**本文记录早期的分目录测量。** 最新脚本、完整分区与验证范围见[配套验收](assembly.md)。 优先评估 `modular-6750`，保留 `builtin-6750` 对照早期探测。原厂 HyperOS 仍需运行自己的框架、服务和固件。只更换 boot 无法同步更新 vendor_boot 的早期显示、vendor 的常规模块与 dtbo 的板级配置。现有证据也无法证明能在这台手机上无写入地试跑整套组合。

[本次四组构建](https://github.com/Piracola/Xiaomi-Civi-1S/actions/runs/51928385623)对应 [4e3e770242](https://github.com/Piracola/Xiaomi-Civi-1S/commit/4e3e770242e6eba215df4958646e9eb0f44311759e83835b3dc24e6434b73c9c)。[集成摘要](integration-summary.csv)记录同批内核、设备树和模块索引摘要。[本机两种布局](integration-layout.csv)列出每个文件的位置、大小和哈希。`build_` 开头的字段对应原始编译文件，`bytes` 和 `sha256` 对应安装副本。`ordinal` 只在各自环境的清单或显式请求内计数。上一轮[逐驱动验收](compatibility.md)仍对应 51916861070，不同批次的内核版本串不同，不能交叉取文件。

## 先看启动时能读到什么

原厂 boot 和 vendor_boot 均使用 v3 头、4,096 字节对齐及 gzip 压缩的 newc 归档。启动时各阶段看到的文件不同，详见 [Android 厂商启动分区](https://source.android.com/docs/core/architecture/partitions/vendor-boot-partitions)和[早期模块说明](https://source.android.com/docs/core/architecture/kernel/kernel-module-support)。本表由 [0.12.0 原厂文件](stock-sources.md)逐项解包核对。

| 输入 | 原厂内容 | 5.4.302 模块版的集成要求 |
| --- | --- | --- |
| boot | Image 为 51,450,368 字节，压缩启动盘 18,793,987 字节，内含 5 个恢复模块 | 更换同批内核，同时更新恢复目录和明确指定文件名的脚本。保留其余启动内容。 |
| vendor_boot | 厂商启动盘压缩后 1,865,625 字节，另有 4,223,378 字节的多 DTB 区 | 早期 `/lib/modules` 放本批 msm_drm 及依赖索引。原 45 个 GKI 候选已内置，移除候选布局中旧的 5.4-gki 目录。保留需用的 fstab 与其他板型边界。 |
| vendor | EROFS 中普通目录有 111 个模块，5.4-gki 有 230 个 | 在 `/vendor/lib/modules` 建立同批独立索引，保留可读的同一份 msm_drm。逐处核对[原厂服务请求](loading.md)，不能混入旧模块。 |
| dtbo | 共 37 项，其中第 8 号为 zijin | 选用与基础树、面板驱动同批验证的覆盖树。保留表结构、其他板型和选择条件。 |

### 跨目录的显示依赖

[Android 14 第一阶段 init](https://android.googlesource.com/platform/system/core/+/refs/tags/android-14.0.0_r1/init/first_stage_init.cpp#166)先枚举主次版本号匹配的子目录，再尝试根目录。`5.4-gki` 能匹配 5.4.302。一旦某个子目录实际加载数大于零，函数就返回该次结果。原厂启动盘根目录只请求 `msm_drm.ko`。内置版不需要这一请求。

进入 vendor 后，`goodix_core`、`synaptics_tcm_core_module`、`qti_battery_charger_main`、`mi_thermal_interface` 直接依赖 msm_drm。加上间接使用者，移除 vendor 副本会让 10 个模块在该目录内找不到完整的依赖文件，包括相机和闪光灯。[AOSP 的加载函数](https://android.googlesource.com/platform/system/core/+/refs/tags/android-14.0.0_r1/libmodprobe/libmodprobe_ext.cpp#34)先打开文件，再尝试插入并处理已加载的返回值。不能把早期加载成功等同于后续进程一定能打开文件。

原厂早期与普通目录的两份 msm_drm 均为 4,350,256 字节，整文件摘要不同。逐节比对确认 `.text`、`.modinfo` 和 `__versions` 相同。按符号名称、所属节、类型、绑定、可见性、值及大小解析后，两边的 15,322 条符号记录及各自出现次数一致，75,880 条重定位记录的目标、类型、位置与加数也一致。为防止混批，新版要求两处使用同一次构建的同一个文件，并核对 SHA-256。

### 仍需适配的启动请求

[厂商脚本](loading.md)调用 `modprobe -l` 后并行批量装载。[AOSP 列表实现](https://android.googlesource.com/platform/system/core/+/refs/tags/android-14.0.0_r1/libmodprobe/libmodprobe.cpp#559)遍历的是依赖索引。因此即使没有在常规 modules.load 再列 msm_drm，仍可能再次请求它。原厂 toolbox 未实际运行，不能假定会遵循主机检查顺序。

原厂普通目录的 modules.dep 将 `qca_cld3_qca6750` 指向 icnss2，将 `qca_cld3_wlan` 指向 cnss2。批量脚本跳过后一个文件名。本机只选前一条无线链。新版 `wlan.ko` 依赖 icnss2 和 mi_cnss_statistic。不能把旧脚本中的两种无线请求都重定向到它。`init.target.rc` 的 34 个不同显式请求中，30 个名称命中，cdsprm 已内置，`qca_cld3_wlan`、`qca_cld3_qca6390` 和 `tfa98xx_dlkm` 仍无同名文件或别名。[扩展到其他脚本](loading.md#vendor-其他脚本的请求)后另有 7 个名称，其中 rmnet_perf 的属性触发条件有待确认。还要检查原 K8 充电文件名变化、实际并发顺序和服务就绪信号。

原厂 boot 中的 `init.recovery.qcom.rc` 第 28 至 33 行在 early-init 用绝对路径逐项 insmod。第 4 项 `mmhardware_dlkm.ko` 缺文件。候选恢复环境需按[六项顺序](loading.md)提供真实模块，显式请求第 4 项改为新版 APR 依赖的 `mmhardware_sysfs_dlkm.ko`。两者功能等价性未证实。恢复路径与常规 vendor 路径同名，归档和加载环境独立。

## 安装副本的占用

[第一轮目录核对](https://github.com/Piracola/Xiaomi-Civi-1S/actions/runs/51925951665)发现原始编译文件带有大量调试信息。本轮[离线测试](../tests/load_metadata.py)只对未签名的临时副本使用 `llvm-strip --strip-debug`，若输入已有模块签名标记则停止。检查副本没有遗留 .debug_ 或 .zdebug_ 节，逐节比对可分配节的内容、类型、标志、大小和对齐，再对照同批 Module.symvers、版本记录、模块名、别名及依赖重新验收。没有改变模块签名策略，也没有验证运行时重定位。

以下均为字节。vendor 目录 EROFS 一列包含独立模块与四份文本索引的隔离 EROFS 测量。早期与恢复两列是各自模块子目录的 newc 归档经 gzip 压缩后的体积。

| 本机配置 | 内核 Image | vendor 原始模块 | vendor 安装副本 | vendor 目录 EROFS | 早期 gzip | 恢复 gzip |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| [modular-6750](https://github.com/Piracola/Xiaomi-Civi-1S/actions/runs/51928385623/job/160551576812) | 39,909,888 | 855,269,712 | 38,598,552 | 13,549,568 | 1,064,589 | 38,982 |
| [builtin-6750](https://github.com/Piracola/Xiaomi-Civi-1S/actions/runs/51928385623/job/160551576815) | 41,923,072 | 810,023,240 | 34,189,952 | 11,792,384 | 无 | 38,983 |

51928385623 这一轮模块版常规目录有 106 份文件，104 份进入 modules.load，另有显示副本与延后处理的 cnss2。内置版有 101 份，100 份进入清单，另有 cnss2。两种配置的恢复目录均有 6 份。QCA6490 对照还把 wlan 列入延后组。本机两个配置的内核均内置 UFS 控制器与 PHY、initrd 解压、设备映射、dm-verity、快照及 EROFS 支持。

临时目录用 [mkfs.erofs](https://manpages.ubuntu.com/manpages/jammy/man1/mkfs.erofs.1.html) 的 LZ4HC 压缩，以 [fsck.erofs --extract](https://manpages.ubuntu.com/manpages/jammy/man1/fsck.erofs.1.html) 检查解码。启动盘子树通过归档后重新列出路径核对。两个候选的模块目录实测均小于原厂两套模块的文件数据占用。原厂数据不含目录开销，压缩布局也可能不同，不能把两者差值当作分区空余。完整启动盘、整份 vendor、文件权限和标签、哈希树、纠错区及对齐仍须一并验收。仅留诊断记录，不输出改装镜像。

## 设备树交叉复核

原厂 vendor_boot 中拼接了 10 份基础树。按根节点 compatible、qcom,msm-id、qcom,board-id 和存在时的 xiaomi,board-id 比较，基础树只有索引 7 与新版一致，覆盖树只有索引 8 与新版一致。索引从 0 起算。37 个表项的 id 和 rev 都是 0，单靠这两个字段无法选板。使用 [libfdt 1.6.1](https://github.com/dgibson/dtc/tree/b6910bec11614980a21e46fbccc35934b671bd81/libfdt) 合并后执行[板级检查](../tests/board.py)。本地复核使用同基线归档中的基础树，并在内存中对归档覆盖树应用红外 compatible 字符串变更后再比对。两份输入和最终合并结果的 SHA-256 均与本次四组 CI 的相应记录一致。

| 基础树 / 覆盖树 | 合并字节数 | 节点 | 60 / 120 Hz 各自的点亮指令数 | 60 / 120 Hz 退出低功耗指令数 |
| --- | ---: | ---: | --- | --- |
| 原厂 / 原厂 | 677,684 | 3,705 | 93 / 93 | 4 / 5 |
| 原厂 / 新版 | 675,980 | 3,705 | 70 / 70 | 7 / 8 |
| 新版 / 原厂 | 683,027 | 3,730 | 93 / 93 | 4 / 5 |
| 新版 / 新版 | 681,323 | 3,730 | 70 / 70 | 7 / 8 |

四组均通过板级连接检查。对 K9E 42 02 0A 面板，切换覆盖树会改变 DSI 包序列。新版少了 23 个点亮包，退出低功耗时多了 3 个前置包。宽高属性原始值由 683 × 1517 改为 68 × 152，原厂值为 2047 的 `mi,panel-hbm-backlight-threshold` 属性在新版中缺失。供电引用仍指向同一节点。先对照[面板代码](display.md)查清单位、阈值使用和时序，再决定是否调整。不能仅凭上述检查混用两批设备树。

新版基础树还声明了位于 `0xa9000000`、大小 2 MiB 的 ramoops。扫描合并树中 reserved-memory 子节点的固定 reg 范围未见其他重叠项。该结果不涵盖引导阶段新增的保留区。默认主屏仍指向模拟屏，真实选屏、内存布局与故障日志可用性均待实机证实。

## 原厂参考与回退条件

已按[原厂分区摘要](stock-sources.md)核对六份参考文件。它们不包含整套系统、动态分区元数据、用户数据或当前槽位的现场快照。原厂 vendor_boot 的 fstab 把 vendor 标为早期挂载、逻辑分区、按槽选择并启用 AVB。该版本的 [OTA 元数据](https://android.googlesource.com/platform/system/update_engine/+/refs/tags/android-14.0.0_r1/update_metadata.proto#339)还声明了快照支持。不能把切换槽位当作整套恢复保证，参见 [Virtual A/B 的快照与合并](https://source.android.com/docs/core/ota/virtual_ab)。

1. **先验证恢复能力。** 获得用户单独确认后，先只读确认当前版本、两个槽的实际状态、更新或快照合并状态、受影响分区与当前运行镜像的备份摘要。把回到原厂版本与回到测试前状态分开核对。验证不依赖 Android 正常启动的恢复入口、可用的同版本官方恢复材料及独立数据备份。缺少其中任一关键条件就不进入启动测试。
2. **再验证候选整体。** 先解决脚本、主屏选择与恢复请求，完整检查权限、属主、SELinux 标签、启动头、压缩、对齐和整套分区容量。需有与设备信任策略相容的验证路径。原签名描述符只覆盖原内容，不能原样用于修改后的镜像。没有确认能同时提供整套候选文件的非持久测试方式时，暂停并重新评估，不能默认改写备用槽。
3. **限定首次试验目标。** 实机操作另行决策。获准后以实际内核版本、启动日志、板型和模块身份确认候选确实运行，优先观察 UFS、挂载、显示、触控、温度和电量。出现存储错误、黑屏、高亮不退、保护读数异常或循环启动，停止测试并按预先核对的方式恢复成套匹配的分区，再复核版本和基础功能。其余项目按[硬件验收表](compatibility.md)逐项验证。
