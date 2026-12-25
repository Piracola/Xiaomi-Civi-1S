# Civi 1S 触控与屏下指纹

[5.4.302 设备树](https://github.com/Piracola/android_kernel_xiaomi_sm8350/blob/3ef794938be970de06b7d8f80e2cc12df53c57fa/arch/arm64/boot/dts/vendor/qcom/zijin-sm7325.dtsi#L84-L111)把 K9E 触控接到 SPI 13，频率上限 5 MHz，IRQ 81，复位 105。[Goodix 指纹](https://github.com/Piracola/android_kernel_xiaomi_sm8350/blob/3ef794938be970de06b7d8f80e2cc12df53c57fa/arch/arm64/boot/dts/vendor/qcom/zijin-sm7325.dtsi#L232-L239)另用 IRQ 34 和复位 43。原厂的 `goodix_core` 对应备用 GT9916 触控，`goodix_fod` 才是指纹驱动。

[补丁](../patches/touch-fod.patch)让 Synaptics 辅助模块可以在探测前卸载、解绑后重绑。读面板信息或自测时保持模块和设备有效，等待硬件回复时释放报告分发锁。解绑先注销通知并排空工作，再释放 IRQ 和设备。触控字符设备和指纹设备都拒绝旧文件描述符操作重绑后的实例。面板自测将 GAP_DIFF 计入总结果，错误路径不再重复解锁。保留 K9E 禁止启动时自动更新固件的判断、供电参数和原有指纹认证流程。

## 显示链路缺口

按[清单](stock-manifest.csv)核对[公开的同机型原厂模块](https://github.com/mseoje05-cell/civi1s/tree/dec45d95f5ca563cc1614532ea6d150a5be75807/vendor_modules)的 SHA-256，再读取 ELF 的 `__versions` 和导出表。原厂 `xiaomi_touch`、`synaptics_tcm_core_module`、`goodix_core` 均从 `msm_drm` 导入 `mi_disp_set_fod_queue_work`，CRC 为 `0xb762dd7b`。原厂 `goodix_fod` 无此导入。原厂 Synaptics 还导入 `xiaomitouch_register_modedata`，CRC 为 `0x1d883975`。

小米公开的 [K9E 驱动](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/0091b8a2fe6600c7056a0c7f93e1e45af7492c3e/drivers/input/touchscreen/synaptics_s3908p/synaptics_tcm_core.c#L6273-L6281)注册触控接口 0，[按下和抬起](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/0091b8a2fe6600c7056a0c7f93e1e45af7492c3e/drivers/input/touchscreen/synaptics_s3908p/synaptics_tcm_touch.c#L196-L223)同时上报 `BTN_INFO` 并调用显示队列。[显示侧](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/0091b8a2fe6600c7056a0c7f93e1e45af7492c3e/techpack/display/msm/mi_disp/mi_dsi_panel.c#L3379-L3462)还检查动画图层、指纹会话状态并合并重复事件。

[目标基线](https://github.com/Piracola/android_kernel_xiaomi_sm8350/blob/3ef794938be970de06b7d8f80e2cc12df53c57fa/drivers/input/touchscreen/synaptics_s3908p/synaptics_tcm_core.c#L6296-L6306)注释了注册调用。[输入事件](https://github.com/Piracola/android_kernel_xiaomi_sm8350/blob/3ef794938be970de06b7d8f80e2cc12df53c57fa/drivers/input/touchscreen/synaptics_s3908p/synaptics_tcm_touch.c#L824-L841)依赖触控模式状态。显示端另有 `fod_hbm` 请求和 `fod_ui` 通知，`mi_disp_register_client` 传递屏幕电源事件。尚未证明这些接口能满足原厂 HyperOS 的指纹会话与图层时序。后续需先补齐触控注册与注销，再验证原厂显示状态输入和就绪事件，不能把按键直接接到局部高亮开关。

## 离线验收与实机待办

在固定基线上应用补丁后执行 `python3 tests/touch_lifecycle.py kernel`。[宿主测试](../tests/touch_lifecycle.py)提取实际 C 函数，用模拟资源检查探测前卸载、初始化失败、辅助模块重绑、读取失败、旧文件描述符隔离和 GPIO/IRQ 回收。十个源文件的补丁应用及宿主 GCC 测试通过。测试未运行手机硬件，无法验证真实中断并发、屏幕亮度或生物识别。

获准试机后先核对触控型号、输入设备、普通多指与休眠唤醒，再检查面板信息和触控模式是否可读。最后分别在亮屏、息屏和 60/120 Hz 下核对按下、抬起、取消、熄屏时的局部高亮与就绪事件，确认无残留亮斑、重复通知和异常唤醒。
