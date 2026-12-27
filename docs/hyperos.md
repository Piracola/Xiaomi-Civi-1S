# HyperOS 驱动与内存回收

> 此页记录的是 `db83d6169e`。后续[系统服务与驱动移植](framework.md)已更新 Binder 冻结、MI 回收、ZRAM 写回、触控供电和缺帧时的高亮退出。下文保留当时的测试结论。

从[上一轮验收](runtime.md)的 `ab0bbd2` 继续，目标为 Civi 1S、原厂 HyperOS V816.0.12.0.ULPCNXM 和[普通 5.4.302 qGKI](https://github.com/Piracola/android_kernel_xiaomi_sm8350/tree/3ef794938be970de06b7d8f80e2cc12df53c57fa)。本轮只在电脑上运行，未操作手机、重建配套分区或验证实机启动。**暂不可刷。**

## 驱动进度

| 项目 | 已实现和已检验的行为 | 尚需确认 |
| --- | --- | --- |
| [显示与屏下指纹](display.md) | 提供版本、正常背光和亮度副本查询。提交帧须匹配局部高亮请求编号，完成传输并收到新的主编码器同步信号才允许报就绪。配对的抬手阻止旧帧报就绪 | 原厂会话如何驱动主动点亮、D0 个体校准和实测亮度。点亮命令在途时抬手仍需后续帧才能关灯 |
| [S3908P 触控](touch.md) | 复位后核对三项动态配置和 96 字节握持区。模拟按下、重复移动、禁用、移除及换会话，旧接触不能撤销新请求 | 真实中断与唤醒，Active 当前值、写入与复位，Aim 固件映射 |
| [K8 电源与充电](charger.md) | 异步上报主屏状态，读取电量时检查链路状态并记录样本序号。核对原厂 48 项请求和 50,005 组电量输入，检出 23 个故障变体 | GLINK 没有事务号，迟到的同属性回复仍可能碰上新请求。需测断线、温控和低电量 |
| [UFS 诊断](ufs.md) | 申请电源引用前和各次描述符查询前核对状态，拒绝全空白标识。主机测试覆盖 24 项，检出 8 个故障变体 | 无法撤销已发送的命令。仍需核实关机标记的真实调用和休眠并发 |
| [系统回收](../patches/reclaim-pages.patch)与[相机回收](../patches/camera-reclaim.patch) | 按原厂脚本接入页数请求和录像、加速两种预设，执行 ARM64 虚拟机对照 | 实机授权、写回等待、后台切回和持续录像流畅度 |

[面板测试](../tests/panel.py)检查旧请求、过期帧、缺中断、主编码器变化、发送失败和抬手竞争。[触控测试](../tests/touch_input.py)区分实际输入路径与诊断缓冲区。两组分别检出 21 个故障变体。触控通知只传递接触状态，不代替系统会话、指纹识别或原厂认证。未把未经确认的通用显示命令接入硬件写入。

## 原厂调用和回收保护

[同版启动脚本](https://github.com/gm-stuffs/xiaomi_zijin_dump/blob/46e85ebfda2745999995caa6fbf67489b56eb6a3/vendor/etc/init/hw/init.target.rc#L594-L607)与本地原厂文件的 SHA-256 一致。[页数入口](../tests/reclaim_pages.py)仅接受正十进制页数，不能超过总内存页数。只接受偏移为 0 的写入，成功后直接续写会被拒绝。同步调用可能等待，成功不保证回收足额。与相机批次竞争时可返回 `-EBUSY`。

[相机入口](../tests/camera_reclaim.py)只接受两条已核对的完整八字段配置。录像先按文件页、再按混合模式分别请求 200,000 页，加速只按混合模式请求 400,000 页。每批最多请求 4,096 页，每阶段累计扫描请求上限为该阶段目标的两倍。12 秒软时限包含排队和两个阶段，无法强制中断已经开始的等待。取消、冻结、普通内存区未达到高水位或保护条件不满足会停止或跳过回收。受理请求后也可能回收零页。

[小米原实现](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/0091b8a2fe6600c7056a0c7f93e1e45af7492c3e/drivers/staging/cam-reclaim/cam_reclaim.c#L79-L100)在文件模式看 `Cached`，混合模式检查匿名页与交换余量。本移植还限制文件页队列总量。内核把部分增减暂存在[每个 CPU 的有符号 8 位计数](https://github.com/Piracola/android_kernel_xiaomi_sm8350/blob/3ef794938be970de06b7d8f80e2cc12df53c57fa/include/linux/mmzone.h#L363-L367)中，[全局读数](https://github.com/Piracola/android_kernel_xiaomi_sm8350/blob/3ef794938be970de06b7d8f80e2cc12df53c57fa/include/linux/vmstat.h#L187-L197)会有延迟。因此在单内存节点上，文件页与匿名页分别为活跃和非活跃两项统计预留每个可能 CPU 共 256 页。4 KiB 页、四核条件下，批次判定门槛各提高 4 MiB。六种 CPU 数的边界测试检出 7 个故障变体，包括低于阈值一页时的无符号减法下溢。其他任务可以同时回收，全局缓存没有绝对下限。

## ARM64 虚拟机对照

[六次测量](hyperos-vm.csv)使用相同的 QEMU 6.2 `virt`、四核 Cortex-A53、1 GiB 内存和相同测试程序。两版均用同一虚拟机配置，开启锁检查、RCU 检查、CFI、SELinux、内存控制组和手机配置中的匿名页平衡选项。挂载只读的合成 ext2，顺序读取 152 MiB 测试文件。阶段结束后从用户空间读 `/proc/sys/vm/stat_refresh` 汇总统计。

| 阶段结束后的读数，单位 KiB | 修正前 `d775a1eb72` | 修正后 `db83d6169e` |
| --- | ---: | ---: |
| 录像，活跃与非活跃文件页之和 | 104,724–104,732 | 108,804–108,824 |
| 加速，活跃与非活跃文件页之和 | 104,600–104,772 | 108,780–108,808 |
| 两种请求的 `Cached` | 105,340–105,548 | 109,420–109,576 |

每次虚拟机内的 92 项检查均通过。另行比较上表，旧版六个文件页读数均低于 104,800 KiB，新版六个均高于该值。修正后的加速读数仍低于批次判定门槛 108,896 KiB，差 88–116 KiB。原厂检查的 `Cached` 两版均高于该值。旧版 3 次中 2 次、新版 3 次中 1 次启动早期出现[以前也能复现的 NOHZ 提示](runtime.md#arm64-虚拟机与原厂对照)，未见锁检查报错。

无交换空间时，加速请求回收 0 页，录像仍回收文件页。再开启 320 MiB ZRAM，匿名页不足时加速请求仍回收 0 页。写入 248 MiB 匿名内存后，混合回收起效。这六次加速前后可用交换空间没有净变化，不能单靠释放页数断定发生过换页。

初版虚拟机未启用 `madvise`，冷页测试返回 `ENOSYS`。按手机配置补齐该系统调用、VM 事件计数等选项后，用最终源码另做三组验证。

| 追加验证 | 实际观察 |
| --- | --- |
| 冷页换出与读回 | 用 `MADV_COLD` 标记匿名内存。三次系统级换出与换入增量逐次相等，分别为 3,181、3,181 和 3,165 页。每次核对 63,488 页的首字节标记。虚拟机普通用户未获准操作回收节点 |
| 取消与竞争 | 三次共 24 轮，重复触发、重配和并发页数请求均返回忙。轮流取消或禁用再恢复，三次均能完成下一轮回收 |
| 受保护的进程组 | 在 cgroup v2 下先后设 192 MiB 的 `memory.min` 和 `memory.low`。三轮对照中，保护期间文件页数保持不变，解除后文件页数均下降 |

追加的虚拟机配置未开启 ZRAM 写回，换页结果只覆盖内存压缩交换。冷页与取消测试各有一次启动早期出现上述 NOHZ 提示。

**手机配置的启动对照**　旧版 `3f5a429495` 和本轮 `db83d6169e` 的WCN6750 完整模块版内核，在同一通用虚拟机中均于 `scm_mem_protection_init` 调用高通固件时异常，未进入用户空间。未跳过保护初始化。上表测的是虚拟机专用配置，不能推断手机开机、真实换页时延或续航。

## 暂缓的系统功能

**后台冻结**　[同版服务脚本](https://github.com/gm-stuffs/xiaomi_zijin_dump/blob/46e85ebfda2745999995caa6fbf67489b56eb6a3/system_ext/etc/init/init.milletmonitor.rc#L1-L29)包括 v1 和 v2 两条路径。分别启动三次 ARM64 虚拟机，每次把有心跳计数的测试进程迁入冻结组，等内核确认冻结，检查 80 毫秒内计数不变，再移出并确认计数增长。两种接口各完成 36 次，非法状态写入均被拒绝。测试没有运行任何原厂程序。

**Binder**　同版原厂内核有两条 Binder 冻结命令的分发路径，[基线关闭了入口](https://github.com/Piracola/android_kernel_xiaomi_sm8350/commit/861247c4d305d9aa5f1c07badb562e385a1e7139)。上述六次启动均读到 Binder 协议版本 8。子进程活动时，父进程发起的查询和冻结都返回 `-EINVAL`。单独抽取旧分支做主机模拟时，同一进程的第二个上下文仍有未完成事务，调用返回 `-EAGAIN`，第一个上下文仍被冻结。保留基线条件，仍需核实服务授权、多上下文回滚和退出并发。

**Millet 监控**　原厂启用 `CONFIG_MILLET`，本地同版 product 属性指定 Netlink 协议 29。目标两种 WCN6750 构建均未找到对应配置和符号。另一次虚拟机探测可以创建普通 Netlink 套接字，协议 29 返回 `EPROTONOSUPPORT`，没有发送消息。[同平台公开实现](https://github.com/EndCredits/android_kernel_xiaomi_sm8350-miui/blob/6cb9f5a9edc161abda546ee23c8f8ba741655746/drivers/mihw/millet/uapi/millet.h#L4-L7)的协议号吻合，但依赖目标基线没有的 [Binder 回调](https://github.com/EndCredits/android_kernel_xiaomi_sm8350-miui/blob/6cb9f5a9edc161abda546ee23c8f8ba741655746/drivers/mihw/millet/binder_gki.c#L262-L265)和[信号回调](https://github.com/EndCredits/android_kernel_xiaomi_sm8350-miui/blob/6cb9f5a9edc161abda546ee23c8f8ba741655746/drivers/mihw/millet/millet_sig.c#L75)。不能只注册协议号就认定系统服务可用。

**调度与内存扩展**　原厂和目标均启用 WALT 与 ZRAM 写回。原厂另启用 MIGT，但[公开调度文件](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/0091b8a2fe6600c7056a0c7f93e1e45af7492c3e/kernel/sched/migt_sched.c)只有一个换行符。启动脚本中的权限设置无法证明具体调度请求。[原厂脚本](https://github.com/gm-stuffs/xiaomi_zijin_dump/blob/46e85ebfda2745999995caa6fbf67489b56eb6a3/system_ext/etc/init/init.miui.ext.rc#L280-L284)会修改通用回收事件文件的属主。`MI_RECLAIM`、启动回收和小米 ZRAM 跟踪仍缺少完整调用约定。原厂未开启 `MIMISC_MC`，不凭相机脚本中的路径增设 `memory.cache` 或 `zram_writeback_control`。

**电源键与显示**　长按电源键的面板挂起回调仍缺乏时序和执行上下文证据，未改动硬件复位与温控保护。专用局部高亮请求、通用显示命令、屏下指纹会话与面板校准的依据见[显示记录](display.md#尚缺少的原厂接口)。

## 四配置构建与核验

[系统服务分支](https://github.com/Piracola/Xiaomi-Civi-1S/actions/runs/52089374584)、[帧同步合并](https://github.com/Piracola/Xiaomi-Civi-1S/actions/runs/52090208409)、[抬手与校准检查](https://github.com/Piracola/Xiaomi-Civi-1S/actions/runs/52091471657)、[回收余量修正](https://github.com/Piracola/Xiaomi-Civi-1S/actions/runs/52093482442)共四批 16 个作业全部成功。逐份下载并核对了压缩包摘要、作业状态、源码提交、内核版本和模块依赖。[构建记录](hyperos-builds.csv)保存各批作业编号和 SHA-256。下表对应[最终代码 `db83d6169e`](https://github.com/Piracola/Xiaomi-Civi-1S/commit/db83d6169efcc19ebe0c23d79a1816b24af45d2c85557a576b3310cb24e317e9)。

| 形态与作业 | 独立模块 | 正常装载 | 早期装载 | 恢复装载 | 原厂位置 |
| --- | ---: | ---: | ---: | ---: | ---: |
| [模块版 WCN6750](https://github.com/Piracola/Xiaomi-Civi-1S/actions/runs/52093482442/job/161077502296) | 110 | 106 | 1 | 6 | 390 |
| [内置版 WCN6750](https://github.com/Piracola/Xiaomi-Civi-1S/actions/runs/52093482442/job/161077502340) | 105 | 101 | 0 | 6 | 390 |
| [模块版 QCA6490](https://github.com/Piracola/Xiaomi-Civi-1S/actions/runs/52093482442/job/161077502253) | 110 | 106 | 1 | 6 | 390 |
| [内置版 QCA6490](https://github.com/Piracola/Xiaomi-Civi-1S/actions/runs/52093482442/job/161077501996) | 105 | 101 | 0 | 6 | 390 |

本机使用 WCN6750。每组跳过另一种无线芯片的两个位置，合并去重覆盖[原厂清单](stock-manifest.csv)全部 392 个位置。各装载阶段有重叠，数字代表离线依赖检查。4 个未被请求的模块未加入装载目录。与[上一轮](https://github.com/Piracola/Xiaomi-Civi-1S/actions/runs/52075236269)同配置相比，配置只增加 `CONFIG_CAM_RECLAIM=y`，设备树摘要、模块依赖和装载顺序不变。

每组导出表保留原有 14,466 条记录，新增 `k9e_fod_contact`，CRC 为 `0xcc849a99`，`module_layout` 仍为 `0xef2c4a24`。[模块测试](../tests/verify_modules.py)检查模块版的强引用及 CRC，内置版检查提供者为 `vmlinux`。本地还复编了两种 WCN6750 配置，在内置版最终内核中确认触控上报和抬手函数均直接调用该通知。两版本地导出表各有 6 行位置与对应 CI 报告不同，按完整记录排序后 14,467 行全部相同。版本串与产物哈希应分开使用。

每个 CI 作业均保留两条基线 Binder 未使用函数警告。虚拟机专用构建另有页表函数未使用和 `__next_node_in` 静态符号提示。

## 后续实机验证

先为同一提交核对配套分区、签名、系统兼容性、设备当前状态和独立恢复材料，满足[实机准入条件](assembly.md#恢复与实机准入)后再由机主决定。首次验证优先确认早期显示、存储和温控，再按亮屏、息屏和不同刷新率检查抬手撤销、亮斑退出及原厂指纹流程。随后检查插拔充电、休眠恢复、Wi-Fi、音频和持续录像，并记录回收耗时、换页和后台切回表现。
