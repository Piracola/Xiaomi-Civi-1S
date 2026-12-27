# Civi 1S 的后台冻结通知

HyperOS 的 Greeze 在用户空间决定何时冻结和解冻应用。[Binder 冻结与进程组](framework.md#arm64-运行证据)执行控制，[Millet](../drivers/zijin/millet.c)把等待中的通信和唤醒线索送给服务。收到一个事件不等于应用已解冻。**还需验证真机上的服务登记、判断与执行。**

## 本机接口和授权

核对国行 V816.0.12.0.ULPCNXM 的 `libmillet_comm.so`、`libmiui_service.so`、[三个监控进程](https://github.com/gm-stuffs/xiaomi_zijin_dump/blob/46e85ebfda2745999995caa6fbf67489b56eb6a3/system_ext/etc/init/init.milletmonitor.rc#L27-L50)及[同代头文件](https://github.com/drawmenn/android_kernel_xiaomi_sm8350_star/blob/4297757f1dc33fca6165cd4498f177048f51cf22/drivers/mihw/uapi/millet.h)。本机 ARM64 使用 Netlink 29、第一版[消息格式](../drivers/zijin/millet_wire.h)。含头部的请求为 96 字节，事件为 160 字节。发出的保留字段置零。拒绝不符长度及兼容模式请求。

内核分别核对当前进程和打开套接字时的凭据、SELinux 域、命名空间、内核附带的身份和端口。SIG、BINDER、PKG 三类监控要求 UID 0 和 `millet` 域。控制命令要求 UID 1000 和 `system_server` 域。一个套接字只能占用一个角色。保留已认证套接字的引用直至投递结束，旧端口被复用时不重新按号查找。控制端退出清除订阅，单独重启接收端保留订阅。

监控端回执入队后才生效。先启动的控制端可以等齐三个监控进程。若发送失败时另有登记完成，内核核对同一控制请求后向当前接收端补发一次。再次失败保留请求，等待下一次登记或控制命令。控制端换代或新请求已到达时，旧错误不能恢复旧请求。

同版 `system_ext` 的文件标签和 CIL 声明了 `millet_exec`、进程转换与 Netlink 权限。摘要不匹配的 ODM 预编译策略中缺少这些类型和 `sysfs_migt`。两者都不能证明真机当前加载了哪份策略。PowerKeeper 另有直接调用线索，其共享域 `system_app` 无法单凭域名识别该应用，暂未为其增加控制权。

## 事件和证据

| 路径 | 已接通的范围 | 限制 |
| --- | --- | --- |
| [Binder](../patches/millet-binder.patch) | 对每个存活的 Binder 上下文检查进程待办 3、线程待办 2、事务中 4，锁外报告明细，最后发空闲 0 或忙碌 1。另接异步缓冲告警、事务、回复与等待路径 | 查询是快照。发送前后仍可能变化，不能作为冻结成功证明 |
| [信号](../patches/millet-hooks.patch) | 冻结目标的 KILL、TERM、ABRT 和 QUIT。发送路径成功时通知 | 忽略或合并也可能返回成功，无法据此推断进程一定退出 |
| TCP | 至多 64 个应用 UID，IPv4 与 IPv6 本地收包且已有匹配套接字。成功上报后消耗一次订阅，失败或并发重新订阅保留资格 | 无法识别套接字时放行数据包且不报告。未测实际推送耗电与延时 |

[主机测试](../tests/millet.py)覆盖 24 种启动顺序、错误身份与报文、释放和重绑、队列满、分配失败及回执交错。旧版在交错反例丢失重试，修订后通过。[Binder 测试](../tests/millet_binder.py)检查五态、对象寿命和异常分支。

[ARM64 记录](backport-vm.csv)中 v4 的三次 IPv4 和三次 IPv6 启动每次重绑 12 轮，核对 72 条报告及 58 次应静默场景。普通环回负例为 65 条与 52 次。七次均进行了两轮真实 Binder 五态查询，来宾使用专门的强制模式测试策略和虚拟网卡。队列满与分配失败只做了主机故障模拟。一次 IPv6 启动在进入 `/init` 前出现 `NOHZ: local_softirq_pending 02`，另一次无协议对照也有同类记录，原因未定。

试机时先确认三个进程、域、协议与回执，再核对 Greeze 服务决策、进程组和 Binder 状态。分别观察锁屏推送、同步调用、音频播放、切回前台及服务重启。若解冻不完整、通知丢失或服务反复重启，应停止验证并保存原始时间线。
