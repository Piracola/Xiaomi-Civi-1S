# Civi 1S 回移清单与未决问题

本轮从 [4e9a9ba](https://github.com/Piracola/Xiaomi-Civi-1S/commit/4e9a9ba348c5114b96ba084500fb840b8280a63b5b22fd85f91894ccb0a6b6c6) 继续。目标是让原厂国行 HyperOS V816.0.12.0.ULPCNXM 在普通 5.4.302 qGKI 上可靠启动、运行和恢复。先修复可复现的错误和原厂需要的接口，再用同机对照决定性能补丁。**还没有新版内核在这台手机启动的证据。**

“已离线验证”只覆盖链接中的输入和环境。“待实机”仍是开放项。候选必须通过调用依据、源码许可和依赖检查。暂缓项记录重新评估的条件，不能算作已完成的移植。保留 [GPL-2.0](../LICENSE) 和各上游的版权声明，社区重建记录只作线索，先核实具体文件、完整性和适用平台。

## 原厂兼容与缺陷修复

| 编号 | 当前证据和差异 | 处理与通过条件 |
| --- | --- | --- |
| F1 后台冻结 | [Binder 与进程组](framework.md#arm64-运行证据)在 ARM64 来宾通过 9 次冻解和 6 次拒绝。Greeze 与 Millet 尚未接通 | 保留超时回滚和授权。验证多连接、服务重启、同步与异步通信、媒体播放和后台切回 |
| F2 Millet 通信 | 本机协议 29，初始版本 1。核实 [5.4 接口](https://github.com/drawmenn/android_kernel_xiaomi_sm8350_star/blob/4297757f1dc33fca6165cd4498f177048f51cf22/drivers/mihw/uapi/millet.h)与[原厂监控进程](https://github.com/gm-stuffs/xiaomi_zijin_dump/blob/46e85ebfda2745999995caa6fbf67489b56eb6a3/system_ext/etc/init/init.milletmonitor.rc#L27-L50) | 分开验证控制者、三类接收者、端口归属和消息长度。覆盖错位宽、无权请求、退出重连及旧端口复用。未证实的身份不得放行 |
| F3 Millet 事件 | [同代 Binder](https://github.com/drawmenn/android_kernel_xiaomi_sm8350_star/blob/4297757f1dc33fca6165cd4498f177048f51cf22/drivers/android/binder.c#L5780-L5866)有进程待办、线程待办、事务中三种明细和空闲、忙碌两种汇总。[回调](https://github.com/drawmenn/android_kernel_xiaomi_sm8350_star/blob/4297757f1dc33fca6165cd4498f177048f51cf22/drivers/mihw/millet_binder.c#L135-L239)有实际发送路径 | 核对明细与汇总顺序、任务退出、锁和引用寿命。按原厂订阅与冻结条件验证 TCP、信号和 Binder 通知，验证无关流量不触发，最后测通知延迟和耗电 |
| M1 MI 回收与相机 | [原厂 30、50、100 MiB 请求、相机保护](framework.md#原厂调用与移植边界)已用合成内存组离线验证 | 验证受压时取消、交换余量、重复请求与前台延迟。RTMM 的逗号参数另核调用者和单位，不能直接接到按页回收的节点 |
| M2 ZRAM | 十轮老化、限额和写回已在虚拟内存盘验证。重置提前解锁可能与容量、后端重配重叠 | 优先核对 [Linux 6f16377](https://github.com/torvalds/linux/commit/6f1637795f2827d36aec9e0246487f5852e8abf7)。重置、卸载、无容量已绑后端、失败重试和并发读写均需验证。真机另查写入量、时延与磨损 |
| S1 MIGT 与 VIP 线程 | [调用约定与失配实现](framework.md#尚未移植的部分)。公开的本机调度文件为空 | 分别核对线程号、有效期、任务退出、WALT 选核和渲染事件。测过期、线程号复用、亲和性及热约束。未核实的命令不能返回虚假成功 |
| D1 屏下指纹 | [K9E](display.md)有补偿表和取消后退出，缺主动请求链与 D0 个体校准 | 对照同版显示模块和数据生产者。校准缺失、长度错误、面板不匹配、DMA 失败时安全退出。验证 60/120 Hz、亮息屏、取消、复位及原厂认证 |
| D2 触控与显示服务 | [供电、输入、备用触控](touch.md)已做离线验证。Active、Aim、通用显示特性与真实错误传递待核 | 对照本机服务与固件命令。验证不支持的请求、复位和切换中的并发上报、插拔充电、唤醒及解绑。不能猜测模式编号 |
| P1 充电与温控 | [K8、电池认证、温控通知](charger.md)和[强制关机与临界温控回退](runtime.md)有离线记录 | 核对超时、错序、缓存失效及长按电源键时面板挂起回调的执行时序。另测低电、关机充电、温度保护、用户态模式与闪光灯联动，不人为制造过热 |
| H1 存储与内存 | [UFS 与 DDR](ufs.md)有标准字段和错误处理。私有健康报告与序列号无完整依据 | 核对描述符长度、挂起与移除、掉电恢复和读写一致性。缺少协议依据时保留不支持，不能生成健康数据 |
| H2 无线及外设 | [WCN6750、QCA6490](wlan.md)、[红外](infrared.md)和[其他模块](compatibility.md#按硬件复核) | 核对统计、SLA、蓝牙、NFC、手柄、DTP、启动原因和休眠恢复。区分本机实际器件与备选配置。fragmentize 只做构建核验 |
| H3 媒体 | [摄像头、手电、声卡和日志](media.md)有离线检查 | 核对 DSP 和探测顺序、并发日志、录像与手电互斥、通话录音、耳机和双扬声器。验证冻结后恢复 |
| H4 其他接口 | [逐项运行要求](driver-progress.csv)覆盖 USB、传感器、子系统通信、网络链路和安全服务等。重复位置按原厂目录保留 | 依实际装载情况验证枚举、固件启动、通信、休眠唤醒和错误恢复，单独登记缺失和未使用项 |
| B1 启动与装载 | [392 个原厂位置](driver-progress.csv)涵盖 boot、vendor_boot、vendor、vendor_gki 和 GKI。单配置覆盖 390 个 | 复核[装载顺序](loading.md)、导出校验值、启动加载器选屏、保留内存与故障日志。完整手机配置在通用虚拟机停于高通固件调用，仍需设备证据 |
| B2 策略与签名 | [原厂 10 份 CIL](framework.md#实机前置条件)额外严格编译出现 202 条诊断。历史配套镜像早于本轮代码 | 分清原厂与新增差异，核对策略输入、实际权限和 VINTF。按同批重建并检查签名链、动态分区内容、混装拒绝、回滚和独立恢复能力 |

## 性能候选和暂缓项

| 项目与选择 | 依据与重新评估条件 |
| --- | --- |
| 优先评估分组 PSI | [Linux e2ad8ab](https://github.com/torvalds/linux/commit/e2ad8ab04c5cdfc8dc2f382c45d248ab01dee991)可减少禁用分组统计后的分配。测全开、仅全局、全关、迁移和创建失败，保留全局压力通知和 LMKD 行为 |
| 保留 ZRAM 等值页对照 | [已试的首尾比较](https://github.com/Piracola/Xiaomi-Civi-1S/blob/5c69b9079399eba5fcc15f4b5a8f73a2031f5e519aa3294f58f30a6f51e1f87a/docs/performance.md)对不同页面可能提速也可能多读。按原定交叉试验测尾延迟、能耗和换页错误后再决定 |
| 有条件试 ZRAM 慢路径 | [Linux 641608f](https://github.com/torvalds/linux/commit/641608f36244eb01028c2b30a961c7242144d96a)需先测实际命中。只有已决定原样存页才能跳过重复压缩，复查分配失败和压缩流归还 |
| 有条件试动态预读 | [小米 15 社区实现](https://github.com/klarnet2009/dada-closed-modules/blob/3c6328d3485aa7a630fe39af99f5a7d3e6e4f58e/ported/dynamic_readahead/STATUS.md)面向 6.6。先量后台读放大和前台缺页，再评估 5.4 能表达的部分。对照冷启动、顺序读、内存压力与耗电 |
| 暂缓新版 Millet 整体替换 | [小米公开版本](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/0b426219a9a24b56c1593ebc84edb8a3f3b897b0/xring-modules/drivers/mihw/millet/uapi/millet.h)默认 30，[社区 OS4 版本](https://github.com/klarnet2009/dada-closed-modules/blob/3c6328d3485aa7a630fe39af99f5a7d3e6e4f58e/ported/millet_core/STATUS.md)默认 31。[Re-Kernel](https://github.com/Sakion-Team/Re-Kernel)有自己的客户端协议。只吸收可证明与 F2、F3 兼容的实现 |
| 暂缓低延迟内存、内存池和水位调整 | [mi_low_lat_mem](https://github.com/klarnet2009/dada-closed-modules/blob/3c6328d3485aa7a630fe39af99f5a7d3e6e4f58e/ported/mi_low_lat_mem/STATUS.md)标明不完整。[mi_mempool](https://github.com/klarnet2009/dada-closed-modules/blob/3c6328d3485aa7a630fe39af99f5a7d3e6e4f58e/ported/mi_mempool/STATUS.md)的构建比对不能说明本机需要预留内存。先定位慢分配调用者和页数，量化内存常驻成本及杀进程次数 |
| 暂缓 MI Game、MI Schedule 和工作队列提权 | [新版游戏模块](https://github.com/klarnet2009/dada-closed-modules/blob/3c6328d3485aa7a630fe39af99f5a7d3e6e4f58e/ported/mi_game/STATUS.md)及[调度重建](https://github.com/klarnet2009/dada-closed-modules/tree/3c6328d3485aa7a630fe39af99f5a7d3e6e4f58e)不完整。先完成 S1，再核实服务调用、优先级反转、帧时和温控 |
| 暂缓汇编和块层快速路径 | [历史候选与跨页反例](https://github.com/Piracola/Xiaomi-Civi-1S/blob/5c69b9079399eba5fcc15f4b5a8f73a2031f5e519aa3294f58f30a6f51e1f87a/docs/performance.md#选型和顺序)。memchr 与 memcmp 需有热点、错位及保护页证据。小 I/O 路径需保留扇区上限，覆盖跨页、dm、加密和特殊请求 |

## 怎样判定完成

每项按代码提交记录修复、反例、未测范围和复查结果。普通内核按模块版、内置版分别搭配 WCN6750 和 QCA6490，复查实际产物与依赖。ARM64 运行记录必须说明来宾配置和真实输入。硬件验收使用本机 WCN6750，触控核心和辅助模块等必须同批取用。

实机阶段按[配套分区与恢复记录](assembly.md#恢复与实机准入)核对当前槽位、更新状态、可接受签名和恢复路径。先看实际内核版本、存储、屏幕与电源保护，再做指纹、后台唤醒和媒体验证。出现存储错误、反复重启、热异常、黑屏或无法关掉局部高亮即停止。
