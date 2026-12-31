# Civi 1S 原厂 HyperOS 配套镜像离线验收

**暂不可刷。** 候选镜像的匹配关系只在电脑上核对过，尚未在手机上验证候选。原厂包和两套签名链已核对，SELinux 严格编译未通过。2026-12-27 已在 bootloader、fastbootd 和 Android 三种模式下核对过手机；2026-12-31 做了[现场复核](#现场只读复核2026-12-31)（其中两次更新引擎合并请求被 SELinux 拒绝）、[除 `userdata` 外 109 个分区的备份与 root 状态复测](#实机备份与状态复测2026-12-31)，并在手机卡第一屏后按机主授权[刷入原厂 `boot_a`](#刷入原厂-boot_a2026-12-31)，19:13 又按授权[把原厂 `vendor.img` 同内容写回 `vendor_a`](#vendor_a-同内容写回2026-12-31-1913)：设备现在运行原厂内核，当前启动没有 root。硬件回滚下限、设备是否接受测试顶层公钥与清单、启动链损坏后的恢复与写回、备份的写回与恢复流程和 5.4.302 的实机行为仍未确认；fastbootd 的读数已在 12-31 18:35 重新取得（对应字段与 12-27 相同）。主线保留原厂 OS1.0.12.0.ULPCNXM 的用户空间和固件。

## 257a036 配套复验

[Millet 回执修复](millet.md#原厂监控只登记一次)使用本地 WCN6750 模块版 `5.4.302-qgki-modular-257a03614c-6750-local` 重建。四个分区均为电脑验证样本，不能刷写。清单中的 [Image、模块与索引](assembly.csv) 同批取用。此前的 `13dbf9d` 样本只对应此前提交。

| 核对项 | 本批结果 |
| --- | --- |
| 启动 | 逐项比对原厂启动盘，沿用已核验的文件顺序和新增文件头，重新生成脚本并换入本批内核、6 个恢复模块和 1 个早期显示模块。原厂 DTBO 不变。10 棵基础树只改索引 7，恢复原厂启动参数，再与原厂索引 8 覆盖树分别用两种工具合并，均通过板级检查 |
| vendor | 重读原厂 5,611 个路径，按本批装载计划更新 106 个模块和 4 份索引。完整解码并复查 5,370 个路径，保留对应的 5,367 项元数据，核对全部 SELinux 标签、272 条符号链接和 10 份文件能力。早期与正常目录中的显示模块逐字节相同 |
| 完整性 | 11 项中只有 boot、vendor_boot、vendor、vbmeta 变化。原厂和本批各自通过 AVB 验证，顶层测试私钥已销毁，系统子链仍用原厂公钥。交叉指定公钥均被拒绝。三个数据分区分别双向互换，完整校验均拒绝。两组 vendor 交叉使用 verity 根摘要也都失败。候选的 13,385,728 字节 FEC 复算一致，修改数据区末字节的副本未通过 verity |
| 系统与策略 | 从启动盘读回版本和配置，VINTF 接受 5.4.302 和边界对照 5.4.61，拒绝 5.4.60。56 份 vendor 接口文件和 11 份 SELinux 文件与原厂相同。直接按同版 OTA 校验 10 份 CIL 输入。严格编译的六组结果均为退出 255、202 条诊断、538 处 allow 引用，与原厂对应组逐字一致 |
| 恢复 | 在电脑临时目录展开同版线刷包，核对三组主备元数据和六个逻辑分区。仅还原一半 vendor 可被检出。完整还原后四项摘要和整个 9,126,805,504 字节 super 摘要回到原值。未验证手机独立恢复 |

## f523b2c 配套镜像（2026-12-31，Actions 输入）

本批按机主“之后的构建都走 GitHub Actions”的要求，用[手动触发的运行 52820900311](https://github.com/Piracola/Xiaomi-Civi-1S/actions/runs/52820900311)上传的 modular-6750 装配输入重建，没有做本地内核构建；该运行在分支 `ci/upload-assembly-inputs`（`f523b2c`）上，尚未合入 main。输入的内核版本串是 `5.4.302-qgki-modular-f523b2c801-6750-g3ef794938be9-dirty`。输入的 `build.sha256`（149 行）逐项校验通过；`compiled/Image` 的摘要与同次报告产物的 `kernel.sha256`、`kmod.json` 一致，`report/` 下的 `kmod.json`、`inventory.json` 与报告产物逐字节相同。四个产物与装配脚本在本地未跟踪目录 `artifacts/zijin-integration/assembly-20261231/`，规格在同级的 `assembly-spec-20261231.md`。只有 boot、vendor_boot、vendor、vbmeta 重建；`dtbo`、`mi_ext`、`odm` 沿用原厂，其余分区未重建。

本批只取用 modular-6750 一组的装配输入，没有装配另外三组。当前 main 的代码状态另由[手动触发的运行 52825480037](https://github.com/Piracola/Xiaomi-Civi-1S/actions/runs/52825480037)（提交 `5ea4696`）完整构建并检查四组内核与模块：内置与模块 × QCA6490 与 WCN6750 四个作业全部成功，没有生成分区镜像，内核基线同为 `3ef794938be9`。四份报告的 `inventory.json` 摘要与各自 `kmod.json` 的记录一致；各组检查 392 个原厂位置、覆盖其中 390 个（另 2 个属于另一种无线配置），每种链接方式下两种无线配置合计覆盖 392 个；modular-6750 的内核配置摘要与本批输入相同（`6c01c1b0…`）。这次运行在 main 上只上传诊断文件，没有上传装配输入；四组构建出的 Image 和模块没有用于本批四个镜像，本批镜像仍来自运行 52820900311 的输入。`5ea4696` 之后的 main 提交只改动本文档。这些是 CI 构建与静态校验，不是实机验证。四份报告与摘要在本地 `ci-verify/52825480037/`。

| 文件 | 字节 | SHA-256 |
| --- | ---: | --- |
| `boot.img` | 201,326,592 | `1fd2b2de7fc4c22f2ed834e3a8bfa35518177828e1b0c441fa4796c218ee9a16` |
| `vendor_boot.img` | 100,663,296 | `11f3f1bdee2f867d0233d69291636d95eb3837e13ef469f160e4d5eca4126f9f` |
| `vendor.img` | 1,723,322,368 | `5570ddac990d0765f58fa02da42ce630d31d8cff8622713af6f7768d6f7a9a7c` |
| `vbmeta.img` | 8,192 | `cfe999fd72ad102327dab556b342db9734d270a49bd879c981444a44f4d9f220` |

| 核对项 | 本批结果 |
| --- | --- |
| 启动 | 沿用原厂 v3 头，只改内核长度与 ramdisk 长度；ramdisk 替换 5 个恢复模块、新增 `mmhardware_sysfs_dlkm.ko`，并把 `init.recovery.qcom.rc` 里的 `mmhardware_dlkm.ko` 改成 `mmhardware_sysfs_dlkm.ko`，其余项逐字节不变。用上一批（257a036）的输入重建时，载荷与旧候选的前 58,720,256 字节逐字节一致（旧候选的 AVB footer 未复现） |
| vendor_boot | 头部只改偏移 24（压缩 ramdisk 长度）与偏移 2100（10 棵设备树总字节数）；删除 `lib/modules/5.4-gki` 全部内容；`lib/modules/` 下换入候选的 5 个早期文件，其中只有 `msm_drm.ko` 与原厂不同，4 份索引与原厂和候选输入都逐字节相同；索引 7 的基础树换成候选 `yupik.dtb` 并恢复原厂 `bootargs`。用上一批输入重建时，载荷与旧候选的前 5,308,416 字节逐字节一致 |
| vendor | 从原厂目录树按规则删除 244 个路径、把 `lib/modules/` 换成候选的 106 个模块与 4 份索引、改 3 份脚本，对普通文件和目录重设 uid、gid、mode、mtime 和 xattrs 后用 erofs-utils 1.8.10（`lz4hc,12`、块 4096）重建；erofs 为 1,647,112,192 字节，与 `aac5cf9557` 的候选同大（比 257a036 的候选小 126,976 字节）。挂载后的镜像与 `aac5cf9557` 的期望布局逐路径比对（113 个替换文件用本批摘要）：5,370 个路径，缺失 0、多余 0、逐字段差异 0（符号链接权限位除外） |
| 签名与完整性 | 顶层 vbmeta 用一次性 RSA2048 测试密钥签署（头 256、认证 320、辅助 4224 字节，23 个描述符），链描述符的公钥是 520 字节的 AVB 公钥 blob（SHA-1 `b2a02f1e…`，与原厂一致）；测试私钥已删除。`avbtool verify_image`（验证对象是 4,800 字节的有效内容，表中的 8,192 字节文件尾部为零填充）顶层用测试公钥、链用原厂公钥验证：vbmeta 签名、`vbmeta_system` 链、boot、dtbo、vendor_boot 的哈希，以及 mi_ext、odm、vendor 的校验树全部通过。vendor 另用 veritysetup 2.4.3 独立复核（`--no-superblock`、数据块数 409,978、根摘要 `1d30eb92…`）通过；在副本里把数据区偏移 1,679,265,792（最后一个数据块）的一个字节翻转后，同一位置被拒绝。这一项只覆盖候选 vendor 的正例和末块翻转反例。反例：候选 vbmeta 配原厂 boot、原厂 vbmeta 配候选镜像都被拒绝；原厂 vbmeta 配测试公钥在验签阶段即失败 |
| libavb 槽位场景 | 用 Android 14 libavb 1.2.0 的文件版测试程序执行了 7 个场景（`libavb-harness/`，harness 源码与 `run.log` 在本地未跟踪目录，标志为 `AVB_SLOT_VERIFY_FLAGS_NONE`，默认信任集合同时包含测试与原厂顶层公钥）：候选集在解锁与上锁下都返回 OK（解锁只影响上报的设备状态，信任集合不变，因此这不能推出真机上锁会接受测试签名）；把 boot 换成原厂镜像返回 VERIFICATION 错误；原厂集返回 OK。另有三项补充：回滚索引存储值高于镜像值返回 ROLLBACK_INDEX 错误；用另制的 `vbmeta2.img`（链公钥不同，非候选镜像）配原厂 `vbmeta_system` 返回 PUBLIC_KEY_REJECTED；只信任原厂顶层公钥时候选集返回 PUBLIC_KEY_REJECTED。libavb 会读入并验证 `vbmeta` 与 `vbmeta_system` 两份清单；分区载荷里只读入并校验带哈希描述符的 boot、dtbo、vendor_boot，vendor、odm、mi_ext 是校验树分区，设计上由启动后的 dm-verity 校验，vendor 已用 veritysetup 离线复核。场景 4、5、7 按原设想应当失败而实际返回 OK：vendor 是校验树分区、libavb 不读其内容；回滚检查只在镜像值低于存储值时报错；场景 7 与场景 1 是同一组输入（仓库里没有另一把密钥签署的 `vbmeta_system`），返回 OK 不构成交叉组合。回滚与链公钥的失败方向由前两项补充覆盖；vendor 不在 libavb 检查范围，由上一行的 veritysetup 复核负责 |
| 电脑恢复演练 | 用自写的稀疏与 LP 元数据解析器（`recovery-rehearsal/`，演练容器内没有 `simg2img`、`lpunpack`、`lpdump`、`lpmake`，本地 AOSP 副本也缺 `libsparse` 与 `liblp` 的实现源码）在线刷包的 super 副本上完成：展开后 super 为 9,126,805,504 字节、摘要 `e567c3bb…`；6 个 A 槽逻辑分区与记录一致（`vendor_a` 另与原厂 vendor 文件的摘要相同）；按包内 LP 区段写入候选 `vendor.img` 后，vendor 区段摘要等于候选、其余 5 个分区与 vendor 之外的两段区段未变；只写前 1,677,197,312 字节（约 97.3%，按设备前两个区段的长度模拟）时，整盘摘要既不同于基线也不同于完整写入候选后的状态，`vendor_a` 摘要既不同于候选也不同于原厂，可检出；写回原厂数据后整盘摘要回到 `e567c3bb…`，6 个分区全部回到原值。boot、vendor_boot、vbmeta 是物理分区，只记录摘要、未写入。演练后复算候选四件摘要，与演练前清单一致。演练按包内 LP 元数据进行（`vendor_a` 为单个连续区段，起扇区 10620928）；设备上 `vendor_a` 是 3 个区段（起扇区 9281536），未在设备布局上实测。本次只在电脑上改写包内 super 副本的 vendor 数据区段：未验证 tgz 签名，未测试重写 LP 元数据或分区表。演练不涉及真机，也不证明设备接受候选 vendor |
| 已知偏差 | vendor 校验树没有 FEC（原厂 2 个根、13,385,728 字节），因为本机没有 AOSP 的 `fec` 工具，因此也没有 FEC 复算；272 个符号链接的权限位是 0777（原厂为 0644 或 0755），内核忽略该位 |
| 严格策略编译 | 用容器里 Ubuntu 的 `secilc 3.3-1`（与 2026-12-27 同一二进制，摘要 `035915cb…`）重跑：系统侧 CIL 从线刷包 super 的 `system_a`、`system_ext_a`、`product_a` 提取（该 tgz 未验签；三个分区摘要与记录一致，记录显示它们与签名 OTA 的对应分区逐字节相同），vendor 侧分别取原厂与候选 `vendor.img`。两套输入的 10 份 CIL 摘要都与 12-27 的清单一致，候选 vendor 的 `plat_pub_versioned.cil` 和 `vendor_sepolicy.cil` 与原厂逐字节相同。保留 neverallow 检查时（不加 `-N`/`--disable-neverallow`，该选项在 secilc 3.3 里是禁用 neverallow），两套输入都是退出码 255、202 条诊断、未生成输出，日志 144,892 字节、摘要 `58614ac9…`，彼此逐字节相同，也与 12-27 的 `secilc-30.log` 逐字节相同；带 `-N` 关闭检查时两套输入都退出 0，各生成一份内容相同的 1,351,189 字节策略（摘要 `449a375c…`），但这不算严格检查。结论取自保留 neverallow 的那次：相对原厂没有新增冲突，原厂与本批都因同样的 202 条 neverallow 未通过；它不是实机验证。脚本、输入摘要和日志在本地 `policy-recheck/` |
| 系统接口兼容性 | 用上一批同一个 `checkvintf`（ci.android.com 构建 17174556 的单个产物，17,730,416 字节，摘要 `edc141d1…`，与上一批审计包记录相同）沿用上一批的调用选项重跑，并补两组对照：系统侧取自线刷包 super 的 `system_a`、`system_ext_a`、`product_a`、`odm_a`（该 tgz 未验签，记录显示与签名 OTA 的对应分区逐字节相同），vendor 侧取候选与原厂 `vendor.img`，内核版本与内嵌配置从候选 `boot.img` 取出（release `5.4.302-qgki-modular-f523b2c801-6750-g3ef794938be9-dirty`，配置摘要 `6c01c1b0…`）。候选 vendor 配完整 release 串与只写 `5.4.302` 两种写法都是退出 0、COMPATIBLE；边界对照 `5.4.61` 退出 0，`5.4.60` 退出 65（INCOMPATIBLE，工具报告矩阵等级 5 的最低 LTS 是 5.4.61）；原厂 vendor 配原厂内核退出 0、COMPATIBLE。候选 vendor 的 56 个 VINTF 文件与原厂逐字节相同，上一批记录的 99 个 VINTF 输入条目全部匹配。这只检查清单与内核版本、配置的兼容性，没有模拟框架 APEX 激活、CTS、硬件探测或服务启动，也不是实机验证。日志、脚本与摘要在本地 `vintf-recheck/` |

这四个文件是离线测试产物，暂不可刷；写入仍需机主单独授权。尚无手机接受本批测试签名或启动本批镜像的证据；设备当前运行原厂 `boot_a`，见[刷入原厂 boot_a](#刷入原厂-boot_a2026-12-31)。

## 13dbf9d 配套复验

[四种指纹结束通知](display.md#原厂指纹结束通知)合入后，按本地模块版 `5.4.302-qgki-modular-13dbf9d4e7-6750-local` 重新装配。使用[该批构建清单](backport-builds.csv)中的 Image、模块和索引。[装配记录](assembly.csv)按提交区分各批本地模块版，`installed_ko_bytes` 统计正常目录的模块字节数。在 Windows 上独立读回签名镜像，三个数据区摘要均与签名前相同。11 个分区中只有 boot、vendor_boot、vendor、vbmeta 变化。

| 核对项 | 本批结果 |
| --- | --- |
| 启动与装载 | boot 含 6 个恢复模块和修订后的恢复脚本。vendor_boot 删除 50 个旧 GKI 路径，早期显示模块与正常目录逐字节相同。10 棵基础树只改索引 7，保留原厂启动参数和 DTBO，原厂第 8 号覆盖层通过两种合并器 |
| vendor | 原厂 5,611 个路径先与原始镜像逐项比对。新镜像含 106 个模块和 4 份索引，解包核对 5,370 个路径的内容与元数据，包括全部 SELinux 标签及 10 处文件能力。原有的 5,367 个路径保留对应权限、属主、时间和扩展属性 |
| 签名与完整性 | 原厂整链用原厂公钥复核。离线样本的顶层用一次性测试公钥，系统子链保留原厂公钥，AVB 标志均为 0。10 个原厂、16 个候选及交叉场景符合预期。互换顶层公钥被拒。单独混用 vendor 时，两个方向均能通过启动元数据检查，均被完整校验树和 verity 拒绝。重算的 13,385,728 字节 FEC 数据完全相同，改动最后一个数据字节也被检出 |
| 系统兼容与策略 | 从 boot 回读内核版本与配置。实际 5.4.302 和边界对照 5.4.61 通过 VINTF，5.4.60 被拒。vendor 中 56 份 VINTF 和 11 份 SELinux 文件与原厂相同。**严格策略编译仍失败**，六组各退出 255，均有 202 条诊断、538 处 allow 引用，日志与原厂各对应组逐字相同 |
| 电脑恢复演练 | 在临时文件内验证四项替换和其余五个逻辑分区不变。只还原 vbmeta 会造成混装。全部还原后四项摘要、六个逻辑分区及整个 9,126,805,504 字节 super 的摘要都与初始值一致 |

装配审计包 SHA-256 为 `d8db1972862f3d306e51eb7050bcc15a2808231cb487d7dbf237f275b9596508`。恢复前后 super 的 SHA-256 为 `e567c3bb12cb81515cc17bc5d5957daef2ca9ac43c42c02a5d6fea5883e0b3ee`。测试私钥已销毁。尚无手机接受测试签名、启动或恢复的证据，仍需核实[实机准入](#恢复与实机准入)。

## 6bd4be1 配套复验

本批只装配[普通内核 WCN6750 模块版](backport-builds.csv) `5.4.302-qgki-modular-6bd4be13d2-6750-local`。首次写入时主机磁盘耗尽，已丢弃中断的签名产物。停机备份与恢复后的容器分别核对 20 项启动输入和 25 项 vendor 输入，全部匹配后重新装配。四个分区必须来自同一批次。

| 核对项 | 本批结果及边界 |
| --- | --- |
| 分区内容 | 11 个镜像中仅 boot、vendor_boot、vendor、vbmeta 改动。DTBO 仍为原厂，vendor_boot 只替换索引 7 的基础树。vendor 回读 5,370 个路径，含 106 个模块，保留的 5,367 项元数据一致 |
| 签名与反例 | 顶层按本次离线测试公钥验证，系统子链按原厂公钥验证，AVB 标志为 0。libavb 的 10 个原厂场景和 16 个候选及交叉场景符合预期。互换公钥、提高回滚门槛、缺少请求的分区或混入另一批启动镜像均被拒绝。测试私钥已销毁，设备是否接受该签名未知 |
| vendor 完整性 | 两个方向单独混用 vendor 时，启动分区的元数据检查均可通过，完整校验树和 verity 均拒绝。正常组合验证成功，独立重算的 13,385,728 字节 FEC 校验数据一致。把数据区最后一个零字节改成 1 后，验证在偏移 1,679,265,792 的块失败 |
| 系统接口 | 从最终 boot 中回读 Image、内嵌配置和版本。用同版系统与重新提取的 vendor 运行 checkvintf，实际 5.4.302 和边界对照 5.4.61 通过，5.4.60 被拒绝。vendor 的 56 份 VINTF 和 11 份 SELinux 文件与原厂逐项一致 |
| **严格策略未通过** | 10 份 CIL 输入按三种顺序、策略版本 30 和 33 分别编译。每次均退出 255，有 202 条 neverallow 诊断，其中平台文件 145 条，厂商目录的版本化公共文件 57 条，共引用 538 条 allow 记录。各组与原厂对应日志逐字相同。未放宽检查，实际启动加载的策略及服务权限仍待确认 |
| 电脑恢复演练 | 将同版线刷包的 super 展开成临时文件，先按 OTA 摘要核对 6 个逻辑分区。替换四件后，其余 5 个逻辑分区保持不变。只还原 vbmeta 不匹配任何一套。全量还原后四项摘要及整个 9,126,805,504 字节 super 的 SHA-256 均与初始值一致。未操作手机、切槽或执行线刷脚本 |

本地留存的装配审计包 SHA-256 为 `560271f69c086cc37f441c0bd082b614eb7694628f597484df75a67735872952`，恢复前后的 super 为 `e567c3bb12cb81515cc17bc5d5957daef2ca9ac43c42c02a5d6fea5883e0b3ee`。硬件与恢复条件见[实机准入](#恢复与实机准入)，未决项见[回移清单](backports.md)。

## aac5cf9557 历史批次

**以下历史记录对应 `5.4.302-qgki-modular-aac5cf9557-6750-local`。** [修复温控通知](https://github.com/Piracola/Xiaomi-Civi-1S/commit/aac5cf9557958334a42cfe92d9b44ffc5b3f501ece0bfa200c33cbc53f151e86)之后在电脑上重新编译和装配。目标是 WCN6750 模块版。其余配置验证内置与独立模块的差异以及另一套无线驱动。[后续主线](runtime.md)已经修订关机、充电、触控和息屏显示。这批历史镜像未包含这些修复，不同批次或配置的模块不可混用。

[分批记录](assembly.csv)的前 22 行包含五轮各四个 CI 作业和两次独立本地构建。沿用 [5.4.302 qGKI](https://github.com/Piracola/android_kernel_xiaomi_sm8350/tree/3ef794938be970de06b7d8f80e2cc12df53c57fa) 基线。前两轮验证[模块目录](https://github.com/Piracola/Xiaomi-Civi-1S/actions/runs/51936209411)和[充电与存储](https://github.com/Piracola/Xiaomi-Civi-1S/actions/runs/51939362824)，后续三轮依次增加 [PMIC 温控检查](https://github.com/Piracola/Xiaomi-Civi-1S/actions/runs/51970308485)、[两种设备树合并方式](https://github.com/Piracola/Xiaomi-Civi-1S/actions/runs/51971121409)和[温控模块修复](https://github.com/Piracola/Xiaomi-Civi-1S/actions/runs/51972729431)。这三轮 12 个作业全部成功，已逐一核对报告压缩包摘要。各组检查 392 个原厂位置，覆盖其中 390 个，两种无线配置合计覆盖 392 个。后三轮的 `module_layout` 均为 `0xef2c4a24`，各组编译日志仍有两条 Binder 函数未使用的警告。CI 仅上传诊断文件。

## 启动时分别加载什么

[脚本适配](../tests/hyperos_init.py)在本地核对 6 份原厂脚本的摘要，并生成适配内容。CI 只对 WCN6750 的两套配置核对请求分组，不会读取原厂脚本。[模块目录验收](../tests/load_metadata.py)在导出后重读模块与依赖索引。[装载核对](loading.md)列出原厂请求和早期目录测量。

| WCN6750 | vendor 文件 | 明确列入批量请求 | 各自阶段请求 | 早期显示副本 | 恢复环境 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 模块版 | 106 | 101 | 4 | 1 | 6 |
| 内置版 | 101 | 97 | 4 | 0 | 6 |

`vendor` 的模块数等于批量请求、单独请求和早期副本之和。模块版在 `vendor_boot` 的早期目录和 `vendor` 的常规目录各放一份字节相同的 msm_drm。脚本从核过的清单生成明确的名称参数，避免依赖厂商 toolbox 的目录枚举顺序。cnss2 和 icnss2 留在 early-fs，sla 留在 post-fs-data，wlan 留在 boot。脚本发出请求的顺序不能证明并行服务、固件挂载或设备探测的完成顺序。

恢复脚本第 4 项改用 APR 实际依赖的 mmhardware_sysfs_dlkm，原厂缺失的 mmhardware_dlkm 与其功能是否相同仍未知。网络脚本保留原有属性条件。本版原厂和候选均缺少 rmnet_perf。原厂配置中有其他平台引用，不能从静态文件确定本机持久属性或实际选用的网络配置。普通 EXFAT 已内置，取消重复插入。保留原厂 SELinux 策略和留用脚本的属主、权限与文件标签。脚本实际执行域待实机确认。

## 主屏、充电和存储

保留原厂整个 DTBO，包括索引 8 的 K9E 覆盖树。只更新 vendor_boot 内 10 个基础树中的索引 7，并恢复其原厂启动参数。这样保留新版音频连接，也能保留主屏 60 和 120 Hz 原有的 93、93 个点亮命令包与 4、5 个退出低功耗包。四组命令字节摘要均与原厂相同。合并树共 3,730 个节点、1,602 个 phandle，与 CI 测试的全新版组合不同。真实引导程序选择、内存保留、局部高亮与色彩校准尚未验证。

[充电补丁](charger.md)覆盖电池认证的请求与错误路径。[温控检查](charger.md#温控通知与设备树顺序)覆盖 USB 电源更换、主屏状态、4 个 PMIC 温度报警源及两种设备树合并顺序。实际固件与服务回应、温控动作仍未测。[存储和统计配置](../patches/hyperos-io.patch)恢复原厂开启的写回限流、ZRAM 回写、任务延迟统计及网络连接计数匹配。原厂 init.target.rc 向 wbt_lat_usec 写入 75000，未启用限流实现时，[默认处理](https://github.com/Piracola/android_kernel_xiaomi_sm8350/blob/3ef794938be970de06b7d8f80e2cc12df53c57fa/block/blk-wbt.h#L108-L111)会返回错误。普通 [ZRAM 回写](https://docs.kernel.org/admin-guide/blockdev/zram.html)仍需用户空间设置后备设备。

小米相机脚本的 memory.cache 和 memory.zram_writeback_control 仍缺少对应实现。[小米公开代码的同名入口](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/0091b8a2fe6600c7056a0c7f93e1e45af7492c3e/mm/memcontrol.c#L5248-L5254)受 MIMISC_MC 控制，原厂这版内核没有启用它。MIGT 调度节点与部分内存回收扩展也有差异。原厂静态内核助手指向 /system/bin/micd。同版文件带有 micd_exec 标签和崩溃转储路径，系统策略含 kernel 到 micd 的转换。候选沿用基线的空路径。显式模块加载与固件 uevent 不走这一路径。在原始基线上，[空路径分支](https://github.com/Piracola/android_kernel_xiaomi_sm8350/blob/3ef794938be970de06b7d8f80e2cc12df53c57fa/kernel/umh.c#L422-L448)可能未执行命令就报告成功，[首次关机请求](https://github.com/Piracola/android_kernel_xiaomi_sm8350/blob/3ef794938be970de06b7d8f80e2cc12df53c57fa/kernel/reboot.c#L460-L475)因此可能跳过强制处理。主线的[关机补丁](../patches/forced-poweroff.patch)只在明确要求强制关机且空助手返回成功时进入已有的应急路径。崩溃转储仍需单独核实。

若触发[内核临界热保护](https://github.com/Piracola/android_kernel_xiaomi_sm8350/blob/3ef794938be970de06b7d8f80e2cc12df53c57fa/drivers/thermal/thermal_core.c#L472-L544)，会先安排延时 10 秒的备用工作，再发起正常关机。备用工作直接调用 `kernel_power_off()`，若返回再尝试紧急重启。两版合并树都声明 PSCI 1.0 和 SMC，未见 `qcom,pshold`。若 [PSCI 回调](https://github.com/Piracola/android_kernel_xiaomi_sm8350/blob/3ef794938be970de06b7d8f80e2cc12df53c57fa/drivers/firmware/psci/psci.c#L283-L299)成功注册且未被替换，最终断电取决于固件。10 秒是调度延时，不能保证断电时限。仅凭文件不能确认恢复 micd 可改善关机，暂保留现有保护和配置。

## 本地镜像的验收范围

先用 [Android 14 mkbootimg](https://android.googlesource.com/platform/system/tools/mkbootimg/+/refs/tags/android-14.0.0_r1/) 解包和还原原厂镜像，确认被校验的原始区逐字节一致。装配后复核启动头、命令行、内核、启动盘、拼接设备树和模块清单。除长度变化外，原厂启动头保持一致。表中均为字节，末列包含对齐和校验数据。

| 分区 | 原厂数据区 | 本地数据区 | 分区大小 |
| --- | ---: | ---: | ---: |
| boot | 70,254,592 | 58,683,392 | 201,326,592 |
| vendor_boot | 6,098,944 | 5,304,320 | 100,663,296 |
| vendor | 1,679,269,888 | 1,679,269,888 | 1,723,322,368 |

两次独立导出的模块和索引逐字节相同。本批恢复模块子目录的 gzip 测量分别为 38,929 和 38,928 字节，复原两次归档时间可重现该差值。固定文件时间后两个压缩流逐字节相同。表中取完整启动盘装配后的实际长度。

第一次使用 erofs-utils 1.7.1 的 tar 输入方式重建 vendor 时，解码 libsn100u_fw.so 失败，已舍弃该版本。改用 [erofs-utils 1.8.10](https://github.com/erofs/erofs-utils/commit/51b5939b5f783221310d25146e6a2019ba8129b6) 和 LZ4HC，块长 4,096。本批用 1.8.10 的 fsck.erofs 全量解码。原厂 5,611 个路径变为 5,370 个，主要变化为用同批文件替换两套旧模块目录。对最终分区只读挂载，逐项比对内容、类型、属主、权限、秒级时间戳、链接和扩展属性，覆盖 5,370 份 SELinux 标签、272 个符号链接和 10 份文件能力属性。EROFS 文件系统占 1,647,112,192 字节。其后补 32,157,696 字节的零，全部纳入校验。校验树占 13,230,080 字节，纠错区占 13,385,728 字节，两者的偏移和长度均与原厂一致。

从最终 boot 提取的内核配置与本地构建文件逐字节相同。原厂 yupik 的设备和内核清单均指定等级 5。对照 [AOSP Android R 5.4 配置要求](https://android.googlesource.com/kernel/configs/+/refs/tags/android-14.0.0_r1/r/android-5.4/)，核对 247 项基础要求、13 项适用条件和正式版对 debugfs 的限制，均符合要求。把缺失的选项视作未启用后，最终内核与原厂仍有 204 项配置值不同，包括编译器版本、内置和模块选择、平台私有扩展。这组配置对比独立于下述系统检查。

## 原厂系统与候选内核的对照

从签名更新包还原系统分区，只读挂载，分别搭配原厂和重建的 vendor。使用 [Android 14 GSI 主机工具](https://ci.android.com/builds/submitted/17174556/aosp_arm64-userdebug/latest)中的 checkvintf 和 secilc。没有执行手机里的程序。本节是早期轮次的记录，f523b2c 这一批用同一工具重跑的结果见上表。

| 检查项 | 原厂 5.4.274 | 候选 5.4.302 |
| --- | --- | --- |
| 系统与厂商接口清单，含 boot 内的版本和配置 | COMPATIBLE | COMPATIBLE |
| 顶层与系统 AVB 签名链、分区哈希及校验树 | 通过 | 测试公钥下通过 |
| 6 个逻辑分区全量解码、纠错区重算 | 通过 | 通过，5 份未改动 |
| SELinux 额外严格编译 | 未通过，202 条诊断 | 未通过，同样的 202 条诊断 |

**接口兼容性**　按 [AOSP 的检查方法](https://android.googlesource.com/platform/build/+/refs/tags/android-14.0.0_r1/tools/releasetools/check_target_files_vintf.py)选择 zijin、yupik 和出厂 API 31。工具读取两个启动盘各自的内核版本和配置。设备清单中的硬件接口均在框架兼容性矩阵（FCM）等级 5 或更早的版本中声明。日志中的运行时内核等级字段为空。另以 5.4.0 作低版本对照，工具按预期拒绝。首次复验未映射 /apex，原厂检查报路径错误。补入原厂系统镜像中的 /apex 目录后重新验证。原厂与候选的 vendor 和 odm 均未发现 APEX 包。未模拟框架 APEX 激活、CTS、硬件探测或服务实际启动。

**策略限制**　原厂 ODM 预编译策略的三份摘要均与随包 system、system_ext、product 不符。[Android 启动流程](https://source.android.com/docs/security/features/selinux/build)在此情况下需重新编译。用 [Android 14 策略版本 30](https://android.googlesource.com/platform/system/sepolicy/+/refs/tags/android-14.0.0_r1/Android.bp)和厂商映射 30.0 做额外严格检查，保留 neverallow。两套 10 份 CIL 输入逐一相同，编译均退出 255。只统一挂载路径后，日志逐字相同。例如原厂的 vold 与 keystore 规则发生冲突。没有修改策略或放宽校验。这个检查比 [Android 14 init 的运行期编译](https://android.googlesource.com/platform/system/core/+/refs/tags/android-14.0.0_r1/init/selinux.cpp)更严格，不能凭它断言原厂无法启动，也不能拿旧 ODM 策略证明当前权限。106 份常规模块均保持 vendor_file 标签，实际加载域和拒绝日志仍待核查。

## 哪一项需要签名

[Android 验证启动](https://source.android.com/docs/security/features/verifiedboot/avb)通过顶层 vbmeta 认证 boot、vendor_boot 的哈希和 vendor 的校验树。三份内容改变后，必须让新清单和实际内容相符。原厂签名覆盖旧清单。本机原厂和候选内核都未要求为每个模块单独签名，保留版本、CFI、SELinux、dm-verity 和纠错校验。

本地使用临时生成的测试密钥签署独立的顶层清单，签后删除私钥。变更分区的清单标明测试来源。保留原厂 dtbo、odm、mi_ext 描述符和 vbmeta_system 的链式公钥、回滚位置 2。顶层和系统清单的校验标志均为 0。[AOSP avbtool](https://android.googlesource.com/platform/external/avb/+/refs/tags/android-14.0.0_r1/README.md)按各自的公钥核对两套顶层数据，另行重算双根纠错数据。用测试公钥检查原厂签名会失败，测试版中单独换回原厂 boot、vendor_boot 或 vendor 也会失败。

这只能说明文件内部匹配。[AOSP 的解锁状态定义](https://source.android.com/docs/security/features/verifiedboot/device-state)允许启动非厂商签名系统。当前设备状态、厂商实现、回滚索引和动态分区状态仍需现场核对，不能从历史解锁记录推断本次可以启动。

## 恢复与实机准入

用历史原厂 boot 中的 recovery 证书验证了[同版本完整更新包](stock-sources.md#完整更新包复核)。28 个分区的大小和哈希均符合签名清单。两套 AVB 验证都跟随 vbmeta_system，覆盖 11 份镜像，包括 2 份 vbmeta、3 份哈希分区和 6 份校验树分区。7 份不同的 EROFS 镜像全部通过 fsck.erofs 1.8.10 全量解码和纠错区逐字节复算。原厂文件和测试材料只保留在本地。

同版 OTA 清单声明快照支持，6 个逻辑分区的目标大小合计 7,158,583,296 字节。这个数字不能推断当前 super 的余量或快照状态。按 [Virtual A/B 的更新流程](https://source.android.com/docs/core/ota/virtual_ab)，旧槽和共享动态分区不能被当作两台独立系统。官方更新包也不含这台机器的现场备份和个人数据。

**更新未完成时禁止试验。** 原厂 care_map.pb 要求[系统更新验证程序](https://android.googlesource.com/platform/bootable/recovery/+/refs/tags/android-14.0.0_r1/update_verifier/update_verifier.cpp)读取 vendor 的前 409,978 个 4 KiB 块。旧批次 0433615840 的受校验数据区短 7,850 块。历史批次 `aac5cf9557` 的文件系统和全零尾区分别占 402,127、7,851 块。`13dbf9d` 从镜像读回 402,158 块文件系统，逐字节核对另有 7,820 块全零尾区。两批均有 409,978 个受校验数据块，覆盖原厂清单的读取范围。这只解决长度问题，不能证明能进行原厂 OTA、已有更新完成或快照合并安全。

**恢复脚本风险**　[同版本线刷包](stock-sources.md#同版本线刷包复核)可作为原厂镜像来源。包内 B 槽逻辑分区没有数据，不能据此保证切槽回退。只读核对 3 组批处理和 shell 脚本，未运行。三组均涉及双槽 boot、写入 super 和指定 A 槽。flash_all 和 flash_all_lock 还会擦写 userdata 和 metadata，后者还会请求重新上锁。名称含 except_storage 的脚本同样会改写启动和系统分区，不能保证数据可恢复。

**电脑回退演练**　用同版线刷包核过 6 个 UFS 逻辑单元的主备 GPT 与校验值。把 super 展开到临时普通文件，按分区表定位 vendor，仅在临时副本上替换 boot、vendor_boot、vendor、vbmeta。依次恢复四项后，boot、vendor_boot、dtbo、vbmeta、vbmeta_system 和整个 super 的 SHA-256 均与演练前相同。未使用的空间按零处理，未涉及用户数据。

用 [Android 14 libavb 1.2.0](https://android.googlesource.com/platform/external/avb/+/refs/tags/android-14.0.0_r1/libavb/avb_slot_verify.c) 在普通文件上执行 13 次槽位检查。分别指定原厂和测试公钥，按签名材料设置回滚下限，未允许校验错误。交叉使用公钥、提高回滚下限、混用启动文件或请求缺失的模拟槽均被拒绝。该测试不能推断手机实际信任的密钥、回滚值或槽位。

**仅查启动签名会漏项。** 刻意留下候选 vendor、恢复另外三项时，libavb 对两层清单和请求的三个启动分区仍返回成功，独立的 vendor 内容摘要立即报错。另用 veritysetup 对 7 份镜像逐块验证，均与各自的校验树相符。新旧 vendor 交叉使用校验树两次均失败，改动补零区最后一个字节也被定位到最后一个数据块。恢复后必须复核动态分区内容。

**分段写回（2026-12-31 主机端核对、模拟设备实测与真机同内容写回）**　原厂 `boot.img`、备份的 `boot_a.img` 与候选 `boot.img` 的 ramdisk 里，`system/bin/fastbootd` 是同一个文件（303,208 字节，摘要 `a6829497…`）。它的动态依赖里没有 `libsnapshot.so`，与稀疏相关的未定义符号只有 `libsparse.so` 的 `sparse_file_import_buf` 和 `sparse_file_callback`；二进制里带有 `system/core/fs_mgr/libsnapshot/snapshot.cpp` 等路径字符串，说明 libsnapshot 的代码是静态链接进去的。上游 AOSP 14 的 `fastboot/device/flashing.cpp` 里，`FlashBlockDevice` 对每个下载缓冲区先看稀疏头，再用这两个函数按块偏移写入，空洞只移动文件指针；厂商是否改动过这段代码、设备内部是否按这条路径处理，没有设备侧证据；19:13 的真机写回只说明设备接受了 7 轮分块并全部返回 OKAY（见[vendor_a 同内容写回](#vendor_a-同内容写回2026-12-31-1913)）。同版线刷包的 `flash_all.sh` 第 23 行用一条 `fastboot flash super` 写入 7,106,999,956 字节的稀疏 super，而 12-27 读到 bootloader 的单次传输上限是 768 MiB、fastbootd 是 256 MiB，所以官方线刷流程本身就要把一个镜像分多次传输。本机 fastboot 是 37.0.1-15733141，帮助里写明可以把镜像拆成不超过指定大小的稀疏文件，上游源码对超出上限的镜像会重新封装并拆成多轮 `download` 与 `flash`（`resparse_file`、`flash_partition_files`）。用本机 fastboot 对一个本地模拟设备（TCP 回环，按上游 TCP 传输封装应答 `max-download-size: 0x10000000`、`is-userspace: yes`、`is-logical:vendor_a: yes`，默认场景下对 `resize-logical-partition` 与 `flash` 回 `OKAY`，未接真机）实测：原厂 `vendor.img` 先收到一条 `resize-logical-partition:vendor_a:1723322368`，再被拆成 7 轮 `download` 与 `flash`；每块都是总块数 420,733、块长 4096 的稀疏文件，第 1 块从偏移 0 开始，从第 2 块起开头的空洞跳过已写部分，末块没有尾部空洞，全零块以填充块表示；本次最大一轮 268,431,480 字节（上限 256 MiB）；按块偏移拼回后与原镜像逐字节相同。7 这个轮数只对本机 fastboot 37.0.1、256 MiB 上限和这份镜像成立。这是主机端行为，模拟端的全部 `getvar` 应答以及 `OKAY` 和 `FAIL` 都是脚本设定的，不是真机应答；设备端如何处理见[vendor_a 同内容写回](#vendor_a-同内容写回2026-12-31-1913)。同一配置（256 MiB、逻辑分区）下另外两种情况也实测过：`resize-logical-partition` 被拒时工具在这一步就报错退出（此前只有 `getvar` 读取），没有发出任何 `download` 或 `flash`；第 3 次 `flash` 回 `FAIL` 时工具立即停止，含失败那一轮在内已下载的 3 轮数据无法撤回，第 4 轮没有发送。候选 `vendor.img` 在同一配置下同样拆成 7 轮，拼回后与候选镜像逐字节相同。另按 bootloader 的读数（`is-userspace: no`、上限 768 MiB、`partition-size:boot_a: 0xC000000`）模拟了一次物理分区：原厂 `boot.img`（201,326,592 字节，未超上限）以单轮原始数据发送，不发 `resize-logical-partition`；更大的物理分区镜像或更小的上限会怎样，本次没有测（线刷包的 7.1 GB super 就要分多次传输）。这次模拟第一次把分区大小答成十进制，工具按十六进制解析后报 `unable to resparse for transfer`，是模拟端的错误，改正后通过。12-31 真机刷 `boot_a` 的日志也是单轮完成，日志没有记录当时是否在 fastbootd。`boot.img` 与 `vendor_boot.img` 末尾有 AVB footer，footer 指向 `original_image_size` 处的内嵌 vbmeta；原厂和候选的四份内嵌 vbmeta 都没有签名（`Algorithm: NONE`），只带针对自身载荷的哈希描述符，`avbtool verify_image` 通过只说明它与载荷自洽，不代表厂商签名或真机信任，启动链的签名在顶层 vbmeta。镜像大小与分区相同，主机端发送的字节与镜像一致，没有搬动 footer；设备端没有回读。证据在本地 `segmented-write/`（`mock-flash*.json`、`static-check.md`）和 `device-backup-20261231/flash-stock-boot-a.log`。备份里有整块 `super`（9,126,805,504 字节，摘要 `560eaa0e…`，设备端核对一致），从中抽出的 `vendor_a` 与原厂 `vendor.img` 摘要相同。获准后的最小验证已在 12-31 19:13 完成（见[vendor_a 同内容写回](#vendor_a-同内容写回2026-12-31-1913)）：在 fastbootd 里用原厂 `vendor.img`（`3c50559b…`，与从备份 `super` 中抽出的 `vendor_a` 相同）执行 `fastboot flash vendor_a`，不改分块大小、不加 `--force`；工具先发 `resize-logical-partition:vendor_a:1723322368`，设备返回 OKAY，再拆成 7 轮，与主机端模拟一致。判据是多轮都完成且设备能正常启动，两条都满足。写入前先在 fastbootd 复核当前状态：单次传输上限仍是 256 MiB、`vendor_a` 仍是逻辑分区且大小仍是 `0x66B7D000`、更新状态为 none、当前槽仍是 a（这些读数已在 12-31 18:35 复核，与 12-27 一致）。写完并能启动不等于逐字节一致（设备不支持 `fastboot fetch`，当前没有 root，无法无写入回读）。这次写入没有失败。脚本的规则是任一主机报错或任一分块失败即停止，不重试、不切槽、不换镜像；中途失败时可能只写了部分 `vendor_a`。整块 `super` 重写仍未验证；从部分写入状态重写 `vendor_a` 能否恢复到完整状态也未验证（本次是从原厂状态用同摘要镜像写回并启动）。刷候选时的写入仍需单独授权。

**先决条件**　2026-12-27 的往返核对确认：fastboot 与 fastbootd 可以进入并返回；更新状态在三处读数均为 none；B 槽被 bootloader 报为 unbootable；fastbootd 打不开 `vendor_b`；fastbootd 单次传输上限 256 MiB，bootloader 为 768 MiB，而 `vendor_a` 分区为 1,723,322,368 字节，设备端的分段写回已在 12-31 19:13 用原厂镜像实测：7 轮写入均成功并正常启动，未做内容级回读（见[vendor_a 同内容写回](#vendor_a-同内容写回2026-12-31-1913)）。2026-12-31 的[只读复核](#现场只读复核2026-12-31)确认实时版本、活动槽、验证启动状态和分区映射；随后的[root 复测与备份](#实机备份与状态复测2026-12-31)确认更新状态仍为 none，并保存了除 `userdata` 外的 109 个分区（13.33 GiB）。设备没有独立 recovery 分区，不能依赖切槽回退。仍未核对的是硬件回滚下限、设备是否接受测试顶层公钥与清单、启动链损坏后的恢复与写回、备份的写回与恢复流程和 5.4.302 的实机行为；fastbootd 的读数已在 12-31 18:35 重新取得，对应字段与 12-27 相同，见[fastbootd 只读复核](#fastbootd-只读复核2026-12-31-1835)；本机 fastboot 拒绝 `reboot fastbootd`，12-27 与 12-31 的响应 `Rebooting into fastboot` 都与 `fastboot reboot fastboot` 相符。机主已把恢复目标定为原厂，并在 2026-12-31 授权刷入已核验的原厂 `boot_a`：设备现在运行原厂内核，当前启动没有 root，详见[刷入原厂 boot_a](#刷入原厂-boot_a2026-12-31)。同版原厂材料都在本地，`backup/civi boot.img`、`backup/vendor_boot_a.img` 与已核验的原厂镜像摘要相同；原厂包不含用户数据；本次备份不含 `userdata`（照片、聊天记录、应用等用户内容），但包含设备标识与密钥类分区（`persist`、`modemst1`、`modemst2`、`frp`、`keystore` 等），应按敏感数据处理。试验前应备份需要保留的内容。尚未确认能在不写入分区的条件下试跑整套候选。写入、切槽和再次刷写仍需单独授权。

**首次验证**　获准且具备回退条件后，先凭实际内核版本和日志确认运行批次，再核对存储和挂载、主屏选型、触控、充电温控、无线及休眠，之后按[硬件验收表](compatibility.md#按硬件复核)逐项检查，记录提交、配置、触发动作和原始错误。遇到存储错误、黑屏、高亮不退出、保护状态不可读、温度或电量异常、重启循环，应停止试验，按已验证的恢复路径恢复成套匹配的版本，再复查启动、存储和基本功能。

### fastbootd 只读复核（2026-12-31 18:35）

机主授权后，用本地未跟踪目录 `artifacts/zijin-integration/device-steps/` 里的实机步骤脚本 `device_steps.py` 的 `step1 --already-in-fastboot`（设备当时已在 bootloader）完成：手机依次经过 bootloader、fastbootd 再回到 Android，没有写入任何分区。日志在本地未跟踪目录 `artifacts/zijin-integration/device-steps/step1-20261231-183517.log`，含设备标识，不提交。

| 模式 | 读数 |
| --- | --- |
| bootloader | `current-slot: a`、`max-download-size: 805306368`、`partition-size:boot_a: 0xC000000`、`partition-size:vendor_boot_a: 0x6000000`、`partition-size:vbmeta_a: 0x20000`、`slot-successful:a: yes`、`slot-unbootable:a: no`、`slot-successful:b: yes`、`slot-unbootable:b: yes`、`slot-retry-count:a: 6`、`slot-retry-count:b: 6`、`unlocked: yes`、`secure: yes`、`product: zijin`、`battery-soc-ok: yes`、`snapshot-update-status: none`、`is-userspace: no`、`anti: 1`、`parallel-download-flash: yes` |
| fastbootd | `is-userspace: yes`、`current-slot: a`、`max-download-size: 0x10000000`、`snapshot-update-status: none`、`is-logical:vendor_a: yes`、`partition-size:vendor_a: 0x66B7D000`、`has-slot:vendor_a: no`、`partition-type:vendor_a: raw` |
| 回到 Android | 52 秒后 `sys.boot_completed=1`；`uname -r` 为 `5.4.274-qgki-g07a0d7446d58`；`ro.build.version.incremental=V816.0.12.0.ULPCNXM`；槽 `_a`；`ro.boot.verifiedbootstate=orange`、`ro.boot.flash.locked=0`、`ro.boot.vbmeta.device_state=unlocked`；`/vendor` 以 erofs 只读挂载在 `/dev/block/dm-11` |

上表 fastbootd 的 8 项里，7 项与 2026-12-27 的记录相同；`has-slot:vendor_a: no` 是本次新增的读数（12-27 只记了不带槽后缀的 `has-slot:vendor: yes`）；12-27 的其余读数（含 `vendor_b` 是否可打开）本次没有重读。从 bootloader 进 fastbootd 用 `fastboot reboot fastboot`，响应 `Rebooting into fastboot`，14 秒后可用。设备 `anti: 1` 是防回滚版本，与同版线刷包 `images/anti_version.txt` 的 `1` 一致，它不等同于 AVB 回滚索引；原厂与候选顶层 vbmeta 的回滚索引都是 0、位置 0，链分区 `vbmeta_system` 的位置都是 2，候选相对原厂没有降低。设备端各回滚位置实际存储的 AVB 回滚下限仍然没有读到。

### vendor_a 同内容写回（2026-12-31 19:13）

机主授权后，用本地未跟踪目录 `artifacts/zijin-integration/device-steps/` 里的实机步骤脚本 `device_steps.py step2 --yes --already-in-fastboot`（设备当时已在 bootloader）把原厂 `vendor.img`（1,723,322,368 字节，摘要 `3c50559b…`，与从备份 `super` 抽出的 `vendor_a` 相同）写入 `vendor_a`。日志在本地未跟踪目录 `artifacts/zijin-integration/device-steps/step2-20261231-191316.log`，含设备标识，不提交。

| 步骤 | 结果 |
| --- | --- |
| 写入前 | bootloader 与 fastbootd 的断言全部通过，重读的字段与 18:35 相同；`slot-successful:a` 为 yes |
| `resize-logical-partition:vendor_a:1723322368` | 设备返回 OKAY（0.005 秒） |
| 7 轮 `download` 与 `flash` | 每轮 `Sending sparse 'vendor_a' i/7` 与 `Writing 'vendor_a'` 都是 OKAY；前 6 轮各 262,140 KB、第 7 轮 93,064 KB，前 6 轮每轮传输约 7 秒、写入约 0.55 秒；第 7 轮约 2.5 秒、0.3 秒；合计 49.1 秒 |
| 写入后 | `partition-size:vendor_a` 仍是 `0x66B7D000`；`slot-successful:a` 写入前后均为 yes |
| 重启 | 49 秒后回到 Android；`uname -r` 为 `5.4.274-qgki-g07a0d7446d58`；`V816.0.12.0.ULPCNXM`；槽 `_a`；orange、unlocked；`/vendor` 以 erofs 只读挂载在 `/dev/block/dm-11` |

19:12 的一次尝试在检查设备时停下（adb 与 fastboot 都看不到设备），没有写入任何分区；随后机主把手机手动进入 fastboot，19:13 重新执行。工具输出里的 `Invalid sparse file format at header magic` 是 libsparse 把原始镜像当作稀疏文件导入时的提示，模拟实测里同样出现，不是报错。

这台设备能按 256 MiB 的单次传输上限把 1.72 GB 的逻辑分区镜像分 7 轮写完，轮数与工具显示的每轮大小和主机端模拟一致。写完并能启动不等于逐字节一致：设备不支持 `fastboot fetch`，当前没有 root，没有做内容级复核；`resize-logical-partition` 是否改动了 super 的 LP 元数据，只核对了分区大小未变。

### 现场只读复核（2026-12-31）

机主连接设备后用 `adb shell` 只读命令复核，未写入、未重启、未切槽，也未读取任何分区内容。期间曾两次尝试 `update_engine_client --merge`（证据目录保存了后一次的输出），它不是只读查询，两次 binder 调用都被 SELinux 拒绝（avc 记录已保存），没有生效，也不能据此判断合并状态。原始输出和摘要保存在本地 `artifacts/zijin-integration/device-20261231`。2026-12-27 的记录已包含 bootloader、fastbootd 和 root 回读，下表只写本次能复测的项及其与旧记录的关系。本小节只覆盖普通 ADB 命令，随后的 root 备份与状态复测见[下一小节](#实机备份与状态复测2026-12-31)。

| 项目 | 本次结果 | 与 2026-12-27 记录的关系 |
| --- | --- | --- |
| 系统 | `ro.build.version.incremental=V816.0.12.0.ULPCNXM`，Android 14，构建日期 2025-02-12 | 一致 |
| 运行内核 | `uname -r` 与 `/proc/version` 均为 `5.4.274-qgki-g07a0d7446d58` | 一致；仍不是候选的 5.4.302 |
| 验证启动 | `ro.boot.vbmeta.device_state=unlocked`、`ro.boot.flash.locked=0`、`ro.boot.verifiedbootstate=orange`、`ro.boot.veritymode=enforcing`、`ro.boot.avb_version=1.1`、`ro.boot.vbmeta.avb_version=1.0` | 一致 |
| 验证清单链 | `ro.boot.vbmeta.size=7808`，摘要 `8933fe14…7f66`。用本地原厂 `vbmeta.img` 的 4800 字节（头 256、认证 320、辅助 4224）接 `vbmeta_system.img` 的 3008 字节（头 256、认证 320、辅助 2432）重算，摘要与设备值相同 | 与旧记录的 7,808 字节链式长度一致；这组验证清单的有效内容与官方包一致，分区尾部为零填充 |
| 槽位与分区 | `ro.boot.slot_suffix=_a`；`/dev/block/bootdevice/by-name` 110 项，`/dev/block/by-name` 116 项（多出 `sda`–`sdf` 六项），两者都是 26 个 `_a`、26 个 `_b`，都没有 recovery 分区；`/dev/block/mapper` 有 `odm_a-cow`（dm-6）、`product_a-cow`（dm-7） | 旧记录里两块 COW 区在两张逻辑分区表中，6 个逻辑分区为线性映射，更新状态为 none；B 槽同时报告 successful 与 unbootable，未实际启动。本次普通 shell 无法复测（`snapshotctl` 不可访问，`update_engine_client` 的 binder 调用被 SELinux 拒绝）；root 复测见[下一小节](#实机备份与状态复测2026-12-31) |
| 模块与无线 | `/proc/modules` 109 条；`/vendor/lib/modules` 116 项（111 个 `.ko`、4 份索引和 `5.4-gki` 目录），含 `qca_cld3_qca6750.ko`、`qca_cld3_wlan.ko`（WCN6750）；模块文件、`/proc/kallsyms`、`/proc/cmdline`、`/metadata` 对 shell 不可读 | 旧记录已用 root 回读核对 111 个 vendor 模块摘要和 109 个已加载名称，本次未复测 |
| root 相关（刷写前） | 已安装 `me.bmax.apatch`（最近更新 2026-12-26 23:57）和 `org.lsposed.manager`（2026-05-19）；`/system/bin/su` 存在，324,472 字节 | 旧记录里回到 Android 后 root 可用；刷写前 boot_a 与 boot_b 都不同于同版原厂包，boot_a 与 12-24 的 APatch 备份只在 0x3113000–0x316D000 范围内不同（135,596 个字节，9,029 段），原因未定；03:27 刷入原厂 `boot_a` 后当前启动没有 root（`su` 不存在），两个应用仍在已安装列表里，见[刷入原厂 boot_a](#刷入原厂-boot_a2026-12-31) |
| 运行时间 | `/proc/uptime` 约 2.3 天，`ro.boot.bootreason=reboot` | 12-27 的首轮观察已记录同一对 COW 映射；本次启动仍存在 COW 映射，root 复测的合并状态为 none |

本小节之后，root 备份与状态复测再次确认了更新状态、分区布局和 super 布局未覆盖的扇区合计，并首次保存了 `boot_a` 等分区的完整原始镜像。仍未核对的是：

- 硬件中 AVB 各位置的回滚下限，以及设备是否接受测试顶层公钥与清单。
- 启动链损坏后能否再次进入 fastboot 或 fastbootd，能否写回 boot、vendor_boot、vendor、vbmeta 四项。
- 5.4.302 在设备上的启动与驱动行为。12-24 的 `fastboot boot` 返回 OKAY，但恢复连接后仍是 5.4.274，无法判断它是否短暂运行过。
- 备份的写回与恢复流程：本次只读取，没有验证把备份写回设备。
- 12-31 的 bootloader 环节读到 38 个变量（`current-slot=a`、A 槽 successful 且可启动、B 槽 successful 且 unbootable、两边重试计数 6、`snapshot-update-status=none`、已解锁、`max-download-size=805306368`），03:19–03:22 手机手动进入 fastboot 后又用 `getvar all` 读到全部变量（`fastboot/getvar-all-0319.txt`）；fastbootd 环节没有进入；fastbootd 的逻辑分区大小和传输上限当天 18:35 另行取得（见[fastbootd 只读复核](#fastbootd-只读复核2026-12-31-1835)），`vendor_b` 是否可打开本次没有复查，最近一次读数来自 12-27。
- 刷写后只读到 `slot-successful:a=no`；重启进入系统后当时没有再读 bootloader 变量。18:35 的 `getvar all` 读到 `slot-successful:a=yes`、`slot-unbootable:a=no`、`slot-successful:b=yes`、`slot-unbootable:b=yes`、两边重试计数 6，A 槽已恢复 successful。

本节规则不变：更新未完成时禁止试验。12-27 的三处读数都是 none，2026-12-31 用 root 的 `snapshotctl dump` 重新读到 none；bootloader 与 fastbootd 的读数在 12-31 18:35 复读过，两处 `snapshot-update-status` 都是 none；每次写入前仍要再读一次确认。读取分区内容或导出当前 boot 需要 root，设备不支持 `fastboot fetch`；机主已授权一次 root 只读备份，后续再次读取或导出仍需单独授权。

### 实机备份与状态复测（2026-12-31）

机主授权后，用手机当时的 root（APatch）只读读取，没有写入手机。原始输出、清单和摘要保存在本地 `artifacts/zijin-integration/device-backup-20261231`。

**备份方法**　`adb exec-out su -c "stty raw -echo 2>/dev/null; dd if=/dev/block/bootdevice/by-name/<分区> bs=4M status=none"` 流式写入 `partitions/<分区>.img`，每个分区再用手机端 `cat <分区> | sha256sum` 独立计算摘要并与传输摘要比较。第一次试读发现伪终端把换行改成回车换行并混入 dd 的统计输出；改用 `stty raw` 与 `status=none` 后，`vbmeta_a` 的摘要与按官方镜像补零算出的值一致，此后全部按此方式读取。

**范围与结果**　除 `userdata`（用户内容所在分区，备份时读取到约 224.65 GiB，未单独留档）外的 109 个 by-name 分区、13.33 GiB，传输摘要与设备端摘要全部一致。官方包的 28 个名称里，6 个逻辑分区在 `super` 内不单列，其余 22 个各占 A、B 两个条目，共 44 个 by-name 槽位；除此之外的 65 个分区（`persist`、`cust`、`fsg`、`modemst1`、`modemst2`、`devinfo`、`keystore`、`secdata`、`frp`、`metadata` 和动态分区容器 `super` 等）已全部备份。

| 分区 | 备份摘要 | 与原厂或旧备份的关系 |
| --- | --- | --- |
| `boot_a`（刷写前） | `b3a61ca7…` | 不同于原厂 boot，也不同于 12-24 的 APatch 备份；与后者只在 0x3113000–0x316D000 范围内不同（135,596 个字节，9,029 段） |
| `boot_b` | `73afb212…` | 不同于原厂 boot |
| `vendor_boot_a`、`vendor_boot_b` | `d827e55d…` | 与已核验的原厂 `vendor_boot.img` 相同 |
| `dtbo_a`、`dtbo_b` | `bb755198…` | 内容等于原厂 `dtbo.img` 加零填充 |
| `vbmeta_a`、`vbmeta_b` | `a9d2a58c…` | 内容等于原厂 `vbmeta.img` 加零填充 |
| `vbmeta_system_a`、`vbmeta_system_b` | `8da7572c…` | 内容等于原厂 `vbmeta_system.img` 加零填充 |
| `super` | `560eaa0e…` | 按 `lpdump` 区段抽出的 `vendor_a` 与本地原厂 `vendor.img` 摘要相同（`3c50559b…`，方法见 `status/vendor-a-from-super.txt`） |

**状态复测（root 只读）**

- `snapshotctl dump`：`Update state: none`，当前槽 `_a`，没有回滚或前向合并标记；`/metadata/ota/snapshots` 为空。
- `lpdump`：元数据槽 0 与槽 1 的区段布局相同（名称只差 `_a`、`_b`），槽 2 未取得输出；两块 COW 区在布局内，`odm_a` 的映射为线性；super 布局未覆盖的扇区合计 2,195,456 字节：开头连续 1,048,576 字节是 LP 元数据保留区（偏移 4096 处有几何魔数），其余 7 处对齐空隙合计 1,146,880 字节、单处最大 368,640 字节，末尾没有空隙；在不动现有分区和 COW 区的当前布局下，未覆盖空间只有这些零散空隙（单处最大 368,640 字节，都小于 512 KiB 的对齐单位），按当前对齐设置不能直接分配给新区段。6 个 A 槽逻辑分区占 7,158,583,296 字节，两块 COW 区占 1,966,026,752 字节。这个合计由区段与 super 大小算出，12-27 的 lpdump 已可得到。
- `/proc/cmdline`：`androidboot.slot_suffix=_a`、`androidboot.dtbo_idx=8`、`androidboot.dtb_idx=7`、`msm_drm.dsi_display0=qcom,mdss_dsi_k9e_42_02_0a_dsc_cmd`（启动参数里的面板名，不是本次探测结果）、`androidboot.vbmeta.digest=8933fe14…7f66`。
- `dmctl` 只能查到 `odm_a` 的线性表，其余映射查询被拒绝；结论以 `snapshotctl` 为准。

**bootloader 与 fastbootd 复测**　03:08 在 bootloader 模式读到 38 个变量（`fastboot/README.md`）；进入 fastbootd 失败，本机 fastboot 拒绝 `reboot fastbootd`，第二批变量实际是在 bootloader 下读的，已改名为 `bootloader-second-pass.json`。随后 `fastboot reboot` 让手机进入 recovery（adb 显示 `unauthorized`），原因未确认；机主从 recovery 重启后手机卡在第一屏，原因同样未确认。机主手动进入 fastboot 后，03:19–03:22 用 `getvar all` 读到全部变量。当天 03:08–03:22 没有取得 fastbootd 读数；18:35 另行取得，见[fastbootd 只读复核](#fastbootd-只读复核2026-12-31-1835)。

**限制**　这是原始分区转储，写回流程没有验证；不含 `userdata`，不能恢复用户内容；包含设备标识与密钥类分区，只保存在本地未跟踪目录，按敏感数据处理，不要外传。备份中的 `boot_a` 是刷写前的状态。

### 刷入原厂 boot_a（2026-12-31）

机主在手机卡第一屏后授权刷入原厂 `boot_a`。执行的命令只指向这一个分区，没有切槽；刷写后没有逐分区比对。

- 镜像：`backup/civi boot.img`，201,326,592 字节，SHA-256 `f255135d…73c2`。刷前复核：按设备 vbmeta 的 boot 描述符（盐 `09f3c775…`、长度 70,254,592 字节）计算的摘要与描述符里的 `43b4563e…` 相同。
- 命令：`fastboot flash boot_a`，返回 `Sending 'boot_a' (196608 KB) OKAY` 与 `Writing 'boot_a' OKAY`。
- 刷后 `slot-successful:a` 的读数为 `no`（原因未单独确认），`fastboot reboot` 后约 60 秒轮询到设备已进入系统；重启后当时没有再读 bootloader 变量（18:35 的读数见[fastbootd 只读复核](#fastbootd-只读复核2026-12-31-1835)）。
- 开机后：V816.0.12.0.ULPCNXM、`5.4.274-qgki-g07a0d7446d58`、槽 `_a`、`sys.boot_completed=1`；当前启动没有 root（`su` 不存在），`me.bmax.apatch` 与 `org.lsposed.manager` 仍在已安装列表里（`post-flash-state.txt`）。
- 刷写前的 `boot_a` 逐字节备份（`b3a61ca7…`）仍在备份目录；12-24 的 APatch 镜像已按机主要求删除（移入回收站）。机主把 `apatch_patched_11313_0.14.0_abkw.img`（已从 `I:\下载` 移到项目根目录，SHA-256 `b3a61ca7…`）指定为以后恢复 root 时要刷的镜像，具体刷写仍需单独授权：它与刷写前设备上的 `boot_a` 备份和 12-26 的 `apatch_patched_11313_0.14.0_vual.img` 逐字节相同；按记录（02:23 备份后到 03:27 刷写前没有对 `boot_a` 的写入记录）它应为卡第一屏时手机里的那一版。
- 卡第一屏的原因没有确认；刷入原厂 boot 后能正常开机，只能说明原厂 boot 可用，不能证明 APatch 镜像本身损坏。

日志在 `artifacts/zijin-integration/device-backup-20261231/flash-stock-boot-a.log`；刷前摘要复核在 `avb-boot-descriptor-check.txt`，开机后的状态在 `post-flash-state.txt`，镜像文件的删除与移动记录在 `image-file-actions.txt`，03:19 的第二次读取在 `fastboot/getvar-all-0319.txt`。recovery、`unauthorized` 与卡第一屏这几步只有文字记录，没有原始 `adb devices` 输出；`fastboot_recheck2.py` 备而未用。
