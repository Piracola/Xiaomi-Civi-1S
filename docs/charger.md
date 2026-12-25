# Civi 1S 的 K8 充电接口

本轮保留 `qti_battery_charger_main.ko`，在 [5.4.302 充电驱动](https://github.com/Piracola/android_kernel_xiaomi_sm8350/tree/3ef794938be970de06b7d8f80e2cc12df53c57fa/drivers/power/supply)内按 K9E 板级配置选择 [K8 补丁](../patches/charger.patch)。原厂文件名为 `qti_battery_charger_main_k8.ko`。启动加载清单、依赖表与服务仍需配套核对，不能直接加载原厂旧模块。以下结论只涉及离线核查。

## 板型与协议

开启 `CONFIG_ZIJIN_K8_CHARGER` 的入口是 [zijin 专用配置片段](https://github.com/Piracola/android_kernel_xiaomi_sm8350/blob/3ef794938be970de06b7d8f80e2cc12df53c57fa/arch/arm64/configs/vendor/zijin_QGKI.config)。沿用 BQ2597X、BQ_FG_1S 和 BQ_FUEL_GAUGE。未选用其他机型的开关，未增加任何写入接口，未变更电流、电压、温控阈值、保护或认证策略。

对照样本为 [5.4.274 厂商模块](https://github.com/mseoje05-cell/civi1s/tree/dec45d95f5ca563cc1614532ea6d150a5be75807/vendor_modules)。下列 SHA-256 固定本次比对的输入，目录内不包含二进制。

| 文件 | SHA-256 |
| --- | --- |
| qti_battery_charger_main_k8.ko | `9ce33c69b9d72f270537b1de42746920ae1ba6ba47284c54db76a16540e02be6` |
| leds-qti-flash.ko | `718af6a02f5f662da9e39ca2b3423ff54fd242fc45a62cb6c070dcede898451c` |

原厂 K8 在 `XM_PROP_UVDM_STATE` 之后的属性编号与[原通用枚举](https://github.com/Piracola/android_kernel_xiaomi_sm8350/blob/3ef794938be970de06b7d8f80e2cc12df53c57fa/drivers/power/supply/qti_battery_charger.h#L260-L331)有差异。原通用枚举多列了 `VDM_CMD_SINK_SOC` 和 `FG_UPDATE_TIME`。K9E 按原厂请求定位这两处差异，预留 91–93，保留原认证配置。编号来自请求参数和结果索引，既有写入方还单独比对了七个原厂 store 函数和屏幕通知函数。未把只读证据外推成写入能力。

| 对照项目 | K8 编号 | 公开样本中的核对点 |
| --- | ---: | --- |
| fastchg_mode 至 fg1_tfullq | 62–90 | 包含 APDO_MAX 63、屏幕通知 73、温度 74。对应 `battery_chg_fb_notifier_work`、`power_supply_read_temp` 与各属性函数。 |
| shipmode_count_reset、sport_mode | 94、95 | 原厂有写入入口，本轮只暴露已有读取逻辑，使用无符号十进制。 |
| cell1_volt、cell2_volt | 96、97 | 两个只读原始值，按原厂格式输出无符号十进制。节点名称本身不能证明电池组结构。 |
| fg_vendor、last_node | 98、99 | 分别用有符号、无符号十进制输出。仅保留原厂数值，不猜测 last_node 的含义。 |

六个新增属性位于 `/sys/class/qcom-battery/` 下，权限为 0444。原厂 `server_sn`、`server_result` 和 `adsp_result` 的配套认证服务未移植。基线多出的 `charging_enabled` 控制路径也保留原逻辑，不能认定全部 K8 行为已恢复。

## 闪光灯和故障处理

[闪光灯驱动](https://github.com/Piracola/android_kernel_xiaomi_sm8350/blob/3ef794938be970de06b7d8f80e2cc12df53c57fa/drivers/leds/leds-qti-flash.c#L885-L906)与公开样本的 `qti_flash_led_calc_max_avail_current` 均向 `qti_battery_charger_get_prop` 请求 battery 的内阻。公开样本调用位于闪光灯模块 .text 的 0x778，外部枚举为 0，充电模块在 0x770 调用传输函数，电池内部编号为 22，导出版本值为 `0x47653d56`。零值在调用方有特殊含义，传输错误需明确上报。

K8 标量请求单独匹配操作码和属性号，拒绝无关回复。协议没有逐次事务编号，超时后暂时拒绝同一请求，直至收回迟到回复或链路经过断开再重建。若固件丢弃该消息且链路一直在线，这一项会一直报告重试错误。设备端是否回传匹配的写入编号必须实机核实。温度读取失败不刷新缓存，温控写入失败不记作已应用。面板回调记录错误后继续分发通知。退出时先关闭通知和请求，等待发送、接收回调并停止异步任务。

## 如何复验

在已应用补丁、已有构建输出的工程运行 `/usr/bin/python3 tests/charger.py kernel out`，需要 GCC 和 pyelftools。可另传 `--stock <vendor_modules目录>` 核对上述两份公开样本。单用 `--source-only` 只测试配置片段、源码和模拟传输，会跳过编译产物。

[离线测试](../tests/charger.py)从实际补丁应用后的源码提取函数和枚举，用主机编译器检查 40 个常量。模拟场景包括超时、迟到、错配、断链、拒绝、失败后重试、温度缓存边界和面板通知。原厂对照另核实 44 个请求点。其中 `battery_psy_set_prop` 在 .text 的 0x2720 调用传输函数，电池控制属性为 10。档位与电流请求共用这个属性，只有档位的成功应答能更新档位缓存。最终 ELF 检查覆盖新增属性权限和闪光灯导入版本。模拟不能证实固件响应、充电和发热、并发解绑、关机充电或实际闪光灯行为。未操作手机。
