# Civi 1S 原厂 HyperOS 配套镜像离线验收

**暂不可刷。** 只在电脑上验证了文件间的匹配关系。手机的当前状态、启动策略、选屏和独立恢复能力仍需确认。主线保留原厂 OS1.0.12.0.ULPCNXM 的用户空间和固件。

[四组模块目录验证](https://github.com/Piracola/Xiaomi-Civi-1S/actions/runs/51936209411)使用 `94ef4dd9c3`。[补齐充电和存储接口后的四组验证](https://github.com/Piracola/Xiaomi-Civi-1S/actions/runs/51939362824)使用 [0433615840](https://github.com/Piracola/Xiaomi-Civi-1S/commit/043361584089552d2636329e150ca9712c02c7ed07340f859f20a23305e9fcd0)。各组都以 [5.4.302 qGKI](https://github.com/Piracola/android_kernel_xiaomi_sm8350/tree/3ef794938be970de06b7d8f80e2cc12df53c57fa) 为基线。[九份记录](assembly.csv)区分上述八个作业和一次独立本地构建。只有末行使用本地版本串，整套镜像都取自这一行。CI 只保留诊断文件。不同版本串的模块不可混用。两轮 CI 均通过四组构建与 392 个原厂位置的逐项核对。每组保留两条 Binder 函数未使用的警告。`module_layout` 从 `0xa0ec35a1` 变为 `0xef2c4a24`。本地构建首次在 LTO 链接阶段中断，降到两路并行后完成。

## 启动时分别加载什么

[脚本适配](../tests/hyperos_init.py)在本地核对 6 份原厂脚本的摘要，并生成适配内容。CI 只对 WCN6750 的两套配置核对请求分组，不会读取原厂脚本。[模块目录验收](../tests/load_metadata.py)在导出后重读模块与依赖索引。原厂脚本的请求和历史目录数据见[装载核对](loading.md)和[早期集成评估](integration.md)。

| WCN6750 | vendor 文件 | 明确列入批量请求 | 各自阶段请求 | 早期显示副本 | 恢复环境 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 模块版 | 106 | 101 | 4 | 1 | 6 |
| 内置版 | 101 | 97 | 4 | 0 | 6 |

`vendor` 的模块数等于批量请求、单独请求和早期副本之和。模块版在 `vendor_boot` 的早期目录和 `vendor` 的常规目录各放一份字节相同的 msm_drm。脚本从核过的清单生成明确的名称参数，避免依赖厂商 toolbox 的目录枚举顺序。cnss2 和 icnss2 留在 early-fs，sla 留在 post-fs-data，wlan 留在 boot。脚本发出请求的顺序不能证明并行服务、固件挂载或设备探测的完成顺序。

恢复脚本第 4 项改用 APR 实际依赖的 mmhardware_sysfs_dlkm，原厂缺失的 mmhardware_dlkm 与其功能是否相同仍未知。网络脚本保留原有属性条件。本版原厂和候选均缺少 rmnet_perf。原厂配置中有其他平台引用，不能从静态文件确定本机持久属性或实际选用的网络配置。普通 EXFAT 已内置，取消重复插入。保留原厂 SELinux 策略和留用脚本的属主、权限与文件标签。脚本实际执行域待实机确认。

## 主屏、充电和存储

保留原厂整个 DTBO，包括索引 8 的 K9E 覆盖树。只更新 vendor_boot 内 10 个基础树中的索引 7，并恢复其原厂启动参数。这样保留新版音频连接，也能保留主屏 60 和 120 Hz 原有的 93、93 个点亮命令包与 4、5 个退出低功耗包。四组命令字节摘要均与原厂相同。合并树共 3,730 个节点、1,602 个 phandle，与 CI 测试的全新版组合不同。真实引导程序选择、内存保留、局部高亮与色彩校准尚未验证。

[充电补丁和试验](charger.md)覆盖了电池认证的请求与错误路径。实际固件与服务回应、温控动作仍未测。[存储和统计配置](../patches/hyperos-io.patch)恢复原厂开启的写回限流、ZRAM 回写、任务延迟统计及网络连接计数匹配。原厂 init.target.rc 向 wbt_lat_usec 写入 75000，未启用限流实现时，[默认处理](https://github.com/Piracola/android_kernel_xiaomi_sm8350/blob/3ef794938be970de06b7d8f80e2cc12df53c57fa/block/blk-wbt.h#L108-L111)会返回错误。普通 [ZRAM 回写](https://docs.kernel.org/admin-guide/blockdev/zram.html)仍需用户空间设置后备设备。

小米相机脚本的 memory.cache 和 memory.zram_writeback_control 仍缺少对应实现。[小米公开代码的同名入口](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/0091b8a2fe6600c7056a0c7f93e1e45af7492c3e/mm/memcontrol.c#L5248-L5254)受 MIMISC_MC 控制，原厂这版内核没有启用它。MIGT 调度节点与部分内存回收扩展也有差异。原厂静态内核助手指向 micd，候选沿用基线的空路径。显式模块加载与固件 uevent 不走这一路径，崩溃转储和主动关机仍需核对。双方保留 10 秒热保护延时路径，不能用配置值推断实际保护动作。

## 本地镜像的验收范围

先用 [Android 14 mkbootimg](https://android.googlesource.com/platform/system/tools/mkbootimg/+/refs/tags/android-14.0.0_r1/) 解包和还原原厂镜像，确认被校验的原始区逐字节一致。装配后复核启动头、命令行、内核、启动盘、拼接设备树和模块清单。除长度变化外，原厂启动头保持一致。表中均为字节，末列包含对齐和校验数据。

| 分区 | 原厂数据区 | 本地数据区 | 分区大小 |
| --- | ---: | ---: | ---: |
| boot | 70,254,592 | 58,683,392 | 201,326,592 |
| vendor_boot | 6,098,944 | 5,304,320 | 100,663,296 |
| vendor | 1,679,269,888 | 1,647,116,288 | 1,723,322,368 |

两次独立导出的模块和索引逐字节相同。早期模块子目录的 gzip 测量相差 1 字节，复原两次归档时间可重现该差值。固定文件时间后两个压缩流逐字节相同。表中取完整启动盘装配后的实际长度。

第一次使用 erofs-utils 1.7.1 的 tar 输入方式重建 vendor 时，解码 libsn100u_fw.so 失败，已舍弃该版本。改用 [erofs-utils 1.8.10](https://github.com/erofs/erofs-utils/commit/51b5939b5f783221310d25146e6a2019ba8129b6) 和 LZ4HC，块长 4,096。两版 fsck 都通过全量解码。原厂 5,611 个路径变为 5,370 个，主要变化为用同批文件替换两套旧模块目录。对最终分区只读挂载，逐项比对内容、类型、属主、权限、秒级时间戳、链接和扩展属性，覆盖 5,370 份 SELinux 标签、272 个符号链接和 10 份文件能力属性。文件系统、12,976,128 字节校验树与 13,123,584 字节纠错区均能装入原分区。

从最终 boot 提取的内核配置与本地构建文件逐字节相同。原厂 yupik 的设备和内核清单均指定等级 5。对照 [AOSP Android R 5.4 配置要求](https://android.googlesource.com/kernel/configs/+/refs/tags/android-14.0.0_r1/r/android-5.4/)，核对 247 项基础要求、13 项适用条件和正式版对 debugfs 的限制，均符合要求。把缺失的选项视作未启用后，最终内核与原厂仍有 204 项配置值不同，包括编译器版本、内置和模块选择、平台私有扩展。此范围不包括全部 VINTF、CTS 或运行期兼容性。

## 哪一项需要签名

[Android 验证启动](https://source.android.com/docs/security/features/verifiedboot/avb)通过顶层 vbmeta 认证 boot、vendor_boot 的哈希和 vendor 的校验树。三份内容改变后，必须让新清单和实际内容相符。原厂签名覆盖旧清单。本机原厂和候选内核都未要求为每个模块单独签名，保留版本、CFI、SELinux、dm-verity 和纠错校验。

本地使用临时生成的测试密钥签署独立的顶层清单，签后删除私钥。变更分区的清单标明测试来源。保留原厂 dtbo、odm、mi_ext 描述符和 vbmeta_system 的链式公钥、回滚位置 2。顶层和系统清单的校验标志均为 0。[AOSP avbtool](https://android.googlesource.com/platform/external/avb/+/refs/tags/android-14.0.0_r1/README.md)按各自的公钥核对两套顶层数据，另行重算双根纠错数据。用测试公钥检查原厂签名会失败，测试版中单独换回原厂 boot、vendor_boot 或 vendor 也会失败。

这只能说明文件内部匹配。[AOSP 的解锁状态定义](https://source.android.com/docs/security/features/verifiedboot/device-state)允许启动非厂商签名系统。当前设备状态、厂商实现、回滚索引和动态分区状态仍需现场核对，不能从历史解锁记录推断本次可以启动。

## 恢复与实机准入

原厂 boot 的 recovery 证书与历史原厂备份逐字节核对。已用该证书验证同版本 OTA 的分区清单签名，按大小和 SHA-256 核对 boot、vendor_boot、vendor、dtbo、vbmeta、vbmeta_system、odm、mi_ext。整包仍在下载，整包签名、全部分区和完整系统校验链尚未验证。原厂文件和测试材料只保留在本地。

同版 OTA 清单声明快照支持，6 个逻辑分区的目标大小合计 7,158,583,296 字节。这个数字不能推断当前 super 的余量或快照状态。按 [Virtual A/B 的更新流程](https://source.android.com/docs/core/ota/virtual_ab)，旧槽和共享动态分区不能被当作两台独立系统。官方更新包也不含这台机器的现场备份和个人数据。

**先决条件**　当前无法证明设备的实时版本、活动槽与两个槽的可用性、更新合并状态、分区映射和接受清单的策略。还需要确认同批工作状态备份、独立的数据备份，以及不依赖 Android 正常启动的恢复路径。回到原厂和回到试验前状态是两个不同目标。未获单独授权前不连接或操作手机。

**首次验证**　获准且具备回退条件后，先凭实际内核版本和日志确认运行批次，再核对存储和挂载、主屏选型、触控、充电温控、无线及休眠，之后按[硬件验收表](compatibility.md)逐项检查。遇到存储错误、黑屏、高亮不退出、温度或电量异常、重启循环，应停止试验，按已验证的恢复路径恢复成套匹配的版本，再复查启动、存储和基本功能。
