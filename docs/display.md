# Civi 1S 显示与屏下指纹

[面板与设备树](#面板身份与证据) · [高亮补偿](#k9e-局部高亮补偿) · [显示服务与温控](#显示服务与温控) · [息屏亮度](#息屏亮度边界) · [验收边界](#验收边界)

## 面板身份与证据

对照 [5.4.302 基线](https://github.com/Piracola/android_kernel_xiaomi_sm8350/tree/3ef794938be970de06b7d8f80e2cc12df53c57fa)双配置和[原厂 DTBO](https://github.com/mseoje05-cell/civi1s/blob/dec45d95f5ca563cc1614532ea6d150a5be75807/dtbo.img)。公开样本与 [HyperOS 0.12.0 分区摘要](stock-sources.md#集成复核)一致。原厂和新版的默认面板均为模拟屏，K9E 依赖启动参数选屏。

两边均为 `zijin based Qualcomm Technologies, Inc. SM7325`，兼容串为 `qcom,yupik-idp`、`qcom,yupik`、`qcom,idp`，`xiaomi,board-id` 为 `<12 0>`。按 `mi,panel-id=0x004B394500420200` 唯一定位 `qcom,mdss_dsi_k9e_42_02_0a_dsc_cmd`，面板名为 `xiaomi 42 02 0a cmd mode dsc dsi panel`。公开样本和编译产物分别落在 fragment 35 和 39，复核时应按标识定位。

两档均为 1080×2400，刷新率 60/120 Hz，普通背光范围 3–4095。两个 timing 节点各有 90 个属性，其中 88 项相同。正常显示和低功耗模式下的局部高亮开启、退出共十组命令模板逐字节一致。正常退出命令中的第二包 `51 00 00` 是可变亮度占位，`mi,local-hbm-off-to-normal-51-index` 为 1。两边均未给出开启时的 `mi,local-hbm-on-1000nit-51-index`。还核对了 ESD 读寄存器的两包前置命令、低功耗传输模式、单字节 0xFA 读取和预期值 0。

另将两种刷新率下的四组低功耗退出命令与[原厂模板摘要](../tests/panel.py)逐项比较。`OFF_TO_LLPM` 的最后一条 0x51 数据为 `00 14 01 55`，`OFF_TO_HLPM` 为 `00 F5 0F FF`。后半段分别恢复 341 和 4095。保留退出成功后的状态更新，不额外写第二遍。仍需实机验证面板是否接受整组命令。

[四种设备树组合](loading.md#设备树与启动限制)的点亮与退出低功耗序列有差异。原厂与新版的面板尺寸原始值分别为 683×1517 和 68×152。两者的 `mi,hbm-bl-max-level` 均为 2047，只有原厂另有 `mi,panel-hbm-backlight-threshold=2047`。[配套镜像](assembly.md#主屏充电和存储)保留原厂覆盖树。

## 面板状态与故障恢复

基线通过平台设备的 `fod_hbm`（0200）接收请求，在主 DSI 的帧提交前发送指令，提交后借 `fod_ui`（0400）发出就绪通知。[panel 补丁](../patches/panel.patch) 保留权限，核实面板初始化、ESD 恢复、命令表和可选寄存器位置。只有发送成功才更新高亮状态，等待 TX 完成和 VBlank 后重查请求，避免重复通知或在中途撤销后通知。真正关屏时清除该面板的状态。

按 [MiCode 的读取格式](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/0091b8a2fe6600c7056a0c7f93e1e45af7492c3e/techpack/display/msm/mi_disp/mi_dsi_display.c#L178-L207)，在 `/sys/class/mi_display/disp-DSI-0/` 补只读 `panel_info`，从绑定的设备树节点取名，K9E 对应 `panel_name=mdss_dsi_k9e_42_02_0a_dsc_cmd`。缺少有效来源时返回 `-ENODATA`。同目录的 `dynamic_fps` 从类设备关联的显示实例读取。注销前先撤销引用，再释放锁等待在途读取。初始化或发布失败时撤销已注册面板、命令缓冲和全局显示引用。

[panel-esd 补丁](../patches/panel-esd.patch)根据 [MiCode ESD 时序](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/0091b8a2fe6600c7056a0c7f93e1e45af7492c3e/techpack/display/msm/dsi/dsi_display.c#L916-L936)，在寄存器校验前解析并发送面板提供的 FF、6F 两包。任一发送失败时保留错误并进入恢复待处理状态，避免读取错误页面。根据 [正常退出流程](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/0091b8a2fe6600c7056a0c7f93e1e45af7492c3e/techpack/display/msm/mi_disp/mi_dsi_panel.c#L2679-L2695) 和 [0x51 编码](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/0091b8a2fe6600c7056a0c7f93e1e45af7492c3e/techpack/display/msm/mi_disp/mi_dsi_panel.c#L2404-L2434)，正常退出局部高亮时填入最近一次经过缩放的背光目标值，保留零亮度，上限取面板上限与 4095 中较小者。部分传输失败后把状态标为未确认，撤销请求仍需发送退出命令。目标树缺少 MiCode 的全局高亮状态和对应的特殊退出路径，未凭亮度阈值替代该状态。

按 [MiCode 低亮与高亮息屏退出分支](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/0091b8a2fe6600c7056a0c7f93e1e45af7492c3e/techpack/display/msm/mi_disp/mi_dsi_panel.c#L2904-L2912)，有 LLPM 指令时低亮息屏使用 LLPM 退出，高亮使用 HLPM。高亮期间已接受的息屏切换延后到成功退出时执行。若退出已成功而切换失败，下一帧只重试切换。同步电源请求失败则回滚面板请求，保留连接器原模式及 ESD 调度，下一帧先处理新请求或取消。高亮退出失败会撤销 UI 就绪状态，下次开启要重新等待传输与帧同步。K9E 的普通 NOLP 指令没有写 0x51，息屏指纹后唤醒的亮度恢复时机还需整机验证。

## K9E 局部高亮补偿

[panel-alpha 补丁](../patches/panel-alpha.patch) 依据 MiCode 的 [K9E 表选择](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/0091b8a2fe6600c7056a0c7f93e1e45af7492c3e/techpack/display/msm/mi_disp/mi_dsi_panel.c#L2293-L2297)、[正常显示](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/0091b8a2fe6600c7056a0c7f93e1e45af7492c3e/techpack/display/msm/mi_disp/mi_dsi_panel.c#L2756-L2796) 和 [息屏逻辑](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/0091b8a2fe6600c7056a0c7f93e1e45af7492c3e/techpack/display/msm/mi_disp/mi_dsi_panel.c#L2838-L2871) 更新 0x87。通常采用最近一次成功设置的非零背光值，息屏时另取该值与设备树对应档位中的较小值。低亮、高亮息屏的上限分别为 20、245。面板身份、DSC 标识或补偿参数不符会阻止该面板的高亮开启。

两档刷新率下，正常显示和息屏的 `87 0f ff` 分别在索引 5 和 10，D0 分别在索引 2 和 7（从 0 起算）。[panel-rgb 补丁](../patches/panel-rgb.patch)核对命令数量、F0 页、6F 偏移和原始包。只有既有的 1000 尼特白光请求会在发送副本中替换 D0 和 0x87 的数据，成功、失败或撤销都保留原模板及相邻的 `51 07 ff`。

[同版原厂 XBL](stock-sources.md#同版本线刷包复核)中的 `DisplayDxe`（SHA-256 `9e4de53f8a7adbff56a156a4ef9f5fdfa3cf4ecc818833918dc51adb7a03d58e`）先清零 20 字节，K9E 读取两组各 6 字节的 RGB 和另 2 字节，成功后才把整条记录写入共享内存（SMEM）第 499 项。可核对模块内偏移 `0xced4–0xcf20`、`0xf190–0xf4c4` 和 `0xd0d4–0xd114`。[原厂显示模块](stock-manifest.csv)的 `mi_dsi_panel_update_lhbm_param` 与[小米源码](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/0091b8a2fe6600c7056a0c7f93e1e45af7492c3e/techpack/display/msm/mi_disp/mi_dsi_panel.c#L1311-L1385)都将前 6 字节按原序填入 1000 尼特白光 D0 包的第 1–6 号位置。110 尼特另用一组参数。

按[共享内存对齐规则](https://github.com/Piracola/android_kernel_xiaomi_sm8350/blob/3ef794938be970de06b7d8f80e2cc12df53c57fa/drivers/soc/qcom/smem.c#L513-L706)，只接受 20 字节或含对齐填充的 24 字节，固定读取前 20 字节。要求 `mi,lhbm-update-flag` 存在、字节 14–19 全零，第一组 RGB 三个通道均为非零 12 位数。后两项是保守检查，未找到独立校验码，无法据此证明实际亮度。

只有初读返回 `-EPROBE_DEFER` 或 `-ETIMEDOUT` 时，驱动才在绑定阶段、取得面板锁前重试一次。缺项、长度或内容异常不重试。写 `fod_hbm` 开启时，校准不可用返回 `-ENODATA`，开启用的 0x51 索引不为 -1 返回 `-EINVAL`。这两种错误都不会留下待处理请求，普通显示和撤销仍可用。

构建时把 [固定版本的 MiCode 头文件](https://raw.githubusercontent.com/MiCode/Xiaomi_Kernel_OpenSource/0091b8a2fe6600c7056a0c7f93e1e45af7492c3e/techpack/display/msm/mi_disp/mi_disp_nvt_alpha_data.h) 下载至临时目录。补丁顺序以[对应版本的工作流](../.github/workflows/compat.yml)为准。将 `k9e_display.c`、`k9e_display.h`、`k9e_aod.c` 与校验过的 `k9e_uapi.h` 放入临时内核树的 `techpack/display/msm/mi_disp/`。编译前执行 `/usr/bin/python3 -B tests/panel_alpha.py --import kernel "$RUNNER_TEMP/mi_disp_nvt_alpha_data.h"`。导入时固定源文件 SHA-256 为 `e7e74f207871af35812a7b8dbcd6358da34a7675f7d46dc92ad89d5deeba0f8d`，仅提取 `aa_alpha_set_4b39` 的 4096 个 12 位值，保留许可与署名。按大端 16 位整数序列校验该表的 SHA-256 为 `c716fc3b59a4c1c8fc47ae6d7f5d43cd49caeb12910fd8fa75ead99d927aed44`。

## 显示服务与温控

从[目标版本](stock-sources.md)读到的 64 位 `displayfeature.default.so` 有 361,616 字节，SHA-256 为 `89be6d21dc90c522f6df6b67ffd4de7a5075224e169bff804521e17bf8362077`。它与[公开相邻版本](https://github.com/gm-stuffs/xiaomi_zijin_dump/blob/46e85ebfda2745999995caa6fbf67489b56eb6a3/vendor/lib64/hw/displayfeature.default.so)内容一致。`libsdmcore.so` 对照摘要为 `fa6f2db13123fe27031a573c6af98727a7de2e894f8112c362a7e3b00c187e42`。目标版本的 [libsdedrm.so](https://github.com/gm-stuffs/xiaomi_zijin_dump/blob/46e85ebfda2745999995caa6fbf67489b56eb6a3/vendor/lib64/libsdedrm.so) 也与公开样本逐字节相同，335,784 字节，SHA-256 为 `2939a1058a6d576d3409219cac9b1d8603a8c2b0f7a1d853124e6761c2ff0010`。文件偏移 81643 处含有 `mi_fod_sync_info` 字符串。`libsdmcore.so` 中还可见主屏类路径、`brightness_clone` 和 `max_brightness_clone`。

[启动脚本](https://github.com/gm-stuffs/xiaomi_zijin_dump/blob/46e85ebfda2745999995caa6fbf67489b56eb6a3/vendor/etc/init/hw/init.target.rc#L276-L295)处理主屏类设备属性。已逐字节核对目标版本的 [ueventd](https://github.com/gm-stuffs/xiaomi_zijin_dump/blob/46e85ebfda2745999995caa6fbf67489b56eb6a3/vendor/ueventd.rc#L33-L38)为 `mi_display` 子系统指定 `/dev/mi_display`，文件 SHA-256 为 `5e444d309ae4e78c4856e62384ce22bde35b68fc94f344ce2649285f54e3c972`。[温控配置](https://github.com/gm-stuffs/xiaomi_zijin_dump/blob/46e85ebfda2745999995caa6fbf67489b56eb6a3/vendor/etc/thermald-devices.conf#L20-L31)分别指定 `panel0-backlight` 与 `brightness0-clone`，核对过的目标文件 SHA-256 为 `f70b103c581b216fa333e06a8671ee924de4918390d4502050c307547a424b43`。这些文件给出所需路径，实际所有权、服务启动时机与 SELinux 访问仍待确认。工程没有调整系统权限规则。

检查显示服务的可执行调用点，`registerPollEvent` 以只读文件注册事件 5 再注册事件 2，第二次注册也会检查返回值。`PanelModeImpl::output` 使用非阻塞息屏亮度请求和通用特性请求。面板信息还会从主屏类设备读取，另有白点校准路径引用 DRM 目录下的 `disp_param`。这只反映二进制中存在的分支，不能判定本机必经每条路径。

### 显示服务接口

构建使用[小米同机型 UAPI](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/0091b8a2fe6600c7056a0c7f93e1e45af7492c3e/techpack/display/include/uapi/display/drm/mi_disp.h)，校验 SHA-256 `7f749b10afa61fd12f59f5591f59d8346efb0639a3cde460504c37141ef97e64`。[驱动](../drivers/zijin/k9e_display.c)只在主屏、K9E 补偿表和温控设备树参数相符时在 `mi_display` 类注册 `disp_feature`，由 Android 按上面的规则创建设备节点。预期路径为 `/dev/mi_display/disp_feature`。类设备目录为 `/sys/class/mi_display/disp-DSI-0/`。

| 显示请求 | 结构大小 | 处理范围 |
| --- | ---: | --- |
| 注册、取消事件 | 各 12 字节 | 每个打开文件有独立订阅与 256 条缓冲。可阻塞读取、非阻塞读取或轮询，溢出返回错误，旧句柄不能访问重绑的面板。 |
| 面板信息、白点 | 各 24 字节 | 兼容 32 位的 16 字节结构。白点来自启动参数 `msm_drm.oled_wp`，缺失返回 `-ENODATA`，不生成校准值。 |
| 查询帧率 | 12 字节 | 从绑定显示实例读取。 |
| VERSION、GET_BRIGHTNESS | 12、16 字节 | 返回小米接口版本、最后一次成功设置的正常背光和独立亮度副本。未初始化、背光缓存不一致、切换结果不确定或 ESD 恢复期间，亮度查询返回 `-EAGAIN`。读数不代表面板实测亮度。 |
| 设置、查询息屏亮度 | 各 12 字节 | 写入要求主屏低功耗会话和可写句柄。正常显示也可读 0，不能仅凭 0 判断已退出息屏。状态未确认时返回 `-EAGAIN`。 |
| 局部高亮 `0x400c440e` | 12 字节 | 仅允许可写句柄撤销主屏当前请求。目标 0 表示撤销，其他目标返回 `-EOPNOTSUPP`。 |
| 通用 SET_FEATURE `0xc0304401` | 48 字节 | 可写句柄支持[特性 12 的结束通知](#原厂指纹结束通知)。主动点亮返回 `-EOPNOTSUPP`，其他特性仍不支持。 |

事件格式参照[小米事件代码](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/0091b8a2fe6600c7056a0c7f93e1e45af7492c3e/techpack/display/msm/mi_disp/mi_disp_file.c)，每条 16 字节，按编号 0 至 5 分别表示电源、背光、指纹界面、息屏、帧率和亮度副本。背光值是驱动接受的值。亮度副本的范围为 0 至 4095，[独立的温控状态](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/0091b8a2fe6600c7056a0c7f93e1e45af7492c3e/techpack/display/msm/mi_disp/mi_cooling_device.c#L39-L59)变化后通知用户态读取 `cur_state`。普通背光上限仍由 SDE 处理。离线无法确认温控服务是否读取或执行降亮度。

[图标补丁](../patches/panel-icon.patch)被动读取合成端的 `mi_fod_sync_info`。只有帧有效、图标可见、局部高亮已有请求、白色模板传输及帧同步成功且未出现面板错误时，才会在状态变为就绪时报告 3，撤销时报告 0。参照[同机型图层同步](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/0091b8a2fe6600c7056a0c7f93e1e45af7492c3e/techpack/display/msm/mi_disp/mi_sde_connector.c#L514-L641)。图标本身不能点亮高亮区。没有生成指纹输入或认证结果。

[请求与帧配对](../patches/fod-session.patch)在 DRM 原子检查时记录请求编号，核对本次提交的 CRTC、发帧结果和当前主编码器。先确认发送完成，再等主编码器的 RDPTR 回调改变 `vsync_cnt`。中断缺失、切换主编码器、超时或按压已经撤销时不发布就绪。图层属性可能沿用上一帧的值，帧有效也不能证明合成服务重新写过图标属性。

### 原厂指纹结束通知

同版 [HyperOS](stock-sources.md) 的系统服务与显示模块给出了第二条撤销路径。以下偏移只适用于 V816.0.12.0.ULPCNXM。静态调用链不能证明实机选中了这条路径。

| 证据位置 | 核对结果 |
| --- | --- |
| system_ext 的 `miui-services.jar`，`FodFingerprintServiceStubImpl` | `getCmd4SurfaceFlinger` 把录入、认证、心率、锁屏检测的结束请求分别映射到 2、4、6、8。`notifySurfaceFlinger` 经事务 31111 依次写入状态和低亮标志。后者仅在调用包为系统界面且命令为 1 时置位 |
| `libmisurfaceflinger.so`，ARM64 虚拟地址 | `onTransact` 跳到 `0x34ed0` 读两个整数。虚表偏移 `0x80` 经动态重定位对应 `0x3b114`。当 `ro.vendor.display.platform_8250` 为默认的假值时，线程以读写方式打开显示节点，在 `0x5dd2c` 提交主屏特性 12、状态值和一字节低亮许可。另一分支走旧接口，未把两者混用 |
| 原厂 `msm_drm.ko`，相对 .text 的偏移 | 特性表第 12 项落在 `0x12f1f0`。`0x12f454` 至 `0x12f46c` 用上限 8 和掩码 `0x154` 选出四种结束值，`0x12f4cc` 请求退出。[公开定义](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/0091b8a2fe6600c7056a0c7f93e1e45af7492c3e/techpack/display/include/uapi/display/drm/mi_disp.h#L170-L198)及[旧退出逻辑](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/0091b8a2fe6600c7056a0c7f93e1e45af7492c3e/techpack/display/msm/mi_disp/mi_dsi_panel.c#L2928-L2942)只覆盖前三种结束值 |

同版 vendor 的 `ueventd.rc` 第 33 至 38 行指定显示设备目录，`vendor_file_contexts` 第 951 行标记 `vendor_displayfeature_device`。原厂 `vendor_sepolicy.cil` 第 9187、9808 行分别向指纹守护进程和 `surfaceflinger_30_0` 授予打开、读写和 ioctl 权限。系统映射 `30.0.cil` 第 1973 行包含 `surfaceflinger`。这些是静态策略条目，实际设备标签、加载策略和调用结果仍要实测。

对原厂 system、system_ext、product、mi_ext、odm、vendor 中共 281 份 `.prop`、`.sysprop` 和 `.rc` 常规文件，以及 boot 和 vendor_boot 的两个内存文件系统逐项搜索，均未发现 `ro.vendor.display.platform_8250`。还要读取运行时属性，才能判断本机走哪条显示接口。

[驱动](../drivers/zijin/k9e_display.c)只接收这四种撤销，许可字节可以省略，存在时必须为 0 或 1，不保留为后续点亮依据。原厂模块在 `0x122ec8` 和 `0x122f18` 先检查长度。零长度时忽略对应指针，不读取也不写入。开始状态、未知值及目标亮度均不能借此点亮。两次用户复制期间切换会话或注销句柄会取消此次操作。参数不含跨进程会话编号，进入驱动前已经延迟的撤销无法与当前会话区分。

`ro.vendor.mi_sf.global_fod_delay_ms` 只在指纹采集通知前延迟发送。两条事件循环在 `0x5d2f4`、`0x5d40c` 都可以无限等待，无法作为独立关断计时器。

[显示接口测试](../tests/display_feature.py)覆盖 4 个结束值、2 个请求标志和 4 种载荷组合，共 32 种有效组合。[面板测试](../tests/panel.py)覆盖没有下一帧时的退出和重复撤销。两组回调在主机 ASan、UBSan 联合检查和 QEMU ARM64 用户态的普通版、UBSan 版中均通过。主机 13 个故意改错的版本均被断言截获。ARM64 另测漏掉锁屏取消、跳过会话复核和放行非法许可值，三项均被对应断言截获。回调使用模拟依赖，未启动手机内核或驱动真实面板。

### 没有后续帧时的高亮退出

[配对抬手](../patches/fod-contact.patch)会立即阻止旧帧报就绪。点亮命令传输期间抬手、最后一帧后抬手，或通过 `fod_hbm`、专用请求 `0x400c440e`、特性 12 撤销时，只要驱动确认高亮仍开启，[退出补丁](../patches/fod-cancel.patch)就会为这次撤销排队。参考小米的[抬手工作线程](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/0091b8a2fe6600c7056a0c7f93e1e45af7492c3e/techpack/display/msm/mi_disp/mi_dsi_panel.c#L3296-L3353)和[退出分支](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/0091b8a2fe6600c7056a0c7f93e1e45af7492c3e/techpack/display/msm/mi_disp/mi_sde_connector.c#L261-L279)，后台只能发当前正常、低亮息屏或高亮息屏对应的原有退出序列。触控中断不写屏，后台不请求点亮、不生成帧或就绪事件。

两种撤销请求在复制用户参数前后核对会话，跨会话返回 `-ECANCELED`，旧句柄失效返回 `-ENODEV`。驱动记录撤销标记，由工作线程持面板锁复核，重复撤销不会延长原期限。调用成功只表示接受撤销，不改变实际接触状态，也不能证明面板已经退出高亮。

[工作线程](../drivers/zijin/k9e_display.c)从驱动撤销请求时起最多等待 250 毫秒，每隔 16 毫秒重查锁和在途传输。[发送前](../drivers/zijin/k9e_aod.c)核对[提交状态](https://github.com/Piracola/android_kernel_xiaomi_sm8350/blob/3ef794938be970de06b7d8f80e2cc12df53c57fa/techpack/display/msm/msm_atomic.c#L703-L731)、编码器、硬件归属、显示电源和请求编号。新会话、已完成的退出或关屏使旧任务失效。关机和[销毁编码器](https://github.com/Piracola/android_kernel_xiaomi_sm8350/blob/3ef794938be970de06b7d8f80e2cc12df53c57fa/drivers/gpu/drm/drm_mode_config.c#L434-L457)前先停止后台退出，解绑时排空任务。

冷启和关屏再启时，[面板点亮](https://github.com/Piracola/android_kernel_xiaomi_sm8350/blob/3ef794938be970de06b7d8f80e2cc12df53c57fa/techpack/display/msm/dsi/dsi_panel.c#L5071-L5082)只更新初始化标志，[连接器](https://github.com/Piracola/android_kernel_xiaomi_sm8350/blob/3ef794938be970de06b7d8f80e2cc12df53c57fa/techpack/display/msm/sde/sde_connector.c#L666-L674)也可能跳过重复的 ON 回调。K9E 单独记录 `prepare → enable → post_enable` 是否完整成功。仅在确认成功、连接器为 ON、尚未显式切换电源时，后台可将初始 OFF 缓存按正常显示处理，不改共享电源模式。真实关屏立即使记录失效。[同屏 60/120 Hz 切换](https://github.com/Piracola/android_kernel_xiaomi_sm8350/blob/3ef794938be970de06b7d8f80e2cc12df53c57fa/techpack/display/msm/dsi/dsi_display.c#L5209-L5215)有切换命令且执行成功时沿用原记录。接管启动画面、硬件交接、解绑或切换失败后，需等下次完整上电。

控制器[清空命令长度](https://github.com/Piracola/android_kernel_xiaomi_sm8350/blob/3ef794938be970de06b7d8f80e2cc12df53c57fa/techpack/display/msm/dsi/dsi_ctrl.c#L1633-L1649)时，DMA 可能[仍在等待](https://github.com/Piracola/android_kernel_xiaomi_sm8350/blob/3ef794938be970de06b7d8f80e2cc12df53c57fa/techpack/display/msm/dsi/dsi_ctrl.c#L1451-L1457)。后台在退出前后都检查批次、等待队列和完成中断。一次[等待超时且无中断](https://github.com/Piracola/android_kernel_xiaomi_sm8350/blob/3ef794938be970de06b7d8f80e2cc12df53c57fa/techpack/display/msm/dsi/dsi_ctrl.c#L398-L417)就暂停后台退出，直到下一次完整上电，后续成功中断不能覆盖该错误。底层仍可能继续发送同组余下的数据包，无法逐包确认面板是否生效。退出结果不确定时保留未确认状态，后台不重发。

[申请背光时钟](https://github.com/Piracola/android_kernel_xiaomi_sm8350/blob/3ef794938be970de06b7d8f80e2cc12df53c57fa/techpack/display/msm/dsi/dsi_display.c#L229-L248)前先清除旧亮度的有效标志，避免降亮失败后恢复旧高值。正常背光无法核实、息屏亮度已清零、电源状态冲突或面板恢复中，后台都不发送。被拦截或超时后，仍需后续正常提交或关屏才能恢复。250 毫秒只约束撤销后的发送前检查。没有撤销时不会启动倒计时，无法保证超时自动关断或亮斑消退时间。

同版 `msm_drm.ko` 的 `mi_disp_release`（.text + 0x122450）回收客户端和排队事件。注销事件也没有发送关闭命令。`mfp-daemon` 的两处 poll（0xd96c、0x11584）可无限等待，触控服务死亡分支只清引用。仅凭读者关闭或进程退出，无法证明高亮一定能在规定时间内关闭。主动点亮前还需确定时间上限和独立关断路径。

### 息屏亮度边界

[实现](../drivers/zijin/k9e_aod.c)参考[小米显示层](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/0091b8a2fe6600c7056a0c7f93e1e45af7492c3e/techpack/display/msm/mi_disp/mi_dsi_display.c#L400-L461)和[同面板的亮度写法](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/0091b8a2fe6600c7056a0c7f93e1e45af7492c3e/techpack/display/msm/mi_disp/mi_dsi_panel.c#L3848-L3894)。K9E 使用 0x51 后的两组大端数，前一组保留已接受的缩放背光，含零值。后一组按请求 0、1、2 分别取 0、4095、341。设置 0 仅更新亮度字段，屏幕电源切换仍由原流程负责。未完成初始化、帧切换中、面板处于错误恢复、局部高亮冲突、虚拟机占用或会话已变化时不得直接发送。

非阻塞请求只允许一个在途任务。从进入提交函数开始计时，访问锁或面板锁忙时直接返回 `-EBUSY`，不入队。工作线程遇到 DRM、虚拟机资源、显示或面板锁竞争时先释放已取得的锁，在 250 毫秒期限内隔 16 毫秒重查，不延长截止时间。安全会话、显示所有权、指纹高亮和 ESD 检查仍生效。发送前再核对期限和会话。已经尝试传输且结果不确定时不自动重发。

入队仅表示接受请求，后续失败写入限频日志，没有逐项异步回执。250 毫秒约束发送前的决策，安全会话检查、控制器锁和底层 DSI 传输仍可能等待，不能据此推断面板响应时间。两个时间参数均待实测。

[主机测试](../tests/display_feature.py)用模拟设备执行补丁后的回调，覆盖 ABI、读写错误、队列、模拟解绑后的旧句柄失效、温控通知、图标、白点、息屏会话与亮度边界。测试没有执行真实解绑和并发唤醒。需要实机另行核实 LP1 下普通短 0x51 背光写入是否干扰息屏亮度，以及取消、待机恢复和首次亮屏时序。

## 尚缺少的原厂接口

同版 `mfp-daemon` 在 `0xd688–0xd6a8` 向 `disp_feature` 提交[12 字节请求](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/7d08fb515ffb638ec39b317ff85ff2646520718c/techpack/display/include/uapi/display/drm/mi_disp.h#L151-L154)，依次为标志、屏幕编号和目标值。抬手分支 `0xe7a8–0xe7c4` 传 0。原厂 37 份叠加项中有 18 份设置 `mi,lhbm-fod-touch-mode-ctl-by-sf`，含 K9E 的 11 份均未设置，包括板号 12/0 的索引 8。[自动检查](../tests/panel_alpha.py)也核对该属性缺失。此时 `mi_sde_connector_fod_lhbm` 只把 1 当作候选开启值，还要核对触控来源或待处理请求。不能直接沿用[其他机型的目标枚举](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/7d08fb515ffb638ec39b317ff85ff2646520718c/techpack/display/msm/mi_disp/mi_dsi_panel.h#L111-L117)点亮。

已从原厂 `vendor.img` 用 erofs-utils 1.8.10 重新提取 `mfp-daemon`：91,248 字节，SHA-256 `fe819e6bc6e3f5c2b7a82b02ae922ecc171ee08537c7f67988341d01f1600b53`，与既有审计一致。守护进程的本地预检查接受 `local_hbm_value` 0 至 4，当前驱动仍只接受 0、其他目标返回 `-EOPNOTSUPP`。[同平台另一机型 7d08 的 `mi_dsi_panel.h`](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/7d08fb515ffb638ec39b317ff85ff2646520718c/techpack/display/msm/mi_disp/mi_dsi_panel.h#L111-L118) 的 `lhbm_target_brightness_state` 在统一前缀 `LOCAL_HBM_TARGET_BRIGHTNESS_` 后依次为 `OFF_FINGER_UP`（0）、`OFF_AUTH_STOP`（1）、`WHITE_1000NIT`（2）、`WHITE_110NIT`（3）、`GREEN_500NIT`（4）。同设备 0091b8a2 没有这个枚举，只有[另一套编号不同的 `local_hbm_target_brightness`](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/0091b8a2fe6600c7056a0c7f93e1e45af7492c3e/techpack/display/msm/mi_disp/mi_sde_connector.c#L22-L28)（`NONE` 0、`WHITE_1000NIT` 1、`WHITE_110NIT` 2、`GREEN_500NIT` 3），也没有 `MI_DISP_IOCTL_SET_LOCAL_HBM`，所以 0x400c440e 在该版源码中无处理入口。即便照 7d08 的枚举，未设 `mi,lhbm-fod-touch-mode-ctl-by-sf` 的路径仍只把 1 当作候选开启值（还需触控来源或待处理请求）；其余值只清 `pending_lhbm_state`，已开启时才发 OFF。7d08 枚举里的 1 在这个分支会被当作按下值，不能当关断值；不能按该枚举点亮。同版 5.4.274 `msm_drm.ko`（vendor_boot 副本，SHA-256 `fec1ec1118d1a5e054050a0ffc7a2ca59f7ee79a02e29558d14bb1b716f31538`）的 `.symtab` 仍列出 `mi_disp_ioctl_set_local_hbm`（带 `$d76a…` 后缀，0x123fb8）和 `mi_disp_set_local_hbm`（0x131a7c），所以 0091 公开源码的缺失不能当作原厂模块没有入口的依据。

[原厂触控队列](touch.md#原厂触控接口与显示链路缺口)还检查指纹会话和动画图层。`mi_fod_sync_info` 的位 3 表示动画，现有补丁只读位 1 的图标。原厂依据会话、低亮开关、环境光和亮度副本选择白光档位或绿色模板。已定位 `FP_STATUS` 的发送方。尚缺实机选路、亮度判断、动画时序和无撤销时的独立关断保证。同版 `libgf_hal.so` 中写 `disp_param` 的 `9 1` 和 `9 4` 属于 `SZCustomizedProductTest` 产测流程，不能据此推断日常解锁行为。`disp_param` 和原厂主动点亮仍未接通。图标就绪不能证明面板已点亮或指纹认证成功。

原厂 `msm_drm` 导入的 `mi_display_pm_suspend_callback_set` 对应 [电源键长按路径](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/0091b8a2fe6600c7056a0c7f93e1e45af7492c3e/drivers/input/misc/qpnp-power-on.c#L1151-L1170)，[K9E 注册回调](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/0091b8a2fe6600c7056a0c7f93e1e45af7492c3e/techpack/display/msm/mi_disp/mi_dsi_panel.c#L67-L69) 后调用 KMS 挂起。目标保留常规系统挂起。长按关机路径的执行上下文、时序和竞态尚待专门验证，本次未增加长按回调或兼容空符号。

## 验收边界

每个输出目录执行 `/usr/bin/python3 -B tests/panel.py kernel out` 和 `/usr/bin/python3 -B tests/panel_esd.py kernel out`。前者核对 DTBO、退出亮度与主机回调，覆盖失败、撤销、重试、刷新率、面板身份和绑定生命周期。后者从 DTBO 取命令，执行实际解析和 ESD 检查函数，模拟分配失败、发送失败及状态读取。临时回退错误传播、改写面板名、吞掉 ESD 发送错误、把 12 位亮度截为 11 位均会被拒绝。测试期间不向屏幕发送任何命令。

[显示接口测试](../tests/display_feature.py)核对 48 字节布局、读写权限、四种结束值、阻塞与非阻塞标志、可选字节及用户复制时换会话和注销。对只读句柄保留原有的 `-ENOTTY`。另用模拟面板对四种结束状态逐项测试，停止提交帧后重复撤销只发一次退出命令。

[退出测试](../tests/panel.py)在最后一次点亮传输中途及传输后分别撤销，停止提交新帧，检查后台只发送一次匹配的退出序列。覆盖冷启、关屏再启、两档息屏、刷新率切换、接管启动画面、硬件交接、锁竞争和旧任务遇到新请求。另注入背光时钟失败、DMA 等待超时、后续中断和退出失败。主机按指定顺序执行回调，关机与解绑的调用顺序另查源码，仍需实机验证并发与面板响应。

再执行 `/usr/bin/python3 -B tests/panel_alpha.py kernel out`，用合成校准值在 60/120 Hz、正常显示和两档息屏下遍历 4096 级背光，核对模拟发送副本中的 D0、0x87 和原始模板。另测两种记录长度、错误数据、重试竞争、分配失败、ESD 和中途撤销。

实机须另获批准。先只读比对当前选择的面板与 HyperOS 显示服务所需节点，再逐项观察冷启动、自动亮度与限温、60/120 Hz 切换、息屏显示与唤醒、指纹界面按下和取消后的背光恢复，检查 ESD、超时和挂起日志。发现黑屏、持续高亮、反复重置或显示服务异常即停止。离线结果无法证明实机点亮、局部高亮亮度或指纹联动成功。
