# Civi 1S 回移清单与未决问题

本轮从 [4e9a9ba](https://github.com/Piracola/Xiaomi-Civi-1S/commit/4e9a9ba348c5114b96ba084500fb840b8280a63b5b22fd85f91894ccb0a6b6c6) 继续。目标是让原厂国行 HyperOS V816.0.12.0.ULPCNXM 在普通 5.4.302 qGKI 上可靠启动、运行和恢复。先修复可复现的错误和原厂需要的接口，再用同机对照决定性能补丁。**还没有新版内核在这台手机启动的证据。**

“已离线验证”只覆盖链接中的输入和环境。“待实机”仍是开放项。候选必须通过调用依据、源码许可和依赖检查。暂缓项记录重新评估的条件，不能算作已完成的移植。保留 [GPL-2.0](../LICENSE) 和各上游的版权声明，社区重建记录只作线索，先核实具体文件、完整性和适用平台。

## 本轮证据

最新普通内核 [02b3490](https://github.com/Piracola/Xiaomi-Civi-1S/commit/02b3490d4d8417fabda77d7f85d415d80a21ae25e6b1ab67016916c433e818ee) 已合入主线，把耗尽后的 Millet 重试预算锁住，只由新请求或新连接重置。[dc12b89](https://github.com/Piracola/Xiaomi-Civi-1S/commit/dc12b895ca27c11cd5511cac740f8a9d5043026ee8264b8cdc0950afbb78622e) 的[四组构建](https://github.com/Piracola/Xiaomi-Civi-1S/actions/runs/52253849139)与 02b3490 的[四组构建](https://github.com/Piracola/Xiaomi-Civi-1S/actions/runs/52306840105)均通过，每组 18 个步骤和下载报告摘要已逐一核实。此前 [257a036](https://github.com/Piracola/Xiaomi-Civi-1S/commit/257a03614ce4fed188ba788fff435d6a993e3b59bdbf7c9011a310969050c5b8) 的[首批构建](https://github.com/Piracola/Xiaomi-Civi-1S/actions/runs/52132878146)、[回执与 K8 修复](https://github.com/Piracola/Xiaomi-Civi-1S/actions/runs/52134696932)、[指纹结束通知](https://github.com/Piracola/Xiaomi-Civi-1S/actions/runs/52145918229)和[原厂登记回执恢复](https://github.com/Piracola/Xiaomi-Civi-1S/actions/runs/52154896541)也通过四组构建。[分批记录](backport-builds.csv)按提交和配置分开。云端的 `report_sha256` 对应诊断压缩包，本地对应 `build.sha256` 文件。

本地 WCN6750 模块版和内置版分别生成 110 和 105 个模块，正常目录放置 106 和 101 个，另有 6 个恢复模块。模块版的早期目录还需同一份显示模块。两种布局合计逐一读回 220 个安装位置的 12,761 条版本记录。相对 `13dbf9d`，同配置的 14,467 条内核导出记录、装载顺序和本地各安装位置的版本记录均未改变。本地与云端同配置的配置文件和合并设备树摘要一致，导出表按完整行排序后一致。版本串随批次和构建来源变化，文件必须成套使用。dc12b89 只做了云端四组构建；本地两份 WCN6750 构建仍是 257a036 的产物，不能与本批混用。

[ARM64 证据索引](backport-vm.csv)收录此前的 50 次 QEMU 启动、两项主机交错测试及本轮四项回执测试。45 次来宾运行符合测试预期，其余保留 ZRAM 后端占用复现、两次根组 PSI 崩溃及两次早期 Millet 用例失败。原始失败和修复后记录必须结合阅读。最终 Millet 测试内核另跑了三种 PSI 启动方式和一轮 ZRAM 并发读写，均通过。来宾不包含完整手机硬件。对照与修订版均有个别启动早期的定时器软中断警告，另做的 8 次同配置对照未复现。[上一批的指纹退出回调](display.md#原厂指纹结束通知)及[本轮的回执测试](millet.md#原厂监控只登记一次)没有启动内核，均不计入这 50 次。

## 原厂兼容与缺陷修复

| 编号 | 当前证据和差异 | 处理与通过条件 |
| --- | --- | --- |
| F1 后台冻结 | [Binder 与进程组](framework.md#arm64-运行证据)有 9 次冻解和 6 次拒绝记录。已接通 [Millet 事件](millet.md)和冻结状态 | 需确认真实 Greeze 登记与决策、超时回滚、音频播放、锁屏推送及前后台切换 |
| F2 Millet 通信 | 已按[同代接口](https://github.com/drawmenn/android_kernel_xiaomi_sm8350_star/blob/4297757f1dc33fca6165cd4498f177048f51cf22/drivers/mihw/uapi/millet.h)与[原厂进程](https://github.com/gm-stuffs/xiaomi_zijin_dump/blob/46e85ebfda2745999995caa6fbf67489b56eb6a3/system_ext/etc/init/init.milletmonitor.rc#L27-L50)接入协议 29。[修复回执丢失](millet.md#原厂监控只登记一次)，[dc12b89](https://github.com/Piracola/Xiaomi-Civi-1S/commit/dc12b895ca27c11cd5511cac740f8a9d5043026ee8264b8cdc0950afbb78622e) 把延迟重试限定为 10 次并可由新请求重置；[02b3490](https://github.com/Piracola/Xiaomi-Civi-1S/commit/02b3490d4d8417fabda77d7f85d415d80a21ae25e6b1ab67016916c433e818ee) 锁定耗尽的预算。原厂 ARM64 代码回放了 24 种启动顺序、7 种握手补发和 8 种延迟补发 | 需要实机进程域及控制端生命周期证据。未授权共享域应用，未接 32 位协议 |
| F3 Millet 事件 | [同代 Binder](https://github.com/drawmenn/android_kernel_xiaomi_sm8350_star/blob/4297757f1dc33fca6165cd4498f177048f51cf22/drivers/android/binder.c#L5780-L5866)有进程待办、线程待办、事务中三种明细和空闲、忙碌两种汇总。[回调](https://github.com/drawmenn/android_kernel_xiaomi_sm8350_star/blob/4297757f1dc33fca6165cd4498f177048f51cf22/drivers/mihw/millet_binder.c#L135-L239)有实际发送路径 | [v4 七次启动](backport-vm.csv)通过 Binder 五态、信号、TCP 及重绑测试。保留启动警告，待测实际延迟、耗电与通知时机 |
| M1 MI 回收与相机 | [原厂 30、50、100 MiB 请求、相机保护](framework.md#原厂调用与移植边界)已用合成内存组离线验证 | 验证真实压力、交换余量与前台延迟。[MIMD 启动回收和 RTMM](reclaim.md)的接口与单位已分清，前者最多出现六个 1 GiB 请求窗口，后者原厂关闭。暂缓新增策略 |
| M2 ZRAM | 参考 [Linux 6f16377](https://github.com/torvalds/linux/commit/6f1637795f2827d36aec9e0246487f5852e8abf7)串行化重置，修复只绑后端时无法释放和晚到打开。[生命周期测试](../tests/zram_idle.py)覆盖错误及并发 | [ARM64 复现并修复](backport-vm.csv)后，在同一测试内核另核对 384 页。待测真机读写延迟、磨损和后台写回量 |
| S1 MIGT 与 VIP 线程 | [动态 VIP](scheduling.md)已实现限时 WALT 唤醒提示，验证退出、过期、线程号复用与并发 | 待测真机服务身份、CPU 选择、帧时和温控。暂缓未知渲染命令与其他 boost 策略 |
| D1 屏下指纹 | [K9E](display.md)已接 D0 个体校准、模板副本和同会话撤销。[原厂特性 12](display.md#原厂指纹结束通知)支持录入、认证、心率和锁屏检测结束。缺校准时拒绝对应点亮请求 | 仍缺主动点亮链和可靠超时关闭依据。待验证 60/120 Hz、亮息屏、失败复位和原厂认证 |
| D2 触控与显示服务 | [触控](touch.md)已处理整帧手掌、休眠旧帧、服务重绑和模式错误回传 | 未找到 S3908P Active、Aim 的可靠固件命令。待验证误触、唤醒、充电插拔和实际服务命令 |
| P1 充电与温控 | [K8](charger.md)补齐错误回传、热区限流重试与 16 档索引映射。长按硬复位与[临界温控回退](runtime.md)保留 | 待验证实际固件响应、关机充电、闪光灯联动。长按到复位间安全挂起屏幕的时序未证实，不人为制造过热 |
| H1 存储与内存 | [UFS 与 DDR](ufs.md)有标准字段和错误处理。私有健康报告与序列号无完整依据 | 核对描述符长度、挂起与移除、掉电恢复和读写一致性。缺少协议依据时保留不支持，不能生成健康数据 |
| H2 无线及外设 | [WCN6750、QCA6490](wlan.md)、[红外](infrared.md)和[其他模块](compatibility.md#按硬件复核) | 核对统计、SLA、蓝牙、NFC、手柄、DTP、启动原因和休眠恢复。区分本机实际器件与备选配置。fragmentize 只做构建核验 |
| H3 媒体 | [摄像头、手电、声卡和日志](media.md)有离线检查 | 核对 DSP 和探测顺序、并发日志、录像与手电互斥、通话录音、耳机和双扬声器。验证冻结后恢复 |
| H4 其他接口 | [逐项运行要求](driver-progress.csv)覆盖 USB、传感器、子系统通信、网络链路和安全服务等。重复位置按原厂目录保留 | 依实际装载情况验证枚举、固件启动、通信、休眠唤醒和错误恢复，单独登记缺失和未使用项 |
| B1 启动与装载 | [392 个原厂位置](driver-progress.csv)涵盖 boot、vendor_boot、vendor、vendor_gki 和 GKI。每组覆盖 390 个，按报告的 `evidence` 核对，两种无线配置跳过的文件互补，四组合计覆盖 392 个。`coverage` 是原厂清单的固定分类 | 复核[装载顺序](loading.md)、导出校验值、启动加载器选屏、保留内存与故障日志。完整手机配置在通用虚拟机停于高通固件调用，仍需设备证据 |
| B2 策略与签名 | [257a036 四个分区已重建复验](assembly.md#257a036-配套复验)。VINTF、各自公钥下的 AVB、校验树、纠错数据、混装反例及电脑恢复演练符合预期 | 额外严格编译仍失败。六组对照均与原厂有相同的 202 条诊断。待确认系统实际策略、设备认可的签名及独立恢复，禁止据此刷写 |

## 性能候选和暂缓项

| 项目与选择 | 依据与重新评估条件 |
| --- | --- |
| 已回移分组 PSI | [按开关分配](https://github.com/torvalds/linux/commit/e2ad8ab04c5cdfc8dc2f382c45d248ab01dee991)并[修正根组判断](https://github.com/torvalds/linux/commit/190ecb190a9cd8c0599d8499b901e3c32e87966a)。[三种启动方式](backport-vm.csv)验证全局通知及迁移。4 核虚拟机创建 1024 个空组时仅全局模式的 Percpu 增量从 1056 降至 288 KiB。真机内存与 LMKD 收益未测 |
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
