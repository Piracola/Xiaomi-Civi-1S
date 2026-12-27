# Civi 1S 动态 VIP 唤醒选核

[33e32b2](https://github.com/Piracola/Xiaomi-Civi-1S/commit/33e32b2818bb2a33db66666f388f97486bec017b6783fcc48c78eec50d885733) 在普通 5.4.302 qGKI 上实现了 HyperOS 的短期线程选核提示。[补丁](../patches/migt-vip.patch)默认关闭 `CONFIG_MIGT_VIP`，由 zijin 配置选中。提示只影响 WALT 唤醒选核的空闲 CPU 偏好和簇搜索起点，不保证选中某个 CPU。

## 原厂依据

国行 V816.0.12.0.ULPCNXM 随附的 [miui-services.jar](https://github.com/gm-stuffs/xiaomi_zijin_dump/blob/46e85ebfda2745999995caa6fbf67489b56eb6a3/system_ext/framework/miui-services.jar) 的 SHA-256 为 `48ab6a32596ce2b967f93a107513d113e54cd8bc057a5fb237f17c28c0f89f22`。从同版 `boot.img` 的偏移 4096 取 51,450,368 字节，得到 [5.4.274-qgki-g07a0d7446d58 的 Image](https://github.com/mseoje05-cell/civi1s/blob/dec45d95f5ca563cc1614532ea6d150a5be75807/Image)，SHA-256 为 `1edfb64bf2773a4dc9ac2933ef4d662049ea75d112f61239d6324f46595cdc7f`。下表偏移分别从解出的 `classes.dex` 和 Image 起算。

| 文件与字节偏移 | 可核对的行为 |
| --- | --- |
| DEX `0x376d0c`、`0x374838`、`0x37488c`、`0x374ab6` | `TurboSchedManagerService` 启动时探测 metis，节点不存在时回退到 `/sys/module/migt/parameters/mi_viptask`。检查调用者和服务开关后，写入 `tid[:tid[:tid]]-ticks`，无换行。 |
| Image `0xe1363c`、`0x2e3674`、`0x2e3794` | `set_mi_vip_task_req` 解析请求，`mi_vip_task_req` 将到期值设为当前节拍数加请求时长。250 Hz 下零值取 30 个节拍（120 毫秒），上限 15000 个节拍（60 秒）。 |
| Image `0x2e3ab4`、`0x2ad6d0`、`0x2ad8fc` | MIGT 的 `boost_policy` 为零时，`game_vip_task` 检查动态标记和期限。到期当刻失效。`find_energy_efficient_cpu` 两处调用分别影响 `need_idle` 和起始簇索引 1。 |

## 移植边界

[原厂脚本](https://github.com/gm-stuffs/xiaomi_zijin_dump/blob/46e85ebfda2745999995caa6fbf67489b56eb6a3/vendor/etc/init/hw/init.target.rc#L215-L216)把节点改为 0666 并恢复[文件标签](https://github.com/gm-stuffs/xiaomi_zijin_dump/blob/46e85ebfda2745999995caa6fbf67489b56eb6a3/system_ext/etc/selinux/system_ext_file_contexts#L43)。[原厂策略](https://github.com/gm-stuffs/xiaomi_zijin_dump/blob/46e85ebfda2745999995caa6fbf67489b56eb6a3/system_ext/etc/selinux/system_ext_sepolicy.cil#L1982-L1990)允许多个域写这一类文件。本版只接受初始用户和 PID 命名空间内、实际与有效 UID 均为 1000、域为 `u:r:system_server:s0` 的读写，未修改 SELinux 策略。

每次接受一至三个十进制正整数线程号和 32 位无符号时长，末尾允许一个换行符。重复请求覆盖期限，重复线程只计一次。无效目标跳过，全部失效返回 `-ESRCH`。本版同时登记上限为 32，超限整批返回 `-ENOSPC`。读回三组 `线程号:有效线程总数`，已失效的线程号清零。

RCU 保护线程查询，顺序锁协调登记、读取和退出清理。按任务对象与线程号共同匹配，线程组退出立即失效，`do_exit` 设置 `PF_EXITING` 后摘除登记，防止线程号复用继承提示。未改 `task_struct` 布局。

[正常唤醒](https://github.com/Piracola/android_kernel_xiaomi_sm8350/blob/3ef794938be970de06b7d8f80e2cc12df53c57fa/kernel/sched/core.c#L2766-L2865)持有 `pi_lock`，设置 `TASK_WAKING` 后以 `SD_BALANCE_WAKE` 选核，再[复核亲和性](https://github.com/Piracola/android_kernel_xiaomi_sm8350/blob/3ef794938be970de06b7d8f80e2cc12df53c57fa/kernel/sched/core.c#L2297-L2333)。两处提示共用一次查询。单簇仍从 0 开始，多簇保留更高的任务加速档及全速模式优先级。fork、exec 和[异步主动迁移](https://github.com/Piracola/android_kernel_xiaomi_sm8350/blob/3ef794938be970de06b7d8f80e2cc12df53c57fa/kernel/sched/walt/qc_vas.c#L179-L215)不使用提示。基线[处理已排队迁移时](https://github.com/Piracola/android_kernel_xiaomi_sm8350/blob/3ef794938be970de06b7d8f80e2cc12df53c57fa/kernel/sched/fair.c#L10709-L10723)仍未重新检查目标 CPU 是否在允许集合内。

## 离线验收与待办

按[构建流程](../.github/workflows/compat.yml)应用补丁后运行 `python3 -B tests/migt_vip.py kernel`。[主机测试](../tests/migt_vip.py)抽取实际回调和选簇代码，覆盖权限、异常输入、期限回绕、退出复用、单至三簇、已有 uclamp 和任务加速。四线程并发测试通过 100 轮，另通过 15 轮 ASan 与 UBSan，并检出 9 个故障变体。ARM64 启用和禁用该选项时均编译了 `fair.o`、`exit.o` 和 `qc_vas.o`，禁用后无 MIGT 引用。

[小米公开调度文件](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/0091b8a2fe6600c7056a0c7f93e1e45af7492c3e/kernel/sched/migt_sched.c)只有换行符。本版未实现 `libboost.so` 使用的 `/dev/migt` 渲染事件、非零 `boost_policy` 的游戏策略或调频控制。系统服务实际获权、请求频率、选核结果、唤醒延迟和功耗仍待实机验证。
