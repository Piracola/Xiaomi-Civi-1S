# Civi 1S 内核稳定性复核

本轮沿用 [5.4.302 基线](https://github.com/Piracola/android_kernel_xiaomi_sm8350/commit/3ef794938be970de06b7d8f80e2cc12df53c57fa)。[第一轮构建](https://github.com/Piracola/Xiaomi-Civi-1S/actions/runs/52060443212)只加入定时器修复，[第二轮构建](https://github.com/Piracola/Xiaomi-Civi-1S/actions/runs/52069014729)包含下面两项修复。历史镜像 `aac5cf9557` 未包含这些改动，本轮没有重建配套分区或操作手机。

## 修复和对照

[CPU 定时器](../patches/posix-timer-rcu.patch)　原函数在找到目标任务后，无论新定时器是否最早到期，都可能带着未释放的 RCU 读锁返回。只取用[同机型仓库](https://github.com/mseoje05-cell/civi1s/blob/b98ab4716073cfb668d4976c7b1fcdadded4c8b1/artifacts/kernel-fixes.patch)的定时器修复，保留已启用的电量计选项和面板 ESD 检查。[函数测试](../tests/posix_timer.py)覆盖三种时钟、线程和进程、两种起始嵌套深度、四种返回路径。修复前 36/48 次深度不平衡，修复后为 0/48。另在临时副本中分别模拟三个出口漏解锁、重复解锁、选错队列、错误更新到期缓存和把时钟节拍依赖设给错误的线程或进程，七项均被检出。

[触控自检](touch.md)　此前启用中断的回调返回 `-ENODEV`、面板测试返回 `-EIO` 和识别芯片超时 `-ETIMEDOUT` 都会让 `/proc/tp_selftest` 读回 1，容易误判面板损坏。芯片超时还会让 sysfs 显示 `Failed`。修复后 procfs 写入和 sysfs 读取均返回原始错误，随后读取 procfs 可以看到错误码文本。已完成的测试仍按原协议给出结论。[主机测试](../tests/touch_lifecycle.py)还检出两处错误被吞、重复启用 IRQ 和残留上次结果共四类回归。

## ARM64 运行对照

在 QEMU 6.2 的 `virt` 机器上，只给同一内核基线应用定时器补丁。用 Clang r416183b 分别构建基础调试配置和增开 LTO、CFI、影子调用栈、模块版本检查及 SELinux 支持的配置。两者都启用 `PREEMPT_RCU`、`PROVE_RCU` 和 `PROVE_LOCKING`，内核节拍均设置为 `CONFIG_HZ=250`。逐一启动 1、2、4 个虚拟 CPU，共六次。

每次[内核自带的定时器测试](https://github.com/Piracola/android_kernel_xiaomi_sm8350/blob/3ef794938be970de06b7d8f80e2cc12df53c57fa/tools/testing/selftests/timers/posix_timers.c)五行均显示 `[OK]`。另对三种 CPU 时钟各测进程和线程，分别先装入早到期和晚到期的定时器，再验证周期重装。每次逐个核对 60 个信号的来源与顺序，共 360 个。测试前后 `debug_locks` 均为 1，串口未见 RCU 或锁检查告警。

第二套配置的四核虚拟机在启动次级 CPU 时记录了一次 `NOHZ: local_softirq_pending 02`，发生在测试程序启动前。[内核在此处保留周期性时钟节拍](https://github.com/Piracola/android_kernel_xiaomi_sm8350/blob/3ef794938be970de06b7d8f80e2cc12df53c57fa/kernel/time/tick-sched.c#L948-L958)，[位掩码指向定时器软中断](https://github.com/Piracola/android_kernel_xiaomi_sm8350/blob/3ef794938be970de06b7d8f80e2cc12df53c57fa/include/linux/interrupt.h#L494-L500)。触发原因尚未确定。虚拟机没有 HyperOS 策略、SM7325 外设或手机启动链，无法据此判断整机能否启动。

裁剪配置时另发现两项编译依赖。移除 `CONFIG_SUSPEND` 后，[唤醒空闲 CPU 的代码](https://github.com/Piracola/android_kernel_xiaomi_sm8350/blob/3ef794938be970de06b7d8f80e2cc12df53c57fa/kernel/smp.c#L786-L800)引用未声明的挂起状态。开启网络而未选 `CONFIG_COMPAT` 时，[网络过滤器](https://github.com/Piracola/android_kernel_xiaomi_sm8350/blob/3ef794938be970de06b7d8f80e2cc12df53c57fa/net/core/filter.c#L87-L101)找不到 `compat_ptr`。四组手机配置均已启用这两项，本轮未改动这些路径。

## 整体验收

两轮共八个作业全部通过。逐份下载报告，核对压缩包 SHA-256、基线和移植提交。下表对应[同时包含两项修复的 841daa6927](https://github.com/Piracola/Xiaomi-Civi-1S/commit/841daa6927d2bc0554143c3a8e5c3b6d4c388f2030a18799dd9f68711ea42949)。编译日志确认生成了定时器和触控自检目标文件。每组对应原厂 392 个文件位置中的 390 个，另两个属于未选的无线型号。两种无线配置合计覆盖 392 个位置。本机使用 WCN6750。

| 配置与日志 | 独立模块数 | 正常启动装载检查 | 恢复模式装载检查 |
| --- | ---: | ---: | ---: |
| [modular-6750](https://github.com/Piracola/Xiaomi-Civi-1S/actions/runs/52069014729/job/160999295933) | 110 | 106 | 6 |
| [builtin-6750](https://github.com/Piracola/Xiaomi-Civi-1S/actions/runs/52069014729/job/160999296212) | 105 | 101 | 6 |
| [modular-6490](https://github.com/Piracola/Xiaomi-Civi-1S/actions/runs/52069014729/job/160999295913) | 110 | 106 | 6 |
| [builtin-6490](https://github.com/Piracola/Xiaomi-Civi-1S/actions/runs/52069014729/job/160999295707) | 105 | 101 | 6 |

与[此前成功构建](https://github.com/Piracola/Xiaomi-Civi-1S/actions/runs/51972729431)按相同配置逐组对比，最终的配置文件、含 14,466 个导出符号的 `Module.symvers`、设备树摘要文件逐字节相同。模块依赖、正常与恢复模式的装载计划、充电、无线、板级及音视频报告的检查结果一致。正常和恢复模式各自验证，模块有重叠。实际加载仍需同次构建的内核与模块，不能混用历史产物。

## 当时发现的风险与后续处理

[主线复核](runtime.md)记录此后对关机、充电、显示、Binder 和 NOHZ 的验证。上面的两轮构建未包含后续修复。

| 环节 | 仍未由离线结果证明的行为 |
| --- | --- |
| [显示与指纹](display.md) | 设备树有 K9E 面板及回退节点，启动时的实际选择未知。原厂触控到局部高亮的完整联动仍有缺口，需核对按下、取消及解锁后的亮度恢复。[异步息屏亮度写入](../tests/display_feature.py)发出后若无法确认结果，不会自动重发。[退出低功耗命令](../tests/panel.py#L472-L483)超时后则会在下一帧重试。 |
| [充电与温控](charger.md) | 部分 K8 充电标量回复没有事务编号。丢包后同属性请求可能持续返回 `-EAGAIN`，直至收到迟到回复或链路重建。直接按时间清空等待状态，会有把旧回复当成新请求结果的风险。 |
| [关机路径](assembly.md) | 本页测试版本的空助手可能让强制关机请求被当作已执行。后续主线已修复并在 ARM64 虚拟机验证。实机断电和 10 秒后备动作仍需独立确认。 |
| [系统后台冻结](https://github.com/Piracola/android_kernel_xiaomi_sm8350/commit/861247c4d305d9aa5f1c07badb562e385a1e7139) | 基线因旧系统的稳定性问题停用了 Binder 的冻结控制和冻结状态查询，对应两条未使用函数警告。[后续复核](runtime.md)确认了原厂系统服务如何处理状态查询失败，仍需检查实际后台行为。 |

本次还核对了 UFS 控制器别名和字符串返回值、触控宽度轴、自检互斥锁及指纹 GPIO 所属阶段。完整基线支持按别名找节点，非空 UFS 描述字符串返回正长度。触控回调已有互斥保护，指纹 GPIO 在打开设备时申请。未据此改写现有驱动。
