# Civi 1S 触控与屏下指纹

[5.4.302 设备树](https://github.com/Piracola/android_kernel_xiaomi_sm8350/blob/3ef794938be970de06b7d8f80e2cc12df53c57fa/arch/arm64/boot/dts/vendor/qcom/zijin-sm7325.dtsi#L84-L111)把 K9E 触控接到 SPI 13，频率上限 5 MHz，IRQ 81，复位 105。[Goodix 指纹](https://github.com/Piracola/android_kernel_xiaomi_sm8350/blob/3ef794938be970de06b7d8f80e2cc12df53c57fa/arch/arm64/boot/dts/vendor/qcom/zijin-sm7325.dtsi#L232-L239)另用 IRQ 34 和复位 43。原厂的 `goodix_core` 对应备用 GT9916 触控，`goodix_fod` 才是指纹驱动。

[补丁](../patches/touch-fod.patch)让 Synaptics 辅助模块可以在探测前卸载、解绑后重绑。读面板信息或自测时保持模块和设备有效，等待硬件回复时释放报告分发锁。解绑先注销通知并排空工作，再释放 IRQ 和设备。触控字符设备和指纹设备都拒绝旧文件描述符操作重绑后的实例。面板自测将 GAP_DIFF 计入总结果，错误路径不再重复解锁。保留 K9E 禁止启动时自动更新固件的判断、供电参数和原有指纹认证流程。

自检完成后，`/proc/tp_selftest` 读回 1 表示不合格，2 表示通过，sysfs 对应 `Failed` 和 `Passed`。若芯片识别、启用中断或面板测试回调返回负错误码，两种接口都把错误交给调用者，procfs 同时保存原错误码。通信失败时没有足够数据判断面板是否合格。中断申请失败后若驱动成功回退到轮询，仍以最终回调结果为准。

## 原厂触控接口与显示链路缺口

按[清单](stock-manifest.csv)核对[公开的同机型原厂模块](https://github.com/mseoje05-cell/civi1s/tree/dec45d95f5ca563cc1614532ea6d150a5be75807/vendor_modules)的 SHA-256，再读取 ELF 的 `__versions` 和导出表。原厂 `xiaomi_touch`、`synaptics_tcm_core_module`、`goodix_core` 均从 `msm_drm` 导入 `mi_disp_set_fod_queue_work`，CRC 为 `0xb762dd7b`。原厂 `goodix_fod` 无此导入。原厂 Synaptics 还导入 `xiaomitouch_register_modedata`，CRC 为 `0x1d883975`。

另用同版本 OTA 重建 vendor 并校验分区摘要。其 `lib/modules` 直接目录下 111 个 qGKI 模块中，仍是上述三个模块导入显示队列，没有模块直接导入 `update_fod_press_status`。这项检查不涵盖模块内部调用和运行时分支。

`mfp-daemon` 包含 `/dev/mi_display/disp_feature` 和 `/sys/class/touch/touch_dev/fod_press_status`，64 位 Goodix 指纹库包含主屏类的 `disp_param`，64 位显示库还包含 DRM 目录下的 `fod_ui_ready`。后者与现有 `fod_ui` 名称不同。路径字符串只能确定待核对接口。后续优先用正常亮屏和息屏场景确认实际消费者、先后顺序和撤销事件，再决定需要实现哪些路径。

小米公开的 [K9E 驱动](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/0091b8a2fe6600c7056a0c7f93e1e45af7492c3e/drivers/input/touchscreen/synaptics_s3908p/synaptics_tcm_core.c#L6273-L6281)注册触控接口 0，[按下和抬起](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/0091b8a2fe6600c7056a0c7f93e1e45af7492c3e/drivers/input/touchscreen/synaptics_s3908p/synaptics_tcm_touch.c#L196-L223)同时上报 `BTN_INFO` 并调用显示队列。[显示侧](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/0091b8a2fe6600c7056a0c7f93e1e45af7492c3e/techpack/display/msm/mi_disp/mi_dsi_panel.c#L3379-L3462)还检查动画图层、指纹会话状态并合并重复事件。

[目标基线](https://github.com/Piracola/android_kernel_xiaomi_sm8350/blob/3ef794938be970de06b7d8f80e2cc12df53c57fa/drivers/input/touchscreen/synaptics_s3908p/synaptics_tcm_core.c#L6296-L6306)注释了注册调用。[第二份补丁](../patches/touch-modes.patch)在 K9E 触控初始化完成后注册接口 0，允许触控和小米服务按任意顺序探测。Synaptics 与备用 GT9916 分别在解绑前撤销自己的接口，未注册、冲突或无回调的请求会返回错误。小米服务对已打开的文件及映射保留原分配，拒绝旧文件访问重绑后的设备。THP 命令独立传给用户态，避免用扩展命令号索引触控模式数组。

K9E 单独修改上报率时也会下发请求，动态配置按固件实际回读值更新。写入或回读失败保留上一次的值，后续请求可重试。防误触矩形按控制器报告的坐标上限校验，握持模式回复过短或校验失败时不覆盖缓存。

原厂 `syna_tcm_get_mode_value+0x24..+0x38` 按 24 字节步长查表。`syna_tcm_probe` 只填充[设备树的七组模式](https://github.com/Piracola/android_kernel_xiaomi_sm8350/blob/3ef794938be970de06b7d8f80e2cc12df53c57fa/arch/arm64/boot/dts/vendor/qcom/zijin-sm7325.dtsi#L112-L125)，其他开关读到的零值无法反映当前设置。补丁让双击、息屏显示等返回驱动的逻辑状态。`Touch_Fod_Enable` 返回最近接受的状态码，保留 0 与 100 的不同含义。这些值不能证明固件已执行命令。没有实际处理路径的 `Touch_Active_MODE`、`Touch_Aim_Sensitivity` 等返回 `-EOPNOTSUPP`，需实机核对 HyperOS 对错误返回的处理。

[原厂 Synaptics 模块](https://github.com/mseoje05-cell/civi1s/blob/dec45d95f5ca563cc1614532ea6d150a5be75807/vendor_modules/synaptics_tcm_core_module.ko)的 `touch_set_input_dev+0x330/+0x350` 为宽度轴 `0x32/0x33` 注册 0 至 100 的范围。`touch_report+0x1eac/+0x1ec4` 上报这两个轴，`touch_fod_up_event+0x84/+0x9c` 清零。[小米源码](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/0091b8a2fe6600c7056a0c7f93e1e45af7492c3e/drivers/input/touchscreen/synaptics_s3908p/synaptics_tcm_touch.c#L939-L953)按触点坐标匹配槽位。[第三份补丁](../patches/touch-input.patch)恢复 `ABS_MT_WIDTH_MAJOR/MINOR`，仅给匹配的活动触点上报宽度，切换或抬起先清零。保留原有位置、按键与多指跟踪，不向显示驱动发送高亮命令。

同机型 [Miku 设备配置](https://github.com/Diva-Room/Miku_device_xiaomi_zijin/blob/9792a5e25e4cd2aabfe0d968521f9728922c7895/miku.dependencies)引用的[共享实现](https://github.com/Diva-Room/Miku_device_xiaomi_mojin/blob/a0e06734ebe01be36c7004302810da39cc3bd038/platform/fingerprint/BiometricsFingerprint.cpp#L402-L415)通过 `/dev/xiaomi-touch` 设置模式，另写 `disp_param`。[其 5.4.292 内核](https://github.com/Diva-Room/Miku_kernel_xiaomi_modina/blob/8096b7f67029e88ebab416cbd882416090c475bc/techpack/display/msm/mi_disp/mi_dsi_panel.c#L3379-L3462)保留小米完整显示队列。另一个 [LineageOS 方案](https://github.com/LineageOS/android_device_xiaomi_sm8350-common/blob/778db2d3f47287814165ef7518b7be05fd9b7cf7/udfps/UdfpsHandler.cpp#L68-L104)由用户态写 `fod_hbm` 并轮询 `fod_ui`。其[双击唤醒请求](https://github.com/LineageOS/android_device_xiaomi_sm8350-common/blob/778db2d3f47287814165ef7518b7be05fd9b7cf7/power/power-mode.cpp#L40-L44)仅传三个整数，补丁按命令的实际字数拷贝，兼容两种缓冲区。

目标基线的 `mi_disp_register_client` 传递屏幕电源事件。本次移植补了[合成图标状态与显示就绪通知](display.md#显示服务与温控)，仍缺原厂指纹会话和触控高亮请求链。尚未证明 HyperOS 会消费现有 `fod_hbm` 和 `fod_ui` 接口。需核实实际显示服务的请求、首帧、取消和就绪事件，不能把按键直接接到局部高亮开关。

## GT9916 备用触控

[基线驱动](https://github.com/Piracola/android_kernel_xiaomi_sm8350/tree/3ef794938be970de06b7d8f80e2cc12df53c57fa/drivers/input/touchscreen/gt9916)在两种配置下均为 `CONFIG_TOUCHSCREEN_GOODIX_BRL_9916=m`。两套产物中，覆盖树片段 44、79、81 分别对应 `xiaomi-touch`、`xiaomi,k9e-spi`、`goodix,fingerprint`，未找到 GT9916 触控节点。[补丁](../patches/gt9916.patch)保留原有设备树和选屏逻辑。

输入设备、工作队列和 IRQ 就绪后才发布用户接口。解绑等待异步初始化结束，再注销显示、电源与触控服务，排空工作并释放资源。小米服务托管 `tp_dev`，旧工具句柄在重绑后返回 `-ENODEV`。驱动不再配置无归属的固定 GPIO 或反复改写 SPI 电源策略。缺少供电资源、设备确认失败或横向分辨率为零时停止初始化。

## 离线验收与实机待办

按[工作流](../.github/workflows/compat.yml)依次应用 `touch-fod`、`touch-modes`、`touch-input`、`gt9916`。四组主机测试用 GCC 编译实际驱动函数，模拟传输和输入事件，均已通过。真实中断并发、屏幕亮度和生物识别仍待验证。

| 命令 | 覆盖范围 |
| --- | --- |
| [`python3 tests/touch_lifecycle.py kernel`](../tests/touch_lifecycle.py) | 自检错误与真实不合格的区分、恢复重试、探测前卸载、辅助模块重绑、旧文件隔离、GPIO 和 IRQ 回收 |
| [`python3 tests/touch_modes.py kernel`](../tests/touch_modes.py) | 并发读取与注销、模式请求和回读失败、长命令边界、旧映射隔离 |
| [`python3 tests/touch_input.py kernel`](../tests/touch_input.py) | 普通多指、坐标翻转、无匹配或重叠触点、宽度范围、息屏禁用后下一帧释放、输入注册重试 |
| [`python3 -B tests/gt9916.py kernel`](../tests/gt9916.py) | 初始化期间解绑、分配和供电失败回滚、唤醒引用、自检及通信错误、服务重绑和旧句柄失效 |

获准试机后先核对触控型号、输入设备、普通多指与休眠唤醒，再检查面板信息和触控模式是否可读。最后分别在亮屏、息屏和 60/120 Hz 下核对按下、抬起、取消、熄屏时的局部高亮与就绪事件，确认无残留亮斑、重复通知和异常唤醒。只有确认存在 GT9916 硬件后才核对其 AVDD GPIO、IOVDD 调节器、触点宽度及充电时的表现。手工异步升级固件与解绑并发的路径尚未验证。
