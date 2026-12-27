# Civi 1S 触控与屏下指纹

[5.4.302 设备树](https://github.com/Piracola/android_kernel_xiaomi_sm8350/blob/3ef794938be970de06b7d8f80e2cc12df53c57fa/arch/arm64/boot/dts/vendor/qcom/zijin-sm7325.dtsi#L84-L111)把 K9E 触控接到 SPI 13，频率上限 5 MHz，IRQ 81，复位 105。[Goodix 指纹](https://github.com/Piracola/android_kernel_xiaomi_sm8350/blob/3ef794938be970de06b7d8f80e2cc12df53c57fa/arch/arm64/boot/dts/vendor/qcom/zijin-sm7325.dtsi#L232-L239)另用 IRQ 34 和复位 43。原厂的 `goodix_core` 对应备用 GT9916 触控，`goodix_fod` 才是指纹驱动。

[补丁](../patches/touch-fod.patch)让 Synaptics 辅助模块可以在探测前卸载、解绑后重绑。读面板信息或自测时保持模块和设备有效，等待硬件回复时释放报告分发锁。解绑先注销通知并排空工作，再释放 IRQ 和设备。触控字符设备和指纹设备都拒绝旧文件描述符操作重绑后的实例。面板自测将 GAP_DIFF 计入总结果，错误路径不再重复解锁。保留 K9E 禁止启动时自动更新固件的判断、供电参数和原有指纹认证流程。

自检完成后，`/proc/tp_selftest` 读回 1 表示不合格，2 表示通过，sysfs 对应 `Failed` 和 `Passed`。若芯片识别、启用中断或面板测试回调返回负错误码，两种接口都把错误交给调用者，procfs 同时保存原错误码。通信失败时没有足够数据判断面板是否合格。中断申请失败后若驱动成功回退到轮询，仍以最终回调结果为准。

## 原厂触控接口与显示链路缺口

按[清单](stock-manifest.csv)核对[公开的同机型原厂模块](https://github.com/mseoje05-cell/civi1s/tree/dec45d95f5ca563cc1614532ea6d150a5be75807/vendor_modules)的 SHA-256，再读取 ELF 的 `__versions` 和导出表。原厂 `xiaomi_touch`、`synaptics_tcm_core_module`、`goodix_core` 均从 `msm_drm` 导入 `mi_disp_set_fod_queue_work`，CRC 为 `0xb762dd7b`。原厂 `goodix_fod` 无此导入。原厂 Synaptics 还导入 `xiaomitouch_register_modedata`，CRC 为 `0x1d883975`。

另用同版本 OTA 重建 vendor 并校验分区摘要。其 `lib/modules` 直接目录下 111 个 qGKI 模块中，仍是上述三个模块导入显示队列，没有模块直接导入 `update_fod_press_status`。这项检查不涵盖模块内部调用和运行时分支。

同版 `mfp-daemon` 有一条触控线程启动路径，先检查 `ro.hardware.fp.fod.touch.ctl.version` 是否为 `2.0`。线程以只读、非阻塞方式打开 `fod_press_status`，成功后才匹配输入设备名称，`synaptics_tcm_touch` 是四种候选之一。对照原厂六个分区的 16 份 `.prop`、265 份 `.rc` 和 53 份 `.sh` 文件，未见该属性设置。实际是否启用这条路径、是否选中 Synaptics 仍待确认。保留现有节点，不从 `BTN_INFO` 生成额外的按压事件。

小米公开的 [K9E 驱动](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/0091b8a2fe6600c7056a0c7f93e1e45af7492c3e/drivers/input/touchscreen/synaptics_s3908p/synaptics_tcm_core.c#L6273-L6281)注册触控接口 0，[按下和抬起](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/0091b8a2fe6600c7056a0c7f93e1e45af7492c3e/drivers/input/touchscreen/synaptics_s3908p/synaptics_tcm_touch.c#L196-L223)同时上报 `BTN_INFO` 并调用显示队列。[显示侧](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/0091b8a2fe6600c7056a0c7f93e1e45af7492c3e/techpack/display/msm/mi_disp/mi_dsi_panel.c#L3379-L3462)还检查动画图层、指纹会话状态并合并重复事件。

[目标基线](https://github.com/Piracola/android_kernel_xiaomi_sm8350/blob/3ef794938be970de06b7d8f80e2cc12df53c57fa/drivers/input/touchscreen/synaptics_s3908p/synaptics_tcm_core.c#L6296-L6306)注释了注册调用。[第二份补丁](../patches/touch-modes.patch)在 K9E 触控初始化完成后注册接口 0，允许触控和小米服务按任意顺序探测。Synaptics 与备用 GT9916 分别在解绑前撤销自己的接口，未注册、冲突或无回调的请求会返回错误。小米服务对已打开的文件及映射保留原分配，拒绝旧文件访问重绑后的设备。THP 命令独立传给用户态，避免用扩展命令号索引触控模式数组。

原厂 `TouchFeature::setModeValue` 用 `0x5400` 设置模式，只检查 ioctl 返回值。模式回调失败时，[触控接口](../patches/touch-modes.patch)把负错误码写回缓冲区首字，同时返回同一错误，不发送 THP 通知。写回失败返回 `-EFAULT`。查询、复位和直接传命令序号的旧接口保留原有回传方式。异步设置被接受后，固件执行结果仍需另行核实。

K9E 在控制器复位后重新确认三项动态配置和 96 字节握持区域，未确认的写入留给后续任务重试。普通模式复位时，缺少长参数就跳过空矩形写入。显式退出游戏模式时仍会写回。非界面模式（Nonui）与休眠、恢复任务互斥，发生争用返回 `-EBUSY`。恢复工作线程丢失唤醒回包时，要等下一次恢复事件才能重试。Nonui 直接唤醒失败时仍保留休眠标记，可再次提交模式请求。

原厂 `syna_tcm_get_mode_value+0x24..+0x38` 按 24 字节步长查表。`syna_tcm_probe` 只填充[设备树的七组模式](https://github.com/Piracola/android_kernel_xiaomi_sm8350/blob/3ef794938be970de06b7d8f80e2cc12df53c57fa/arch/arm64/boot/dts/vendor/qcom/zijin-sm7325.dtsi#L112-L125)，其他开关读到的零值无法反映当前设置。补丁让双击、息屏显示等返回驱动的逻辑状态。`Touch_Fod_Enable` 返回最近接受的状态码，保留 0 与 100 的不同含义。这些值不能证明固件已执行命令。

原厂 `touch_mode_dc_id_table` 只有模式 2、3、9 分别映射到 `0xd9`、`0xda`、`0xe6`，末项为结束标记。`syna_tcm_cmd_update_work+0xc8..+0xe0` 也只匹配这三个模式。[小米源码](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/0091b8a2fe6600c7056a0c7f93e1e45af7492c3e/drivers/input/touchscreen/synaptics_s3908p/synaptics_tcm_core.c#L120-L126)注释掉了模式 1 到 `DC_NO_DOZE` 的映射。`Touch_Active_MODE` 和 `Touch_Aim_Sensitivity` 仍缺可核实的固件命令。前者仅能查询设备树配置的范围和默认值，读取当前值、设置和复位均返回 `-EOPNOTSUPP`。后者的查询与设置也返回该错误。

[原厂 Synaptics 模块](https://github.com/mseoje05-cell/civi1s/blob/dec45d95f5ca563cc1614532ea6d150a5be75807/vendor_modules/synaptics_tcm_core_module.ko)的 `touch_set_input_dev+0x330/+0x350` 为宽度轴 `0x32/0x33` 注册 0 至 100 的范围。`touch_report+0x1eac/+0x1ec4` 上报这两个轴，`touch_fod_up_event+0x84/+0x9c` 清零。[小米源码](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/0091b8a2fe6600c7056a0c7f93e1e45af7492c3e/drivers/input/touchscreen/synaptics_s3908p/synaptics_tcm_touch.c#L939-L953)按触点坐标匹配槽位。[第三份补丁](../patches/touch-input.patch)恢复 `ABS_MT_WIDTH_MAJOR/MINOR`，仅给匹配的活动触点上报宽度，切换或抬起先清零。保留原有位置、按键与多指跟踪，不向显示驱动发送高亮命令。

### S3908P 手掌报告

开启 `palm_sensor` 后，[输入驱动](../patches/touch-input.patch)按完整触控帧判断是否有手掌。同帧中只要还有一个 `PALM`，其他槽位抬起就不会清零。手指或戴手套的触点改判为手掌时释放原槽位，其他手指继续跟踪。帧解析失败保留前次状态。服务只通知状态变化，重绑后可由下一帧或再次启用补报仍在的手掌。

禁用或提前休眠时，驱动持报告锁清除手掌状态。中断取得锁后会复核休眠状态，丢弃等待期间因息屏切换而失效的旧帧。息屏手势仍可使用指纹触点，不上报手掌。写 `palm_sensor` 遇到电源管理锁忙返回 `-EBUSY`。关闭时先停止软件上报，仅在控制器清醒且未进入休眠流程时才发区域恢复命令。该命令失败会返回错误，软件上报保持关闭，可再次写 0 重试。

### 指纹接触与撤销

同机型 [Miku 设备配置](https://github.com/Diva-Room/Miku_device_xiaomi_zijin/blob/9792a5e25e4cd2aabfe0d968521f9728922c7895/miku.dependencies)引用的[共享实现](https://github.com/Diva-Room/Miku_device_xiaomi_mojin/blob/a0e06734ebe01be36c7004302810da39cc3bd038/platform/fingerprint/BiometricsFingerprint.cpp#L402-L415)通过 `/dev/xiaomi-touch` 设置模式，另写 `disp_param`。[其 5.4.292 内核](https://github.com/Diva-Room/Miku_kernel_xiaomi_modina/blob/8096b7f67029e88ebab416cbd882416090c475bc/techpack/display/msm/mi_disp/mi_dsi_panel.c#L3379-L3462)保留小米完整显示队列。另一个 [LineageOS 方案](https://github.com/LineageOS/android_device_xiaomi_sm8350-common/blob/778db2d3f47287814165ef7518b7be05fd9b7cf7/udfps/UdfpsHandler.cpp#L68-L104)由用户态写 `fod_hbm` 并轮询 `fod_ui`。其[双击唤醒请求](https://github.com/LineageOS/android_device_xiaomi_sm8350-common/blob/778db2d3f47287814165ef7518b7be05fd9b7cf7/power/power-mode.cpp#L40-L44)仅传三个整数，补丁按命令的实际字数拷贝，兼容两种缓冲区。

[接触通知](../patches/fod-contact.patch)只接受 K9E 设备树匹配的 S3908P 物理报告。真实按下记录接触，配对抬起、禁用和移除只撤销原请求，不影响已重开的会话。重复报告、孤立 MOVE 和诊断缓冲区不会创建新接触。通过 `k9e_fod_contact` 传递边沿，触控中断不等待面板锁。[显示侧的专用请求](display.md#没有后续帧时的高亮退出)接受目标 0 撤销，[系统结束通知](display.md#原厂指纹结束通知)支持状态 2、4、6、8。两者都仅撤销当前会话，不产生触控或认证事件。原厂的主动点亮仍缺会话和动画配合，尚无证据证明 HyperOS 会使用 `fod_hbm` 和 `fod_ui`。

## S3908P 外接供电感知

同版原厂 `vendor.img` 中的 Synaptics 模块与[清单](stock-manifest.csv)第 96 个 vendor 模块摘要一致。`syna_tcm_power_supply_work+0x4c` 调用 `power_supply_is_system_supplied`，`syna_tcm_set_charge_status+0x60..+0x6c` 将供电位写到动态配置 `0x07`。恢复和复位分别在 `syna_tcm_resume_work+0x3d8`、`syna_tcm_helper_work+0x8c` 重发。[小米驱动](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/0091b8a2fe6600c7056a0c7f93e1e45af7492c3e/drivers/input/touchscreen/synaptics_s3908p/synaptics_tcm_core.c#L5502-L5547)和[目标基线](https://github.com/Piracola/android_kernel_xiaomi_sm8350/blob/3ef794938be970de06b7d8f80e2cc12df53c57fa/drivers/input/touchscreen/synaptics_s3908p/synaptics_tcm_core.c#L5521-L5559)用 `CONFIG_QGKI_SYSTEM` 控制查询。普通 5.4.302 的四种配置都缺少这个开关，原路径始终报告未接电。

[供电补丁](../patches/touch-supply.patch)让 K9E 在探测完成和电源通知后延迟 500 毫秒采样，唤醒后重新采样。每次显式复位成功且应用固件就绪时，驱动都会安排重新采样以恢复供电位。即使前一次辅助任务仍在执行，第二次复位也能补发。同一次复位的辅助回调若稍后才执行，会跳过已处理的报告。

休眠、唤醒、ESD 断电恢复、复位、固件模式切换和手工更新期间暂停自动写入。手工更新中即使先收到复位报告，也等整次请求结束再补发。恢复供电或切换固件模式失败时，暂停自动写入直到相应操作成功。解绑先禁止重新排队再取消任务。原有 `dynamic_config/charger_connected` 手工接口和 K9E 禁止开机自动更新固件的判断保持不变。

[内核供电查询](https://github.com/Piracola/android_kernel_xiaomi_sm8350/blob/3ef794938be970de06b7d8f80e2cc12df53c57fa/drivers/power/supply/power_supply_core.c#L348-L384)反映系统外部供电，不区分充电协议或电池是否正在充电。单个电源读取 `ONLINE` 失败时，内核把该项按 0 处理。如果没有其他电源报告在线，触控驱动会收到 0，无法区分查询失败与拔线。尚无系统级电源注册时内核默认返回 1。只有汇总查询本身返回负数时，驱动才按查询错误跳过发令。写入失败后等下一次通知、恢复或复位重试。

中断报告和辅助任务重叠时，报告端在设置待刷新标记后检查辅助任务，辅助任务在清除任务状态后复核标记。两端使用内存屏障，避免双方同时漏读。[供电测试](../tests/touch_supply.py)覆盖只收到识别报告的自发复位、切回应用固件和辅助回调迟到。

## GT9916 备用触控

[基线驱动](https://github.com/Piracola/android_kernel_xiaomi_sm8350/tree/3ef794938be970de06b7d8f80e2cc12df53c57fa/drivers/input/touchscreen/gt9916)在两种配置下均为 `CONFIG_TOUCHSCREEN_GOODIX_BRL_9916=m`。两套产物中，覆盖树片段 44、79、81 分别对应 `xiaomi-touch`、`xiaomi,k9e-spi`、`goodix,fingerprint`，未找到 GT9916 触控节点。[补丁](../patches/gt9916.patch)保留原有设备树和选屏逻辑。

输入设备、工作队列和 IRQ 就绪后才发布用户接口。解绑等待异步初始化结束，再注销显示、电源与触控服务，排空工作并释放资源。小米服务托管 `tp_dev`，旧工具句柄在重绑后返回 `-ENODEV`。驱动不再配置无归属的固定 GPIO 或反复改写 SPI 电源策略。缺少供电资源、设备确认失败或横向分辨率为零时停止初始化。

## 离线验收与实机待办

按[工作流](../.github/workflows/compat.yml)依次应用 `touch-fod`、`touch-modes`、`touch-input`、`gt9916`、`touch-supply`，显示侧另应用 `fod-session`、`fod-contact`、`fod-cancel` 和 `panel-rgb`。五组主机测试用 GCC 编译实际驱动函数，模拟传输和输入事件，均已通过。真实中断并发、插拔电源时的触控表现、屏幕亮度和生物识别仍待验证。

| 命令 | 覆盖范围 |
| --- | --- |
| [`python3 tests/touch_lifecycle.py kernel`](../tests/touch_lifecycle.py) | 自检错误与真实不合格的区分、恢复重试、探测前卸载、辅助模块重绑、旧文件隔离、GPIO 和 IRQ 回收 |
| [`python3 tests/touch_modes.py kernel`](../tests/touch_modes.py) | `0x5400` 返回值与首字、手掌通知和读回、模式请求失败、长命令边界、并发注销与旧映射隔离 |
| [`python3 tests/touch_input.py kernel`](../tests/touch_input.py) | 手掌与多指混合帧、槽位改判、旧帧与息屏交错、服务重绑补报、区域命令失败、按压与释放、坐标翻转、重叠触点、宽度范围和输入注册重试 |
| [`python3 -B tests/touch_supply.py kernel`](../tests/touch_supply.py) | 开机已接电、重复通知、汇总查询错误、配置命令编码、回包丢失后拔线、休眠、连续复位、无报告复位、迟到回调去重、手工更新期间的复位报告、ESD 恢复失败、固件模式切换和解绑 |
| [`python3 -B tests/gt9916.py kernel`](../tests/gt9916.py) | 初始化期间解绑、分配和供电失败回滚、唤醒引用、自检及通信错误、服务重绑和旧句柄失效 |

获准试机后先核对触控型号、输入设备、普通多指与休眠唤醒，再检查面板信息和触控模式是否可读。最后分别在亮屏、息屏和 60/120 Hz 下核对按下、抬起、取消、熄屏时的局部高亮与就绪事件，确认无残留亮斑、重复通知和异常唤醒。只有确认存在 GT9916 硬件后才核对其 AVDD GPIO、IOVDD 调节器、触点宽度及充电时的表现。手工异步升级固件与解绑并发的路径尚未验证。
