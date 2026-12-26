# 原厂驱动清单的来源

目标为 Xiaomi Civi 1S（zijin），Android 14，HyperOS V816.0.12.0.ULPCNXM。项目用[逐文件清单](stock-manifest.csv)固定来源和顺序。原厂样本均为 5.4.274，目标内核为 5.4.302。清单中的路径是构建目标，不能作为手机上的加载命令。

| 组名 | 原厂路径 | 位置数 | 版本化导入数 |
| --- | --- | ---: | ---: |
| vendor | vendor 分区 lib/modules | 111 | 7,126 |
| vendor_gki | vendor 分区 lib/modules/5.4-gki | 230 | 13,844 |
| vendor_boot | 厂商启动盘 lib/modules | 1 | 736 |
| gki | 厂商启动盘 lib/modules/5.4-gki | 45 | 1,688 |
| boot | 恢复环境实际存在的模块 | 5 | 137 |

合计 392 个文件位置、387 种文件内容、320 个文件名、319 个目标路径。23,531 条版本化导入按文件位置累计，包括重复的恢复模块和每个模块的 `module_layout`。在两份 WLAN 文件都叫 `wlan` 的情况下，目标路径相同，芯片配置不同。表内同一文件在不同位置出现时都保留。设备别名用竖线分隔，保留别名内的空格。原始加载清单的顺序与实际探测顺序可能不同。

## 固定输入

从[小米官方完整更新包](https://bn.d.miui.com/OS1.0.12.0.ULPCNXM/miui_ZIJIN_OS1.0.12.0.ULPCNXM_cac67dee4a_14.0.zip)按 HTTP Range 读取 ZIP 元数据及所需的 payload 分块。清单起点为 ZIP 文件偏移 3850，含签名区的元数据长度 214093 字节。解读分区表和写入区间后，按每个操作的 SHA-256 核对压缩数据，解压对应块，从 [EROFS](https://docs.kernel.org/filesystems/erofs.html) 读取目录、两个加载清单和全部 341 份 vendor 模块。初次建立清单时仅按需读取，完整 vendor 的后续复核见下文。下表的分区目标值来自 payload 元数据，本地已有的两份启动盘也已逐字节计算摘要并比对。

| 输入 | SHA-256 |
| --- | --- |
| 完整包 payload 元数据 | `7a1a25ce7c6f16ed2cf19490e7620fab2c2f0d225096cbb5f849a8ffc615a751` |
| boot | `f255135df8442f144431320ec6600171649d18f42f03a50024cf59e462e173c2` |
| vendor_boot | `d827e55dec4cde302a314ae65f54fdb8bc4514dfa2ab356ace520d7f0463500a` |
| vendor | `3c50559bcaf295c6b7ea2ea858742e3cc6feb38e8a9913f2dcbff3da58ca1e83` |
| vendor 常规 modules.load | `5f1c81ccbef3690d774dc1903089f0bcf15cd0739ddf8e134c2e32e566d453d1` |
| vendor 5.4-gki/modules.load | `17ee31f50bbdf1ba5d7c95d5f1ea416fccde90fa17005ef151a4271668bbc785` |

[从 0.11.0 到 0.12.0 的官方差分包](https://bn.d.miui.com/OS1.0.12.0.ULPCNXM/miui-blockota-zijin-OS1.0.11.0.ULPCNXM-OS1.0.12.0.ULPCNXM-21f51b36c4-14.0.zip) SHA-256 为 `a2c9a59324f97116c0c0c8b70d995892fca5a6941d1f90f98f02d3c5fd4a9fa7`，其目标分区摘要与完整包一致。常规 111 份模块与[同机型公开样本](https://github.com/mseoje05-cell/civi1s/tree/dec45d95f5ca563cc1614532ea6d150a5be75807/vendor_modules)逐个摘要相同。对于[相邻版本公开 GKI 目录](https://github.com/gm-stuffs/xiaomi_zijin_dump/tree/46e85ebfda2745999995caa6fbf67489b56eb6a3/vendor/lib/modules/5.4-gki)，230 个名称都相同，222 个位置的文件名有变化。229 个模块内容相同，GKI 的 `msm_drm.ko` 在目标版本多出 `vfree`、`vzalloc` 两条导入。以目标版本为准。

### 集成复核

早期离线集成先补齐了完整 vendor 分区。整包复核结果见下文。六份本地原厂参考的完整 SHA-256 均与目标分区表相符。除上表中的 boot、vendor_boot 和 vendor，下列三项也已复核。

| 输入 | SHA-256 |
| --- | --- |
| dtbo | `3eda69942e20bceff4c62041681869b850993a9a61cd985bbc3f44a63aebedcd` |
| vbmeta | `4aa243f0beb4d43f2ea9e49ee7b4eca5008d32ed0aac0152720986b00e7f44b4` |
| vbmeta_system | `406a35417b43b87f3052485f4814ed61263e53fa317b88d7bf319e3bacc2f3ee` |

按 [AVB 格式](https://android.googlesource.com/platform/external/avb/+/refs/heads/main/README.md)使用内嵌公钥验证了两个 vbmeta 文件的签名，并核对了主表至 vbmeta_system 的链式公钥。boot、vendor_boot、dtbo 按签名描述符复算的摘要均相符。vendor 完整长度 1,723,322,368 字节。[Android 14 avbtool](https://android.googlesource.com/platform/external/avb/+/refs/tags/android-14.0.0_r1/avbtool.py) 的哈希树验证对 1,679,269,888 字节数据复算根摘要，并核对了 13,230,080 字节的树。后续重算纠错区并比对字节，没有注入损坏来测试纠错能力。

### 完整更新包复核

同版[小米完整更新包](https://cdnorg.d.miui.com/OS1.0.12.0.ULPCNXM/miui_ZIJIN_OS1.0.12.0.ULPCNXM_cac67dee4a_14.0.zip)共 5,736,294,926 字节。用本地历史原厂 boot 内的 recovery 证书核对签名者，检查整个 ZIP 的 CRC 和外层 CMS 签名。外层采用旧式 SHA-1，另验 payload 元数据与内容的 RSA/SHA-256 签名和 payload_properties.txt 中的两项哈希。按清单核验全部 3,735 个操作的压缩数据、目标位置与解压长度，重建 28 个分区，大小和 SHA-256 全部匹配。

| 输入 | SHA-256 |
| --- | --- |
| 完整 ZIP | `6524e7f8ce4a7b87dcc8c0f4c3fb2bbe3167b566b391df9329d1b6c0e77a827d` |
| payload.bin | `e0f030fce644c45763fee9dae69903e15a7ba5931d31c4657b342730466e9ce0` |
| recovery 证书 DER | `d45f076fe23a1a5b7f486e3ff41547a2023dbfe1fe73353b1e48ebdfed72cc6f` |

这些证据固定了本地原厂参考，无法证明手机现在接受的公钥、回滚索引、槽位和恢复条件。详见[配套验收](assembly.md#恢复与实机准入)。

### 同版本线刷包复核

[小米 Fastboot 包](https://cdnorg.d.miui.com/OS1.0.12.0.ULPCNXM/zijin_images_OS1.0.12.0.ULPCNXM_20250212.0000.00_14.0_cn_9001687e75.tgz)共 7,121,060,121 字节，SHA-256 为 `e1c36a7ff2f8176ef29344f1974ffa4dd1d4053e44f11b9c95853c9e6c665660`。已检查 gzip CRC，MD5 与[公开索引](https://mirom.ezbox.idv.tw/en/phone/zijin/)一致。归档包含 94 个文件。信任依据限于下述与签名 OTA 逐项核对的内容，未验证 TGZ 整包签名或额外文件的真实性。

对照包中脚本的文件映射，从归档直接核对 22 项，用 Android 14 的 simg2img 和 lpunpack 从 super 提取 6 项。按大小和 SHA-256 比对，16 项原样一致，包括 boot、vendor_boot、dtbo、vbmeta、vbmeta_system 及全部 6 项逻辑分区。另 12 项只在比较时向 4 KiB 边界补零后与 OTA 一致，包括 aop、cpucp、devcfg、featenabler、hyp、keymaster、qupfw、shrm、tz、uefisecapp、xbl、xbl_config。没有改写原文件。

线刷包的 super 展开后为 9,126,805,504 字节。按 [AOSP 动态分区格式](https://android.googlesource.com/platform/system/core/+/refs/tags/android-14.0.0_r1/fs_mgr/liblp/include/liblp/metadata_format.h)复核几何信息、元数据头和分区表摘要，3 份元数据内容一致，各自的备份也相符。它们描述同一个布局。6 项 A 槽逻辑分区合计 7,158,583,296 字节，B 槽对应项均为 0 字节。这个布局只属于线刷包。见[恢复限制](assembly.md#恢复与实机准入)。

### 模块内容复核

将完整 vendor 中的 341 份模块和两个加载清单再次逐项核对，另从两个启动盘复核 51 个位置，均与原清单相符。压缩前，普通 vendor 模块共 52,553,000 字节，GKI 模块共 70,526,424 字节。两组文件数据分别占 4,600 和 6,096 个 4 KiB 块，合计 43,810,816 字节，未计目录和索引。

## 判定规则

[核验程序](../tests/verify_inventory.py)检查清单整体摘要、位置、两个 vendor 加载清单摘要、内核版本和每个 ELF 在同次构建的导入、导出、依赖、别名与版本值。每个内置候选还要有链接符号，存在 OF 匹配串时还在 Image 中查找。部分内部函数在 LTO 后有后缀，在 vendor_gki 组对私有符号使用去后缀形式。对早期 PDC、UFS PHY、exFAT、QBT 和内置触控 SPI 另查实际注册表。上述静态证据均不能证明真实探测或中断、供电、休眠功能。

vendor_gki 中有 164 个文件名未出现在其余四组。160 项有 `modules.builtin` 记录，另 4 项由 [dataipa](https://github.com/Piracola/android_kernel_xiaomi_sm8350/tree/3ef794938be970de06b7d8f80e2cc12df53c57fa/techpack/dataipa/config) 和 [video](https://github.com/Piracola/android_kernel_xiaomi_sm8350/tree/3ef794938be970de06b7d8f80e2cc12df53c57fa/techpack/video/config) 设置小写 `obj-y`，未进入[只收集 obj-Y 的清单](https://github.com/Piracola/android_kernel_xiaomi_sm8350/blob/3ef794938be970de06b7d8f80e2cc12df53c57fa/scripts/Makefile.modbuiltin#L12-L36)。对这四项同时核查内核导出、初始化入口和符号提供者。下列位置按 0.12.0 原厂清单，从 1 开始。

| 位置 | 模块名 | vmlinux 导出 | 初始化入口 |
| ---: | --- | --- | --- |
| 7 | gsim | gsi_register_device | gsi_init |
| 14 | ipa_clientsm | ipa_mhi_register | ipa_clients_manager_init |
| 116 | msm-vidc | msm_vidc_open | msm_vidc_init |
| 183 | rndisipam | rndis_ipa_init | rndis_ipa_init_module |

原厂 qGKI 与 GKI 的 `module_layout` 分别为 `0xba39cbb8` 和 `0x1e5b7ab7`。本机历史运行记录为 qGKI。GKI 目录用于源码覆盖核对，不会把两套清单合并加载。恢复脚本的第 4 项 `mmhardware_dlkm.ko` 在两处原厂目录均无文件，故 boot 位置只记 1、2、3、5、6。重编后的 APR 明确需要 `mmhardware_sysfs_dlkm`，核验程序单独检查其依赖顺序。项目不分发原厂二进制、升级包或任何手机内容。
