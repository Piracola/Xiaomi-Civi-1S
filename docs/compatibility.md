# Civi 1S 硬件驱动离线核对

目标是保留原厂 HyperOS，先找能重新编译的代码，避免从头还原二进制模块。现阶段不能据此认定手机能启动或具备日用条件。

## 2026-12-25 离线结果

[构建 51637481198](https://github.com/Piracola/Xiaomi-Civi-1S/actions/runs/51637481198)使用[驱动提交 2bd905fc54](https://github.com/Piracola/Xiaomi-Civi-1S/commit/2bd905fc54a99ea10a2eb4c445187995577c0bc492da88e5225b7dfbd63c4836)和[内核提交 3ef794938be9](https://github.com/Piracola/android_kernel_xiaomi_sm8350/commit/3ef794938be970de06b7d8f80e2cc12df53c57fa)。内置版和模块版都编译了内核 Image 和配套模块，并按各自配置核实了 5 个原有显示、触控、指纹驱动的链接方式。

两组各有 9 个候选模块通过验证。每组核对了 247 条版本化导入、3 个导出、5 个设备别名和 10 个参数类型。三个导出与公开原厂样本中的版本值一致。[逐模块构建记录](build-results.csv)保留了本次模块的 SHA-256 和内核版本。版本末尾的 `-dirty` 来自工作流对临时内核树的修改。构建时间等因素会影响文件摘要，重跑时应以当次产物和报告配对。

两份诊断压缩包均按 GitHub 提供的 SHA-256 校验，内置版为 `8b44c573bf895670b320d8572c36665e615a7651777d571c54847558e097f1fb`，模块版为 `1f77483436fc22d23db3c53c898c6d117fba3cd6f1ea449793a6f0ce442b9c7b`。报告不含内核镜像或驱动二进制。

九个候选模块在这两次构建中均没有编译警告。完整内核每组另有 8 条警告，涉及 Binder 的 2 个未用函数、显示驱动的 2 处变量初始化、温控的 3 处格式化输出长度和 1 个静态符号导出。显示和温控两项应在评估试机前核实。

## 如何理解 111 个文件

按[原厂加载清单](https://github.com/mseoje05-cell/civi1s/blob/dec45d95f5ca563cc1614532ea6d150a5be75807/vendor_modules/modules.load)的行号整理了[逐文件对照表](module-map.csv)。其中两份无线驱动的内部名称均为 `wlan`，去重后有 110 个名称。下表使用[上一轮 5.4.302 构建](https://github.com/Piracola/android_kernel_xiaomi_sm8350/actions/runs/51600892729)的模块文件及 `modules.builtin`，尚未计入本轮候选。

| 基线配置 | 同名独立模块 | 同名内置项 | 无同名项 |
| --- | ---: | ---: | ---: |
| modular | 96 | 4 | 10 |
| builtin | 91 | 9 | 10 |

独立模块按 ELF 中的名称匹配，内置驱动按清单中的文件名匹配，连字符统一为下划线。名称相同只提供定位线索。用原厂模块的 `__versions` 与两套基线各自的完整 `Module.symvers` 比对，两边均有 111 个文件的 `module_layout` 不同，其中 107 个文件还有其他版本值差异，9 个文件还引用了不存在的导出。三组统计有重叠。

[厂商启动盘普通清单](https://github.com/mseoje05-cell/civi1s/blob/dec45d95f5ca563cc1614532ea6d150a5be75807/vendor_ramdisk_modules/modules.load)另外列出 `msm_drm.ko`。显示驱动内置后，还需核对启动阶段如何处理这一项。普通清单的结果不能直接套用到其他模块目录。

## 10 个没有同名项的模块

[逐个导入的版本记录](stock-imports.csv)包含 362 条原厂引用。两套基线各有 194 条版本值相同、159 条不同、9 条在导出表中找不到。每个原厂模块各计一次 `module_layout`。缺失的 9 条分布在内存模块和 K8 充电模块。上述数值描述直接沿用旧文件的障碍，新编译的模块应以自己那次构建的导出表为准。

| 来源 | 对应模块 | 采用依据与限制 |
| --- | --- | --- |
| 小米 [zijin-s-oss](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/tree/0091b8a2fe6600c7056a0c7f93e1e45af7492c3e) | hid-aksys、usb_f_dtp、usbdtp、bootinfo、fragmentize | 原厂样本的设备别名、参数、导入及特征字符串用于交叉核对。五个候选中只有 bootinfo 需要在校验后应用本轮补丁。 |
| 小米 [redwood](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/tree/7d08fb515ffb638ec39b317ff85ff2646520718c) | mi_cnss_statistic、cameralog | 无线统计沿用公开实现。相机日志重新实现单条消息缓冲，限制写入长度，支持短读和轮询，未定义的 ioctl 返回错误。 |
| 小米 [veux 的内存模块](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/tree/61397e524093d1ccb94769b5460825e2eaf8871e/drivers/misc/mi-memory)与公开原厂样本 | mi_memory | 只提供 DDR 读取。按原厂样本核对 SMEM 项 135 的偏移 0x44，先检查数据长度。容量使用保留的 memblock 数据估算，分档结果仍需实物对照。 |
| [公开的 SLA 候选实现](https://github.com/klarnet2009/dada-closed-modules/tree/3c6328d3485aa7a630fe39af99f5a7d3e6e4f58e/ported/sla) | sla | 比对网络钩子、VoIP 状态与控制标识。仅做编译和静态检查，未接入服务。 |
| 待核对 | qti_battery_charger_main_k8 | 保留当前通用驱动与保护配置，未尝试改名替代。 |

## 还要核对的三条调用关系

**充电与相机。** [原厂依赖表](https://github.com/mseoje05-cell/civi1s/blob/dec45d95f5ca563cc1614532ea6d150a5be75807/vendor_modules/modules.dep#L21-L37)把 K8 列在闪光灯和相机的依赖中。直接引用 `qti_battery_charger_get_prop` 的是闪光灯模块。新旧实现的这个导出均为 `0x47653d56`。原厂 K8 的 81 个导入中，33 个版本值不同，另外两个在基线中不存在。

原厂 K8 和基线通用充电模块分别有 91 和 83 个 `class_attr_*` 符号，重合 82 个。原厂独有的 9 个里，3 个受电池认证配置控制，5 个受 redwood 机型条件控制，详见[目标源码中的属性列表](https://github.com/Piracola/android_kernel_xiaomi_sm8350/blob/3ef794938be970de06b7d8f80e2cc12df53c57fa/drivers/power/supply/qti_battery_charger_xiaomi.c#L3464-L3476)。在目标的三个充电源文件中未见剩余的 `last_node`。这些符号不证明运行时节点可用。后续先核对设备需要哪些属性、充电协议与温控行为，保持保护逻辑不变。

**无线唤醒。** 两份原厂 WLAN 文件均导入 `cnss_statistic_wow_wakeup` 与 `wow_suspend_type`。基线的 `wlan.ko` 依赖 `icnss2`，没有导入这两个符号。编译出统计模块后仍需确认事件由谁产生、谁接收。

**相机日志与内存。** 基线相机没有直接导入 `camlog_send_message`，需核对厂商服务对字符设备的使用。原厂内存模块缺少的 7 项导出有 6 项涉及 UFS。当前没有新增 UFS 访问、错误统计与 `/proc/mv`。先查清服务实际读取哪些字段及内核已有的只读接口。

## 验收边界

[九模块首轮构建](https://github.com/Piracola/Xiaomi-Civi-1S/actions/runs/51632634858)在两种配置下都通过了静态检查，但小米原版 bootinfo 忽略两处整数解析错误，失败时可能显示旧的开关机原因。[修补后](../patches/bootinfo-read.patch)每次读取使用受锁保护的参数和局部结果。格式错误与溢出返回错误。缺少关机参数时，仍可读取开机原因，单独查询关机原因会报告数据缺失。退出与初始化失败时释放设备对象引用。

本地用模拟的内核接口测试了空值、无效参数、溢出、满宽数值、先成功再失败、只提供开机参数，以及 65,536 种高位重启标志组合。组合测试检查返回长度、换行、锁配对和边界。每种标志对应的实际硬件事件仍需独立确认。

[模块检查程序](../tests/verify_modules.py)对照模块自身的未定义符号、版本记录、导出符号、版本值和同批内核的导出表。用前一轮两种配置共 197 个独立模块回测了导出检查，错误的版本值、缺少的导出项和错误的硬件配置均能被拒绝。此项回测只覆盖静态检查器。

待验证事项包括原厂启动加载顺序、触控与显示的并发解绑、充电和温控、无线、音频、相机与指纹的实际功能。此次没有操作手机，也没有打包可刷写的系统镜像。
