# K9E 显示服务与温控

本页记录 HyperOS 能看到的接口。[面板命令与设备树](display.md)和[触控驱动](touch.md)另有核对记录。当前工程未运行手机上的显示服务。

## 证据

从[目标版本](stock-sources.md)读到的 64 位 `displayfeature.default.so` 有 361616 字节，SHA-256 为 `89be6d21dc90c522f6df6b67ffd4de7a5075224e169bff804521e17bf8362077`。它与[公开相邻版本](https://github.com/gm-stuffs/xiaomi_zijin_dump/blob/46e85ebfda2745999995caa6fbf67489b56eb6a3/vendor/lib64/hw/displayfeature.default.so)内容一致。`libsdmcore.so` 对照摘要为 `fa6f2db13123fe27031a573c6af98727a7de2e894f8112c362a7e3b00c187e42`。目标版本的 [libsdedrm.so](https://github.com/gm-stuffs/xiaomi_zijin_dump/blob/46e85ebfda2745999995caa6fbf67489b56eb6a3/vendor/lib64/libsdedrm.so) 也与公开样本逐字节相同，335,784 字节，SHA-256 为 `2939a1058a6d576d3409219cac9b1d8603a8c2b0f7a1d853124e6761c2ff0010`。文件偏移 81643 处含有 `mi_fod_sync_info` 字符串。`libsdmcore.so` 中还可见主屏类路径、`brightness_clone` 和 `max_brightness_clone`。

[启动脚本](https://github.com/gm-stuffs/xiaomi_zijin_dump/blob/46e85ebfda2745999995caa6fbf67489b56eb6a3/vendor/etc/init/hw/init.target.rc#L276-L295)处理主屏类设备属性。已逐字节核对目标版本的 [ueventd](https://github.com/gm-stuffs/xiaomi_zijin_dump/blob/46e85ebfda2745999995caa6fbf67489b56eb6a3/vendor/ueventd.rc#L33-L38)为 `mi_display` 子系统指定 `/dev/mi_display`，文件 SHA-256 为 `5e444d309ae4e78c4856e62384ce22bde35b68fc94f344ce2649285f54e3c972`。[温控配置](https://github.com/gm-stuffs/xiaomi_zijin_dump/blob/46e85ebfda2745999995caa6fbf67489b56eb6a3/vendor/etc/thermald-devices.conf#L20-L31)分别指定 `panel0-backlight` 与 `brightness0-clone`，核对过的目标文件 SHA-256 为 `f70b103c581b216fa333e06a8671ee924de4918390d4502050c307547a424b43`。这些文件给出所需路径，实际所有权、服务启动时机与 SELinux 访问仍待确认。工程没有调整系统权限规则。

检查显示服务的可执行调用点，`registerPollEvent` 以只读文件注册事件 5 再注册事件 2，第二次注册也会检查返回值。`PanelModeImpl::output` 使用非阻塞息屏亮度请求和通用特性请求。面板信息还会从主屏类设备读取，另有白点校准路径引用 DRM 目录下的 `disp_param`。这只反映二进制中存在的分支，不能判定本机必经每条路径。

## 已接入的部分

构建使用[小米同机型 UAPI](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/0091b8a2fe6600c7056a0c7f93e1e45af7492c3e/techpack/display/include/uapi/display/drm/mi_disp.h)，校验 SHA-256 `7f749b10afa61fd12f59f5591f59d8346efb0639a3cde460504c37141ef97e64`。[驱动](../drivers/zijin/k9e_display.c)只在主屏、K9E 补偿表和温控设备树参数相符时在 `mi_display` 类注册 `disp_feature`，由 Android 按上面的规则创建设备节点。预期路径为 `/dev/mi_display/disp_feature`。类设备目录为 `/sys/class/mi_display/disp-DSI-0/`。

| 在 64 位服务中识别的请求 | 结构大小 | 处理范围 |
| --- | ---: | --- |
| 注册、取消事件 | 各 12 字节 | 每个打开文件有独立订阅与 256 条缓冲。可阻塞读取、非阻塞读取或轮询，溢出返回错误，旧句柄不能访问重绑的面板。 |
| 面板信息、白点 | 各 24 字节 | 兼容 32 位的 16 字节结构。白点来自启动参数 `msm_drm.oled_wp`，缺失返回 `-ENODATA`，不生成校准值。 |
| 查询帧率 | 12 字节 | 从绑定显示实例读取。 |
| 设置、查询息屏亮度 | 各 12 字节 | 写入要求主屏低功耗会话和可写句柄。正常显示也可读 0，不能仅凭 0 判断已退出息屏。状态未确认时返回 `-EAGAIN`。 |
| 通用 SET_FEATURE | 48 字节 | 当前返回 `-ENOTTY`。不同特性需要不同的面板状态、命令和校准数据。 |

事件格式参照[小米事件代码](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/0091b8a2fe6600c7056a0c7f93e1e45af7492c3e/techpack/display/msm/mi_disp/mi_disp_file.c)，每条 16 字节，按编号 0 至 5 分别表示电源、背光、指纹界面、息屏、帧率和亮度副本。背光值是驱动接受的值。亮度副本的范围为 0 至 4095，[独立的温控状态](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/0091b8a2fe6600c7056a0c7f93e1e45af7492c3e/techpack/display/msm/mi_disp/mi_cooling_device.c#L39-L59)变化后通知用户态读取 `cur_state`。普通背光上限仍由 SDE 处理。离线无法确认温控服务是否读取或执行降亮度。

[图标补丁](../patches/panel-icon.patch)被动读取合成端的 `mi_fod_sync_info`。只有帧有效、图标可见、局部高亮已有请求、白色模板传输及帧同步成功且未出现面板错误时，才会在状态变为就绪时报告 3，撤销时报告 0。参照[同机型图层同步](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/0091b8a2fe6600c7056a0c7f93e1e45af7492c3e/techpack/display/msm/mi_disp/mi_sde_connector.c#L514-L641)。图标本身不能点亮高亮区。没有生成指纹输入或认证结果。

## 息屏亮度边界

[实现](../drivers/zijin/k9e_aod.c)参考[小米显示层](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/0091b8a2fe6600c7056a0c7f93e1e45af7492c3e/techpack/display/msm/mi_disp/mi_dsi_display.c#L400-L461)和[同面板的亮度写法](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/0091b8a2fe6600c7056a0c7f93e1e45af7492c3e/techpack/display/msm/mi_disp/mi_dsi_panel.c#L3848-L3894)。K9E 使用 0x51 后的两组大端数，前一组保留已接受的缩放背光，含零值。后一组按请求 0、1、2 分别取 0、4095、341。设置 0 仅更新亮度字段，屏幕电源切换仍由原流程负责。未完成初始化、帧切换中、面板处于错误恢复、局部高亮冲突、虚拟机占用或会话已变化时不得直接发送。

非阻塞请求只允许一个在途任务。工程选择 250 毫秒的发送前期限，遇暂时忙或等待帧时隔 16 毫秒重查。队列成功只表示接收请求，失败通过限频内核日志报告，没有逐个异步请求的回执。短写或不确定状态不能当作成功回读。离开本次低功耗会话后不再执行旧任务。这两个时间参数属于移植选择，尚无实机延迟数据。

[主机测试](../tests/display_feature.py)用模拟设备执行补丁后的回调，覆盖 ABI、读写错误、队列、模拟解绑后的旧句柄失效、温控通知、图标、白点、息屏会话与亮度边界。测试没有执行真实解绑和并发唤醒。需要实机另行核实 LP1 下普通短 0x51 背光写入是否干扰息屏亮度，以及取消、待机恢复和首次亮屏时序。

尚缺少原厂 `mi_disp_set_fod_queue_work` 所需的完整合成图层、指纹状态和退出联动。通用特性、`disp_param` 及原始面板读写也未按原厂完整实现。现阶段不能承诺屏下指纹、白点校准、所有色彩模式或息屏常显可用。
