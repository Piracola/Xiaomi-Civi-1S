# Civi 1S 启动回收

离线核对国行 HyperOS V816.0.12.0.ULPCNXM，原厂 5.4.274 启用 `BOOTUP_RECLAIM`，关闭 `RTMM`。普通 5.4.302 保留 [LMKD 和相机入口](hyperos.md#原厂调用和回收保护)及 [MI 匿名页回收](framework.md#原厂调用与移植边界)，暂缓新增启动回收。

## MIMD 按页请求

[启动脚本](https://github.com/gm-stuffs/xiaomi_zijin_dump/blob/46e85ebfda2745999995caa6fbf67489b56eb6a3/vendor/etc/init/vendor.xiaomi.hardware.mimd%401.0-service.rc#L1-L7)在 `post-fs-data` 以 root 启动 MIMD。服务跳过充电启动，优先读取 [vendor 配置](https://github.com/gm-stuffs/xiaomi_zijin_dump/blob/46e85ebfda2745999995caa6fbf67489b56eb6a3/vendor/etc/mimdconfig#L13-L29)。启动期每 10 秒检查，`1 < memitem_init < 8` 时向 `/proc/global_reclaim` 写十进制 `262144`，无换行。每次目标为 1 GiB（4 KiB 页），六个计数值均可命中。

原厂节点权限为 `0664`，[同代实现](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/7d08fb515ffb638ec39b317ff85ff2646520718c/drivers/misc/perf_helper.c#L116-L204)与镜像一致。正页数触发同步全局回收，允许换出，成功返回写入字节数。读出格式为 `reclaim N pages`。[公开的本机源码](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/0091b8a2fe6600c7056a0c7f93e1e45af7492c3e/drivers/misc/perf_helper.c#L115-L126)只注册了性能锁记录。MIMD 只写不读，打开失败即跳过，写入返回负数时只记录失败。不会当轮重试，下次定时仍独立判断。

[程序标签](https://github.com/gm-stuffs/xiaomi_zijin_dump/blob/46e85ebfda2745999995caa6fbf67489b56eb6a3/vendor/etc/selinux/vendor_file_contexts#L257)、[节点标签](https://github.com/gm-stuffs/xiaomi_zijin_dump/blob/46e85ebfda2745999995caa6fbf67489b56eb6a3/vendor/etc/selinux/vendor_sepolicy.cil#L23)和[域转换及文件授权](https://github.com/gm-stuffs/xiaomi_zijin_dump/blob/46e85ebfda2745999995caa6fbf67489b56eb6a3/vendor/etc/selinux/vendor_sepolicy.cil#L11056-L11088)与原厂一致。查询 ODM 预编译策略中角色 `r` 的 445 个类型（`s0`），仅 `hal_mimd_default` 能打开并写入 `vendor_proc_global_reclaim`，`vendor_init` 仅可读。三组分区摘要不匹配，不能据此确定实机加载的策略。

重评 MIMD 前，先实测启动写入次数、匿名页和文件页回收量。对照冷启动耗时、前台缺页、交换余量和相机并发，确定单次和累计预算。全局回收不可直接转给只扫描匿名页的 MI 接口。

## RTMM 的逗号参数

`MiuiDaemon.apk` 默认在 `SysoptManager` 创建 10 秒后尝试一次回收。`globalReclaim()` 检查[脚本中列出的节点](https://github.com/gm-stuffs/xiaomi_zijin_dump/blob/46e85ebfda2745999995caa6fbf67489b56eb6a3/system_ext/etc/init/init.miui.ext.rc#L78-L80) `/sys/kernel/mm/rtmm/reclaim/global_reclaim`，缺失即返回。请求量优先取 `sys.mem.reclaim_on_start` 的正值，否则按空闲内存缺口的 2.5 倍计算，自动值上限 450 MiB。仅在结果为正时写入 `<MiB数>,200`。[旧版 RTMM](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/8da5dc504f4f4cdc929dad60b5e6d3f37e7f5f52/drivers/staging/rtmm/rtmm_reclaim.c#L460-L500)只解析一个整数，无法据此解释第二项。

新增 RTMM 节点还可能在 20 秒后触发 ZRAM 写回。默认依次向 `idle`、`writeback`、[`new`](https://github.com/gm-stuffs/xiaomi_zijin_dump/blob/46e85ebfda2745999995caa6fbf67489b56eb6a3/system/system/etc/init/hw/init.rc#L1214-L1231) 写入 `all`、`idle 65536`、`all`。原厂有 `new_store`，当前移植缺少这一步。需先核实双参数的内核语义、页龄重置、写回配额和取消时序。
