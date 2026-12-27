# HyperOS 系统服务、触控和显示

本页记录历史提交 `94a8258`。后续的 [Millet](millet.md)、[动态 VIP](scheduling.md)、[触控](touch.md)、[K9E 校准](display.md)与[回移清单](backports.md)已另行更新。

**还不能刷机。** 本轮从[上一轮主线](hyperos.md)的 `c778799` 继续，保留 HyperOS V816.0.12.0.ULPCNXM。普通 [5.4.302 qGKI](https://github.com/Piracola/android_kernel_xiaomi_sm8350/tree/3ef794938be970de06b7d8f80e2cc12df53c57fa) 增加了五处实现。前三处跑过 ARM64 虚拟机，触控和显示通过主机回调测试和交叉编译。没有操作手机，未为这版重新装配或签名分区。

| 原厂需求 | 本轮实现 | 尚未证明 |
| --- | --- | --- |
| [Binder 进程冻结](../patches/binder-freeze.patch) | 恢复两条控制命令，同一进程多个连接共用等待预算。失败时撤销临时状态 | 系统实际授权、媒体服务和后台应用切回 |
| [MI 内存回收](../patches/mi-reclaim.patch) | 按 MiB 请求回收匿名页，保留相机优先、交换余量和内存组保护 | 真机调用频率、前台延迟和耗电 |
| [ZRAM 内存扩展](../patches/zram-idle.patch) | 十轮空闲统计、限量写回、取消和相机页保护 | 原厂后端是否配置，文件系统、UFS 时延和磨损 |
| [S3908P 触控](touch.md) | 插拔电源、恢复或复位后按实际供电更新触控固件的抗干扰模式 | 真实中断下的同步、充电时误触和手工升级并发 |
| [K9E 屏下高亮退出](display.md#没有后续帧时的高亮退出) | 已确认点亮后撤销，缺少下一帧时仍可尝试一次匹配的退出序列 | 主动点亮、D0 个体校准、息屏亮度、原厂指纹认证 |

## 原厂调用与移植边界

**Binder。** [基线提交](https://github.com/Piracola/android_kernel_xiaomi_sm8350/commit/861247c4d305d9aa5f1c07badb562e385a1e7139)因其他设备的媒体问题停用了分发。同版 `services.jar` 的 `CachedAppOptimizer.updateUseFreezer` 受 `persist.sys.powmillet.enable` 影响，原厂属性为真时跳过常规缓存冻结。另一路 `ProcessList.killPackageProcessesLSP` 仍有对普通应用执行 `freezeBinderAndPackageCgroup` 的分支，等待 10 毫秒并可重试，缓存路径使用 100 毫秒。恢复命令不等于后台冻结服务已经运行。

同版 `plat_sepolicy.cil` 第 28370、28645 行对 `0x620e` 和 `0x620f` 有专门的授权和限制。[控制逻辑](../tests/binder_freeze.py)还要求调用者使用本进程打开的 `binder` 上下文、在初始 PID 命名空间且有效 UID 为 1000，并通过 `CAP_KILL` 检查。保留 SELinux 判定。先固定目标进程身份，再收集连接。排空期间拒绝新的同步请求，提交前复核成员和未完成事务。失败不发布冻结通知，已冻结的连接保留收件记录，提交后新连接继承状态。启用冻结时的等待参数上限为 1000 毫秒，排队和遍历另计。在检查后仍可能出现异步或出站事务，框架仍需复查。

**MI 回收。** 本机版本的 `miui-services.jar` 依据开关及内存条件（总字节数右移 30 位后小于 8）调用 `/sys/kernel/mi_reclaim/event`。从 `MiuiMemReclaimer.runGlobalCompaction` 核对到的输入为十进制 30、50、100 MiB。参考[小米回收实现](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/0091b8a2fe6600c7056a0c7f93e1e45af7492c3e/drivers/staging/mi-reclaim/mi_reclaim.c#L404-L445)，与相机共用有序工作队列。[启动脚本](https://github.com/gm-stuffs/xiaomi_zijin_dump/blob/46e85ebfda2745999995caa6fbf67489b56eb6a3/system_ext/etc/init/init.miui.ext.rc#L280-L284)将事件节点交给系统用户，原厂策略允许系统服务写入对应类型。按请求限制扫描页数，每批至多 4096 页，最小受理间隔 3 秒，500 毫秒为软时限。成功受理不保证回收足额。

首次试验在冷文件页较多时回收 0 页。原扫描权重取整后不再分配匿名页预算。[修正](../tests/mi_reclaim.py)仅对 MI 请求选择匿名页，先检查有效交换意愿、可用空间和内存组约束，文件页与匿名页分别留出 314572 页和计数偏差余量。另为每个可能的 CPU 预留一批交换槽，四核来宾的 MI 和相机混合回收阈值分别为 128256 和 51456 页。没有把相机录像或普通内核回收改成只扫匿名页。

**ZRAM。** `system_ext` 的 `ExtendMImpl` 和 `lib64/libvoldimpl.so` 会读取 `idle_stat`，使用 `idle 最大页数 [最少轮数]`。见到的上限包括 5000、3000、2000 页，最少轮数包括 10、8、5。即使原厂属性启用 ExtM，仍需服务允许且已设置后端。补丁不设置后端。仅在 ARM64、4 KiB 页和开启写回的配置启用扩展。十列用九个空格分隔，末列后直接换行。压缩后严格大于 2048 字节的合格页才计入，十轮饱和。读取或替换会重置计数，普通 `idle` 保留原有压缩率范围。

[写回测试](../tests/zram_idle.py)覆盖参数、配额和取消。限额按提交的 I/O 预扣，已发出的请求即便失败也可能写过后端。扩展路径源页读取失败返回 `-EIO`，`SIGUSR1` 可停止后续写回。按原厂 `init.miui.cameraopt.rc` 第 74 行设置的内存组软限制标记识别相机页，计入统计但排除写回。未添加无调用依据的 `new` 或 `new_stat`，未放宽节点权限。只验过串行重置，重置与更换后端或重新设容量并发仍需单独评估。

**触控与高亮。** [供电测试](../tests/touch_supply.py)检查动态配置 `0x07` 的写入、去重、失败重试和解绑。复审发现两种漏发，分别发生在连续显式复位和控制器自发报告撞上辅助任务退出时。驱动在显式复位成功后重采，辅助线程清除任务标记后复核待处理请求，中断侧与辅助线程用内存屏障保证交接。触控共享结构有改动，核心和辅助模块须同批构建。原厂动态配置表只证实 2、3、9 对应的固件命令，未猜测 Active、Aim 映射。

[面板测试](../tests/panel.py)覆盖发送中撤销、旧任务遇到新请求、没有下一帧、锁竞争和失去电源状态。后台仅在会话、面板、电源、亮度和 DMA 都可确认时才发送已有退出序列。250 毫秒限制发送前的重查时间，实际亮斑可能持续更久。触控中断不直接写屏，也不生成指纹就绪或认证结果。

## ARM64 运行证据

[逐轮记录](framework-vm.csv)收录 34 次运行，包括开发中 6 次失败、1 次超时和后续复测。每行列出内核、配置、来宾文件系统和原始日志的 SHA-256。测试使用 QEMU 6.2 的 virt 机型、Cortex-A53 和 4 KiB 页。除联合冻结使用两核外，其余均为四核。内核启用了 CFI 和锁依赖检查，没有加载手机 SELinux 策略、原厂应用或硬件固件。来宾没有外接磁盘或网卡。检查数含测试环境和 I/O 断言，不能折算为独立功能数。

**Binder 对照。** 对照与补丁组使用相同的来宾、配置和协议版本 8，各启动三次。对照组两条命令均返回 `EINVAL`。补丁组三次各通过 851 项工作进程检查，验证错误调用者、另一个连接有待处理事务、信号中断、成员变动、通知、退出、冻结后新开连接和三个连接反复冻解。请求等待 10 毫秒时，第二个连接未排空，实测 14 至 18 毫秒后返回 `EAGAIN`，没有残留部分冻结。排空成功但中途新增连接也会回滚。再换用含最终 ZRAM 修改的内核 `1f19adc7`，三次结果相同。

**联合冻结。** 在同一内核上另做三次启动。测试程序先准备控制文件，再以 UID 1000 和有效能力 `CAP_KILL` 运行。9 轮均先冻结两个 Binder 上下文，此时心跳仍增长。随后冻结 cgroup v2，确认内核报告已冻结，心跳在 85 至 86 毫秒内保持不变。先解冻 Binder，再解冻进程组，心跳恢复，原 Binder 和 HwBinder 连接均可完成请求和回复。另做 6 次待处理事务反例，100 毫秒请求在 101 至 106 毫秒后返回 `EAGAIN`，没有冻结通知，心跳继续增长。未验证 Android 实际权限或调度顺序。

**回收对照。** `mi2-3` 至 `mi2-6` 共 1760 项检查。8 类限制条件的 26 次测试均未扫描，包括无交换空间、余量不足、交换意愿为零以及内存组保护。16 个独立正例回收并完整读回 30753 页。加上 8 次取消或相机抢占，50 次受理累计换出和换入各 31425 页。正例工作线程耗时 499.951 到 509.509 毫秒。刚读回时进程的交换统计有延迟，最后均归零。四轮逐页核验了 1336 MiB 匿名映射和 1264 MiB 合成稀疏文件。

**写回对照。** 早期 `z1-c` 的两个并发写入者竞争最后一份额度时，一个未写页丢了空闲轮数，实际保留 16 页。修正为在提交前统一扣减额度，并保留未提交页的空闲状态。最终 `z3-a` 至 `z3-c` 每次通过 8295 项检查和 358 次整页比较。18 轮各有 24 个合格页、7 页额度，全部准确保留 17 页。还核对了 2047、2048、2049 字节边界、统计饱和、信号取消和无后端拒绝。源页读取故障由主机测试覆盖。

**组合验证。** 同一内核 `1f19adc7` 在独立启动中把匿名页实际换出到 ZRAM，再写入 32 MiB 虚拟内存盘。两组页的所属内存组均在换出后反转标记，验证选择依据是换出时记录的页属性。下表的相机组由合成内存组模拟，未启动相机。

| 来宾 | 普通组换出 | 后端写入和读回各 | 相机组换出 | 相机组合格页 | 相机组后端读写 | 最终换出和换入各 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| cross-2 | 1717 | 1288 | 1718 | 1289 | 0 | 3435 |
| cross-3 | 1686 | 1265 | 1333 | 1000 | 0 | 3019 |

`cross-3` 通过 1275 项检查。要求至少三轮时前两轮未写入，第三轮先写 17 页，剩余 6 页额度用尽后返回 `EIO`，重试未越额。补充配额后全部合格普通页均写回并读回。原进程核对了 342016 页匿名数据和整个稀疏文件。交换停用后仅余 4 KiB 交换头。禁用配额再重置后 `idle_stat` 返回 `EINVAL`，剩余额度数值仍保留，另行清零并复核。

**测试中发现的问题。** `hot-pilot` 超时。早期 `mi2-2` 以瞬时全局文件页数作为读回判据，后续改为直接检查所有合成页，同时记录全局计数。`cross-1` 在换出 1749 页后记录到文件页计数增加 1 页。复测在采样前排空待入队页，保留严格相等断言与逐页检查。`z0-a` 的合成输入未产生目标压缩长度，校准输入后重跑。部分对照与补丁组启动时都有 `NOHZ: local_softirq_pending 02`。Binder 早期测试还出现过来宾 PID 1 退出和未导出头文件导致的命令长度错误。最终使用独立监督进程和内核导出的 UAPI，联合冻结预跑时来宾还漏读了两条事务完成通知，正式三轮已逐条读取。早期 Binder 调试和完整手机配置试启动单独记录，不计入表内次数。

## 离线构建与反例

[第一批四组](https://github.com/Piracola/Xiaomi-Civi-1S/actions/runs/52107167085)验证 MI 回收和 Binder，补齐 ZRAM、触控和高亮退出后另跑[完整主线](https://github.com/Piracola/Xiaomi-Civi-1S/actions/runs/52108872299)。[逐作业记录](framework-builds.csv)使用各自提交、版本串和产物摘要。

| 主线作业 | 模块 | 导入核对 | 导出核对 | 正常装载 | 早期装载 | 恢复装载 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| [模块版 WCN6750](https://github.com/Piracola/Xiaomi-Civi-1S/actions/runs/52108872299/job/161126953092) | 110 | 6429 | 1001 | 106 | 1 | 6 |
| [内置版 WCN6750](https://github.com/Piracola/Xiaomi-Civi-1S/actions/runs/52108872299/job/161126953436) | 105 | 5447 | 944 | 101 | 0 | 6 |
| [模块版 QCA6490](https://github.com/Piracola/Xiaomi-Civi-1S/actions/runs/52108872299/job/161126953537) | 110 | 6453 | 1001 | 106 | 1 | 6 |
| [内置版 QCA6490](https://github.com/Piracola/Xiaomi-Civi-1S/actions/runs/52108872299/job/161126953453) | 105 | 5471 | 944 | 101 | 0 | 6 |

[原厂清单](stock-manifest.csv)中 vendor 111 个位置，vendor_boot 1 个，GKI 45 个，boot 5 个，vendor_gki 230 个。每组匹配 390 个，另两个位置属于另一种无线芯片。四组合计覆盖全部 392 个位置，装载阶段有重叠。覆盖只表明找到了对应源码产物或内置证据。手机使用 WCN6750，QCA6490 只做编译对照。

已逐一核对两批 8 个作业的状态、提交和报告压缩包摘要。编译日志未见警告。与上一轮同配置相比只增加了 `CONFIG_MI_RECLAIM=y`，两种方式合并的设备树、模块依赖和装载顺序未变。每组内核导出表 14467 行，`module_layout` 为 `0xef2c4a24`。本地两组与对应主线报告相比各有 6 行次序不同，按完整记录排序后一致。表中导出核对只统计独立模块。

本地对同一提交另编两个 WCN6750 版本，分别生成 110、105 个独立模块。[主机回归](../.github/workflows/compat.yml)之外，给 Binder、MI 回收、相机回收、ZRAM、触控供电、面板和显示功能测试中的 C 代码增加 ASan 与 UBSan，七组均通过。从两个 ARM64 版本核对到供电查询、接触上报、撤销排队、后台退出及关机停止的调用。两种形态中共 11 份 ELF 的调试信息都显示 `syna_tcm_hcd` 为 3360 字节，138 个成员的布局一致。

**不能混用新旧模块。** `syna_tcm_add_module` 的 CRC 从 `0x12628a79` 变为 `0x8ccf5fb2`。用[现有 ELF 检查](../tests/verify_inventory.py)分别核对上一轮和本轮的真实触控模块。各自匹配自己的版本和导出表时全部通过。保留各自版本串，只交叉使用对方的导出表，两个方向都在模块版拒绝了 6 个中的 5 个，内置版的 4 个辅助模块全部被拒绝。SPI 模块没有引用该符号。

**完整手机配置启动未通过。** 取前一轮 `db83d6169e` 与本轮 `94a8258af8` 的 WCN6750 模块版和内置版，使用相同 QEMU virt、1 GiB 内存和测试文件系统，四次都在 `scm_mem_protection_init_do+0x134/0x13c` 处发生内核异常，未进入用户空间。QEMU 退出码虽为零，串口日志明确记录了 panic。通用虚拟机缺少对应高通固件环境。保留原有保护初始化，专用来宾通过不能作为手机开机证据。

## 尚未移植的部分

**Millet。** 原厂三种监控进程与 Greeze 服务还需独立交互。同版 ARM64 发送和上报含消息头分别为 96、160 字节，32 位库对应 64、112 字节。协议号为 29，内核版本变量初值为 1。能对上[头文件](https://github.com/EndCredits/android_kernel_xiaomi_sm8350-miui/blob/6cb9f5a9edc161abda546ee23c8f8ba741655746/drivers/mihw/millet/uapi/millet.h)并不能证明跨位宽或运行时兼容。

原厂使用五种 Binder 状态。[同平台候选](https://github.com/EndCredits/android_kernel_xiaomi_sm8350-miui/blob/6cb9f5a9edc161abda546ee23c8f8ba741655746/drivers/mihw/millet/binder_gki.c#L121-L156)只发两种汇总，依赖本基线缺少的回调。[Pipa 修改](https://github.com/utziacre/android_kernel_xiaomi_pipa/commit/5d6f13fbdaaf28a83be116fd7abb74a8bddeca45)只调整协议号。[小米另一套实现](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/0b426219a9a24b56c1593ebc84edb8a3f3b897b0/xring-modules/drivers/mihw/millet/binder_gki.c#L128-L255)也没有启用完整明细。[Sweet 的钩子](https://github.com/Chrizz100/veux-nongki-universal-kernel/blob/e8c3b928aa31e2fe5009ea096fbaa2a14c1aef81/sweet/patches/0003-millet-hooks.patch#L123-L191)有五种状态，但来自[其他机型的逆向重建](https://github.com/riarumoda/android_kernel_xiaomi_sm6150/commit/29178618cb362a4494ef353a6f91f9d543d57f2b)，[接收方登记字段](https://github.com/Chrizz100/veux-nongki-universal-kernel/blob/e8c3b928aa31e2fe5009ea096fbaa2a14c1aef81/sweet/millet/driver/millet_core.c#L301-L332)不同。三个监控进程、系统服务和 PowerKeeper 的注册、退出清理及重连时的授权尚未完全核实。未开放协议或模拟握手。

**MIGT。** 同版系统服务可向 `mi_viptask` 写入最多三个线程号及持续时间。内核按 250 Hz 计时，零值采用 30 个时钟节拍，上限 15000 个节拍。`libboost.so` 另有 `/dev/migt` 的渲染线程事件。[小米公开调度文件](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/0091b8a2fe6600c7056a0c7f93e1e45af7492c3e/kernel/sched/migt_sched.c)只有一个换行符。[Sweet 的关键回调](https://github.com/Chrizz100/veux-nongki-universal-kernel/blob/e8c3b928aa31e2fe5009ea096fbaa2a14c1aef81/sweet/migt/migt.c#L91-L93)为空，[第二条命令](https://github.com/Chrizz100/veux-nongki-universal-kernel/blob/e8c3b928aa31e2fe5009ea096fbaa2a14c1aef81/sweet/migt/migt.c#L643-L689)改变频率上限。[Pipa 的解析](https://github.com/madx1601-del/vega_kernel_pipa/blob/5f2d6710d23a3a06b6b1e878276480e6f969a06f/drivers/misc/migt.c#L690-L735)丢弃传入的时长，[帧事件条件](https://github.com/madx1601-del/vega_kernel_pipa/blob/5f2d6710d23a3a06b6b1e878276480e6f969a06f/drivers/misc/migt.c#L430-L476)也与本机调用不符。仍缺线程退出、过期与 WALT 调度结果的完整证据，未改 CPU 亲和性。

**其他差异。** 启动回收的 `/proc/global_reclaim` 使用页数，RTMM 的同名节点另有以逗号分隔的输入。没有把两者直接互接。长按电源键的面板挂起回调缺少安全调用时序。充电与温控、UFS、无线、相机和音频的硬件待办仍见[上一轮记录](hyperos.md)与[逐项清单](driver-progress.csv)。

## 实机前置条件

用同版原厂 10 份 CIL 复核，文件摘要和历史配套验收一致。ODM 的三个预编译策略摘要均未匹配相应分区，[Android 选择预编译策略的条件](https://source.android.com/docs/security/features/selinux/build)未满足。映射为 30.0，分别按策略版本 30 和 33 做额外严格编译，均出现 202 条 `neverallow` 失败诊断，输出一致。没有关闭检查。这是对原厂输入的额外静态检查，不能据此断言实机启动一定失败，亦没有证实新内核下的服务实际获权。

先对同一提交的模块和分区重新装配，核实签名、设备状态和[独立恢复条件](assembly.md#恢复与实机准入)，再由机主确认。获准后先看早期显示、存储、温度和充电，接着检查息屏唤醒、刷新率切换、指纹取消和插拔时触控。系统服务优先观察原厂后台切回、音视频播放、通话和录像，核实 Binder 错误、冻结后恢复、写回次数与实际延迟。发现持续高亮、热异常、存储错误或媒体服务反复重启即停止。
