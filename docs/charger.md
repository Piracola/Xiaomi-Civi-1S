# Civi 1S 的 K8 充电接口

本轮保留 `qti_battery_charger_main.ko`，在 [5.4.302 充电驱动](https://github.com/Piracola/android_kernel_xiaomi_sm8350/tree/3ef794938be970de06b7d8f80e2cc12df53c57fa/drivers/power/supply)内按 K9E 板级配置选择 [K8 补丁](../patches/charger.patch)。原厂文件名为 `qti_battery_charger_main_k8.ko`。启动加载清单、依赖表与服务仍需配套核对，不能直接加载原厂旧模块。以下结论只涉及离线核查。

## 板型与协议

开启 `CONFIG_ZIJIN_K8_CHARGER` 的入口是 [zijin 专用配置片段](https://github.com/Piracola/android_kernel_xiaomi_sm8350/blob/3ef794938be970de06b7d8f80e2cc12df53c57fa/arch/arm64/configs/vendor/zijin_QGKI.config)。沿用 BQ2597X、BQ_FG_1S 和 BQ_FUEL_GAUGE。未选用其他机型的开关。新增的模式写入只选择电量上报曲线，未变更电流、电压、温控阈值、保护或认证策略。

对照样本为 [5.4.274 厂商模块](https://github.com/mseoje05-cell/civi1s/tree/dec45d95f5ca563cc1614532ea6d150a5be75807/vendor_modules)。下列 SHA-256 固定本次比对的输入，目录内不包含二进制。

| 文件 | SHA-256 |
| --- | --- |
| qti_battery_charger_main_k8.ko | `9ce33c69b9d72f270537b1de42746920ae1ba6ba47284c54db76a16540e02be6` |
| leds-qti-flash.ko | `718af6a02f5f662da9e39ca2b3423ff54fd242fc45a62cb6c070dcede898451c` |

原厂 K8 在 `XM_PROP_UVDM_STATE` 之后的属性编号与[原通用枚举](https://github.com/Piracola/android_kernel_xiaomi_sm8350/blob/3ef794938be970de06b7d8f80e2cc12df53c57fa/drivers/power/supply/qti_battery_charger.h#L260-L331)有差异。原通用枚举多列了 `VDM_CMD_SINK_SOC` 和 `FG_UPDATE_TIME`。K9E 按原厂请求定位这两处差异，通过[认证接口补丁](../patches/charger-auth.patch)启用 91–93。编号来自请求参数和结果索引，既有写入方还单独比对了八个原厂 store 函数和屏幕通知函数。未把只读证据外推成写入能力。

| 对照项目 | K8 编号 | 公开样本中的核对点 |
| --- | ---: | --- |
| fastchg_mode 至 fg1_tfullq | 62–90 | 包含 APDO_MAX 63、屏幕通知 73、温度 74。对应 `battery_chg_fb_notifier_work`、`power_supply_read_temp` 与各属性函数。 |
| server_sn、server_result、adsp_result | 91–93 | 原厂序列号读取连续发出 8 次请求，结果有独立的读写入口。仅 server_result 有写入入口。 |
| shipmode_count_reset、sport_mode | 94、95 | 原厂有写入入口，本轮只暴露已有读取逻辑，使用无符号十进制。 |
| cell1_volt、cell2_volt | 96、97 | 两个只读原始值，按原厂格式输出无符号十进制。节点名称本身不能证明电池组结构。 |
| fg_vendor、last_node | 98、99 | 分别用有符号、无符号十进制输出。仅保留原厂数值，不猜测 last_node 的含义。 |

六个新增属性位于 `/sys/class/qcom-battery/` 下，权限为 0444。另有三项认证属性，沿用原厂用户空间和固件。基线多出的 `charging_enabled` 控制路径也保留原逻辑，不能认定全部 K8 行为已恢复。

## 电池认证的传输边界

[小米的 zijin 片段](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/0091b8a2fe6600c7056a0c7f93e1e45af7492c3e/arch/arm64/configs/vendor/zijin_QGKI.config#L334)和实机同版原厂内核都启用 `CONFIG_BQ_CLOUD_AUTHENTICATION`。5.4.302 的[接口实现](https://github.com/Piracola/android_kernel_xiaomi_sm8350/blob/3ef794938be970de06b7d8f80e2cc12df53c57fa/drivers/power/supply/qti_battery_charger_xiaomi.c#L3080-L3161)原先未编入。补丁恢复这项配置，按原厂 ELF 保留 0444、0644、0444 的初始权限。原厂 micharge 服务脚本随后将 server_result 设为 system 所有、0660。实机的调用方和最终访问结果仍待确认。

这三个编号要求标量回复的长度、来源、类型、操作码、属性号与返回码匹配。链路断开、发送失败和拒绝回复均返回错误。序列号按原厂顺序读八个 32 位字，协议没有显式的分段序号。并发读会被拒绝，各次请求之间允许温控通信。如果一组读取中途失败或遇到重连，就丢弃输出，并保守等待本次读取结束后的下一次链路复位。若固件一直不重连，用户空间可能持续收到重试错误。固件复位后实际从哪个字开始仍待实测。驱动只传递原厂服务与固件的结果，离线测试无法确认云端认证、电池状态或保护动作。

## 电量上报与低电保护

公开 K8 模块中的[两项导入](stock-imports.csv)都只在 `battery_psy_get_prop` 读取电量时调用。用 pyelftools 和 Capstone 核对重定位表、数据和指令，`battery_prop_map[4]` 对应属性 0x2e，跳转表 .rodata+0xcd 将它分派到 .text+0x24f8。0x2524 和 0x2534 调用 `power_debug_print_enabled`，此版本未使用其返回值。0x252c 把电量传给 `mi_power_save_battery_cave`，0x2530 把返回值写回上报结果。两者均未出现在限流写入路径。小米 [lisa 源码](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/57ee2b068000ac79caa7c076d0d9bb1a9260e8a4/drivers/power/supply/qti_battery_charger.c#L1736-L1746)和 [zijin 分支附带的 odin 驱动](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/0091b8a2fe6600c7056a0c7f93e1e45af7492c3e/drivers/power/supply/qti_battery_charger_odin.c#L1759-L1769)用前者控制日志，后者的调用没有实际的 USB 状态判断。本工程不导出无调用方的调试开关。

[公开目标内核 Image](https://github.com/mseoje05-cell/civi1s/blob/dec45d95f5ca563cc1614532ea6d150a5be75807/Image) 的 SHA-256 为 `1edfb64bf2773a4dc9ac2933ef4d662049ea75d112f61239d6324f46595cdc7f`。在这份文件中，`mi_power_save_battery_cave` 跳板位于 0x1414a6c，函数主体位于 0x2f1c6c 至 0x2f1cec。它读取 0x2f900f0 处初值为 1 的模式字节。模式 2、3、4 使用同一条曲线，0、1 直接返回整除后的百分比。比对[公开的同族电源实现](https://github.com/LowTension/android_kernel_xiaomi_sm8475/blob/39382bf760ccf05a8fb4dddee7138ecac02d4a59/drivers/misc/mi-power/mi_power.c#L373-L461)和[另一份移植](https://github.com/Meddax/taoyao-kernel-6.12/blob/ea3c9df7fd8de9f52ca3021d2422a3d2de1a4374/drivers/misc/mi_power_debug.c#L58)，最终取整和分段以同机型指令为准。

K8 模块先将固件的百分之一百分点读数除以 100 向下取整，记为 p。省电模式在 p ≤ 20 时取 ⌈100p / 80⌉，较高时取 25 + ⌈100(p − 20) / 107⌉，上限 100。[小米 zijin 源码](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/0091b8a2fe6600c7056a0c7f93e1e45af7492c3e/drivers/power/supply/qti_battery_charger.c#L1735-L1755)也使用整除。[5.4.302 基线](https://github.com/Piracola/android_kernel_xiaomi_sm8350/blob/3ef794938be970de06b7d8f80e2cc12df53c57fa/drivers/power/supply/qti_battery_charger.c#L1044-L1052)用四舍五入。比如 1951 在普通模式显示 19%，省电模式显示 24%，内核仍读 20%。

[显示补丁](../patches/charger-display.patch)让 K8 电池提供单独的电量读取回调。[模式节点](../drivers/zijin/k8_capacity.c)为 `/sys/class/power_debug/power_mode`，0664，默认 1，仅接受 0 至 4。[公开相邻版本的 init.qcom.rc](https://github.com/gm-stuffs/xiaomi_zijin_dump/blob/46e85ebfda2745999995caa6fbf67489b56eb6a3/vendor/etc/init/hw/init.qcom.rc#L222)与目标 0.12.0 提取的 32,770 字节文件逐字节相同，SHA-256 为 `d6f4eb3a3bba8b37346098399b6d11cd0287c347ccb93c2abed742534b887e77`。第 222 行将该节点属主和属组设为 system。实际执行顺序与 SELinux 权限仍须核实。未照搬对无效输入的字节截断。模式在下次读取或原有通知时生效，不发额外通知。未移植完整电源模式通知链和调试日志开关。

从 0.12.0 提取的 [QTI 健康服务库](https://github.com/gm-stuffs/xiaomi_zijin_dump/blob/46e85ebfda2745999995caa6fbf67489b56eb6a3/vendor/lib64/hw/android.hardware.health@2.0-impl-2.1-qti.so) 与公开版本逐字节一致。文件有 80,432 字节，SHA-256 为 `866762cbba874df6135f95b25892795883ec42e47826df3cf6f6fdc51607fcbf`。可以找到 `/sys/class/power_supply/battery/capacity` 路径。它说明了系统侧的读取入口，无法确认何时读取、怎样缓存或是否另做换算。

只在 `capacity` 的 sysfs 读取和 uevent 路径换算。回复须符合电池读取操作码、长度、属性、属主、类型和成功状态。通用传输返回成功但读取窗口没有收到合格回复或原始值超过 10000 时返回 `-ENODATA`，真实传输错误原样返回。生成事件时仅跳过失败的电量项，避免连带丢弃温度等字段。回复协议没有事务号，不能排除窗口内同属性的迟到或并发回复。保留内核现有电量取整、温度处理、断链缓存和供电判断，不向固件写入显示值。该配置扩展了 `struct power_supply_desc`。对比[变更前](https://github.com/Piracola/Xiaomi-Civi-1S/actions/runs/51914175414)和[变更后](https://github.com/Piracola/Xiaomi-Civi-1S/actions/runs/51916022782)的四组导出表，名称集合分别保持一致，每组各有 64 个导出符号的版本值发生变化。例如 `power_supply_get_property` 从 `0x4978a4c3` 变为 `0x2df4113b`。即使同为 5.4.302，也需要配套重建内核与模块。

电量百分比同时供内核使用。[BCL](https://github.com/Piracola/android_kernel_xiaomi_sm8350/blob/3ef794938be970de06b7d8f80e2cc12df53c57fa/drivers/thermal/qcom/bcl_soc.c#L57-L100)按 100 减电量判断是否触发低电保护，[ICNSS2](https://github.com/Piracola/android_kernel_xiaomi_sm8350/blob/3ef794938be970de06b7d8f80e2cc12df53c57fa/drivers/soc/qcom/icnss2/power.c#L835-L889)可据此选择无线供电电压。两者均可能受一百分点的变化影响。公开设备树的 [bcl_soc 节点](https://github.com/Piracola/android_kernel_xiaomi_sm8350/blob/3ef794938be970de06b7d8f80e2cc12df53c57fa/arch/arm64/boot/dts/vendor/qcom/pm7325b.dtsi#L45-L49)标记为禁用，ICNSS2 还要求 [qcom,psf-supported](https://github.com/Piracola/android_kernel_xiaomi_sm8350/blob/3ef794938be970de06b7d8f80e2cc12df53c57fa/drivers/soc/qcom/icnss2/main.c#L3631-L3636)。在 [0.12.0 官方设备树](stock-sources.md)和 5.4.302 的合并结果中，按电量工作的 `qcom,msm-bcl-soc` 节点均禁用，WCN6750 均无该属性。两条路径未显示为活跃消费者。两处 `qcom,bcl-v5` 硬件电流监测节点仍保留，不能据此推断整套 BCL 已停用。仍需保留取整差异记录。原始值若落在 50–99，整除与四舍五入会分别上报 0% 和 1%，HyperOS 对低电事件的处理仍需验证。

## 闪光灯和故障处理

[闪光灯驱动](https://github.com/Piracola/android_kernel_xiaomi_sm8350/blob/3ef794938be970de06b7d8f80e2cc12df53c57fa/drivers/leds/leds-qti-flash.c#L885-L906)与公开样本的 `qti_flash_led_calc_max_avail_current` 均向 `qti_battery_charger_get_prop` 请求 battery 的内阻。公开样本调用位于闪光灯模块 .text 的 0x778，外部枚举为 0，充电模块在 0x770 调用传输函数，电池内部编号为 22，导出版本值为 `0x47653d56`。零值在调用方有特殊含义，传输错误需明确上报。

电池内阻、控制档位、恒流写入与指定的 XM 请求按操作码和属性号匹配回复。等待刚超时而回复或断开通知已经先取得锁时，读取锁内的最终结果。恒流写入向上层返回传输或固件错误。控制属性 10 同时传递档位与微安值，后者和断线都会使档位去重失效。档位读回反映历史缓存，首次确认前还可能是初始值 0。缓存无效时读回不能证明硬件已应用该档位。

K8 电量读取单独经过 `battery_chg_write_locked`，在同一把传输锁内重置 ACK，再检查链路状态并记录样本序号。拒绝重连前的样本，单次请求只收第一份合格回复。协议没有事务号，无法完全排除旧的同属性回复恰好落入新窗口。这条路径不使用下述标量请求的超时隔离。

[底层发送等待](https://github.com/Piracola/android_kernel_xiaomi_sm8350/blob/3ef794938be970de06b7d8f80e2cc12df53c57fa/drivers/rpmsg/qcom_glink_native.c#L1656-L1706)在发出标量前就可能超时。发送失败允许调用方再次请求。`k8_transfer` 的标量请求已经发出却未收到回复时，同一属性和方向返回 `-EAGAIN`，直至消费迟到回复或链路重建。由于[端点先上线，通知异步送达](https://github.com/Piracola/android_kernel_xiaomi_sm8350/blob/3ef794938be970de06b7d8f80e2cc12df53c57fa/drivers/soc/qcom/pmic_glink.c#L527-L541)，跨断线的成功发送可能落在新链路上。若没有匹配回复，首次上线后仍隔离该请求，可能要等下一次完整重连。隔离逻辑不会按时间放行，也不会自动重发未确认的请求。[原有上线任务](https://github.com/Piracola/android_kernel_xiaomi_sm8350/blob/3ef794938be970de06b7d8f80e2cc12df53c57fa/drivers/power/supply/qti_battery_charger.c#L1239-L1269)仍可能重新设置已记录的微安限流和 USB 输入限流。

主屏的 ON、LP1、LP2、POWERDOWN 经工作队列通知充电固件。副屏、未知状态和空数据不会发包。等待发送期间只保留最新主屏状态，进入关机或运输模式时先停止接受新通知。该路径不改变充电电流、温控上限或电池认证。

原厂 `power_supply_read_temp` 在 `.text` 的 `0x27e4` 比较样本年龄，满 5 秒请求新值。在 `0x282c` 调用 `battery_chg_write` 后，未先检查返回值就读取并缓存属性 74。`0x2844` 至 `0x284c` 将数值乘以 1000 后写入输出参数。本地编译的 `3f5a429495` 保留了属性编号、换算倍率和缓存期限。

新版温度只由匹配且成功的回复在锁内更新。断线或退出清除样本。读取按包含休眠时间的 `ktime_get_boottime()` 计算年龄，满 5 秒须重新请求。拒绝换算后溢出或落入内核无效温度范围的读数，保留有效负温。同一次读取若在回复确认后、交付前发生完整断线重连且没有新样本，返回 `-ENODATA`。仍离线时返回 `-ENOTCONN`。两者都保留原输出参数，后续独立读取会在链路可用时重新请求。未更改阈值、充电策略或固件认证。

## 温控通知与设备树顺序

[温控模块补丁](../patches/thermal-notify.patch)让 USB 回调只使用本次通知传入的电源对象。[电源核心](https://github.com/Piracola/android_kernel_xiaomi_sm8350/blob/3ef794938be970de06b7d8f80e2cc12df53c57fa/drivers/power/supply/power_supply_core.c#L76-L110)在释放自旋锁后同步分发通知，[注销时等待当前任务结束](https://github.com/Piracola/android_kernel_xiaomi_sm8350/blob/3ef794938be970de06b7d8f80e2cc12df53c57fa/drivers/power/supply/power_supply_core.c#L1322-L1342)。读取失败保留上次值，通知继续传递。温控模块只处理主屏的最终电源状态事件。创建节点或注册回调失败时，按相反顺序撤销已完成的步骤并返回原错误。退出先注销电源和显示通知，最后删除节点。

[主机测试](../tests/display_thermal.py)覆盖三处初始化失败、替换 USB 设备、读错后重试、同值通知、主屏和息屏事件以及退出再初始化。另在临时副本中注入 12 种错误，均触发断言。最终模块保留两组注册与注销符号，没有按名称长期缓存 USB 引用。首次事件前读数仍可能为零，未证明上电时序、并发卸载或实际传感器读数正确。

[板级检查](../tests/board.py)覆盖 PM7325、PM8350C、PM7325B、PMR735A 的温度报警、中断、适用的 ADC 通道及温区。PM8350C 使用内部温度阶段。原厂、候选和全源码三种设备树组合各拒绝了 122 个错误样例和 15 个合并对照错误。另逐一去掉 14 项配置和 6 个内置依赖，均被拒绝。

对同一组输入，用 libfdt 和 [Android 14 libufdt](https://android.googlesource.com/platform/system/libufdt/+/4cc0d8f7e5d26ed1f7b98aa8f325f51e5bb1dcbd/) 分别合并。除 `/__symbols__` 的源码标签外，硬件节点属性相同。原厂和候选各有 109 个父节点的子节点顺序随合并库改变，全源码组合有 108 个。每种库分别对照原厂和候选，1,365 个子节点集合相同的父节点都保持原有顺序。

这会影响 [PMIC 驱动初始化](https://github.com/Piracola/android_kernel_xiaomi_sm8350/blob/3ef794938be970de06b7d8f80e2cc12df53c57fa/drivers/thermal/qcom/qcom-spmi-temp-alarm.c#L336-L355)读取的第一个有效临界点。按 libfdt 的顺序，首个临界点为 trip2。按 libufdt 的顺序，驱动跳过被动温控点 trip0 后取 trip1。面板供电和显示时序的次序也有差异。保留原厂参数，仍需确认手机引导程序的实际合并结果及探测日志。不能据此推算真实关机温度。

## K8 温控档位与失败回传

同一块板上有三个不同的数。原厂设备树保留 20 个限流表项，K8 的电源属性报告 16 个档位，固件请求的合法编号为 0 至 15。PM7325B 被动热区的两个边界都用 `THERMAL_MAX_LIMIT`。原来的通用回调直接返回 16，导致 governor 可能请求一个驱动必然拒绝的档位。[本机补丁](../patches/k8-thermal-result.patch)仅在 K8 配置、`battery` 名称和 `qcom,battery-charger` 节点同时匹配时将正数档位数转换为末索引，拒绝非正数。保留电源属性、温度阈值和设备树。

原来 QTI 的 `cur_state` 写入会在发送失败后仍返回字节数。现在对本机电池在同一把锁下取用户和热区请求中的最高档，成功才更新用户请求、统计与跟踪。失败返回实际错误，保留上次成功的用户请求和待处理热区。超时期间拒绝把迟到应答当作新请求成功。已有 governor 下次运行时可以再次处理热区，没有新增定时器。

[主机反例](../tests/k8_thermal_result.py)包含 0、负数、1 和 16 个档位，双最大值绑定，用户请求 14 超时后仍有热区请求 12，隔离期间连续十次检查均未重发，迟到应答排空后一次正常更新才发 12。另测断链、固件拒绝、其他设备和显示回调。超时后固件有没有执行旧请求、真实限流和持续失败的重试负载仍需设备验证。

## 如何复验

在按[工作流](../.github/workflows/compat.yml)完成补丁应用后，运行 `python3 -B tests/display_thermal.py kernel` 复验温控通知和背光回调。[模块核对](../tests/verify_inventory.py)检查最终 ELF 是否包含两端的注册、注销和节点操作。

在已有构建输出的工程运行 `/usr/bin/python3 tests/charger.py kernel out`，需要 GCC 和 pyelftools。可另传 `--stock <vendor_modules目录>` 核对上述两份公开样本。单用 `--source-only` 只测试配置片段、源码和模拟传输，会跳过编译产物。

[离线测试](../tests/charger.py)从实际补丁应用后的源码提取函数和枚举，用主机编译器检查 45 个常量。模拟场景包括超时、迟到、错配、断链、拒绝、失败后重试、序列号并发读取与发送前后重连、温度换算、休眠、缓存边界和面板通知。原厂对照另核实 48 个函数的请求编号。其中 `battery_psy_set_prop` 在 .text 的 0x2720 调用传输函数，电池控制属性为 10。档位与限流请求共用这个属性，另有独立恒流属性 12，只有档位的成功应答能更新档位缓存。最终 ELF 检查覆盖新增属性权限和闪光灯导入版本。

[电量测试](../tests/charge_display.py)可用 `python3 -B tests/charge_display.py kernel` 运行。用原厂乘法高位与移位序列独立复核 0 至 10000 和五种模式的 50,005 组输入，同时检查基线内核结果、越界输入、读失败后重试、错误长度、拒绝回复、未收到新回复、计数回绕、事件中保留温度及其他电源设备的行为。模拟不能证实固件响应、充电和发热、并发解绑、关机充电或实际闪光灯行为。未操作手机。
