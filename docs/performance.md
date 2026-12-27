# Civi 1S 的 Linux 5.4.302 性能补丁回移

先验证 **zram 等值页判断**，再评估 **关闭分组 PSI 时的额外开销**。首轮只改变一个函数，目标是证明读写结果不变、优化确实进入 ARM64 内核，给真机对照留下可独立撤销的版本。**仅限离线实验，尚无本机性能结论，暂不可刷。**

## 用哪两个版本比较

[设备内核 3ef794938be9](https://github.com/Piracola/android_kernel_xiaomi_sm8350/tree/3ef794938be970de06b7d8f80e2cc12df53c57fa) 已含首轮硬件补丁。两组沿用 K9E、HyperOS V816.0.12.0.ULPCNXM、Clang r416183b、4 KiB 页、ThinLTO、CFI 和同一份 BakaSU。主测 `modular-6750`，用 `builtin-6750` 核对内置驱动，两组 6490 仅检查另一无线配置。

| 版本 | 组成和用途 |
| --- | --- |
| [A · c8d3073](https://github.com/Piracola/Xiaomi-Civi-1S/commit/c8d3073f739ce6ee33ece52fedfdb8f95f945d86d59a0428cb6a95c0aa95d89b) | 合并 `ec01367` 的 BakaSU 与 `bd5ecf4` 的[定时器 RCU 和触控自检修复](stability.md)。两条父分支各自缺少另一侧的改动，历史构建不能直接配对。 |
| [B · dab674f](https://github.com/Piracola/Xiaomi-Civi-1S/commit/dab674f25d63f792006715cf9406881eca2c3b4d4d2cf85551ec2cc231f61e26) | A 加 [zram 补丁](https://github.com/Piracola/Xiaomi-Civi-1S/blob/dab674f25d63f792006715cf9406881eca2c3b4d4d2cf85551ec2cc231f61e26/patches/zram-same.patch)及[差分测试](https://github.com/Piracola/Xiaomi-Civi-1S/blob/dab674f25d63f792006715cf9406881eca2c3b4d4d2cf85551ec2cc231f61e26/tests/zram_same.py)。撤销 `dab674f` 同时撤掉测试和应用入口，保留两项修复及 BakaSU。 |

精确复现对照时检出 A。若在本实验分支后续版本用 `git revert dab674f` 撤销候选，保留后续文档和其他提交，同步更新 README，重新跑四组。[主线 3f5a429](https://github.com/Piracola/Xiaomi-Civi-1S/tree/3f5a429495d1f8ac14f7bbdf86ff5e6c6035f1ea2c9c82037cea31beff39689c)已恢复普通内核构建，并包含本轮两版均未采用的关机、充电、温度缓存和息屏修复。主线须单独对照，不能混用两套结果。

## 选型和顺序

以下按主线首次包含该提交的正式版标注。只有第 1 项进入 B。后续每项从已验收的对照单独分支，先复查实际配置、调用点、依赖、修复和撤销记录。

| 顺序 | 上游来源 | 本树为何值得试，什么情况下停止 |
| --- | --- | --- |
| 1 · 已试 | 5.6 [90f82cbfe502](https://github.com/torvalds/linux/commit/90f82cbfe502e96e602614ebbaf7725470c5208a) | [原函数](https://github.com/Piracola/android_kernel_xiaomi_sm8350/blob/3ef794938be970de06b7d8f80e2cc12df53c57fa/drivers/block/zram/zram_drv.c#L208-L225)从第二个字向后扫。B 先比第 0 和 511 个字，相等再扫 1 至 510。只改比较顺序，不碰槽锁、压缩器、分配或回写。 |
| 2 · 优先 | 6.1 [e2ad8ab04c5c](https://github.com/torvalds/linux/commit/e2ad8ab04c5cdfc8dc2f382c45d248ab01dee991) | 四组都编入 `cgroup_disable=pressure`，但[分配、释放和任务迁移](https://github.com/Piracola/android_kernel_xiaomi_sm8350/blob/3ef794938be970de06b7d8f80e2cc12df53c57fa/kernel/sched/psi.c#L912-L985)只看全局开关。适配 5.4 内嵌字段，统一三处判断，PSI 全关时同步关闭分组开关，保留 RCU 指针赋值。核对每 CPU 分配次数、创建失败回滚、销毁与迁移延迟。 |
| 3 · 分开试 | 5.14 [memchr](https://github.com/torvalds/linux/commit/9e51cafd783b22018fb15bfb06d65f69349223a9) 和 [memcmp](https://github.com/torvalds/linux/commit/43de30d36742dbbde22f2ad526c3e5a403c271e2) | 两份汇编前像匹配，后者同步[本文件的来源更正](https://github.com/torvalds/linux/commit/6b8f648959e5036695f056a60e3444f4753f643e)。仅在采样显示热点后逐个试。查下游有无依赖精确差值或误用设备内存。在保护页边界测试空串、错位、首尾命中和未命中，核对首地址或比较符号、短串代价、导出别名和 CRC。 |
| 4 · 有条件 | 6.1 [641608f36244](https://github.com/torvalds/linux/commit/641608f36244eb01028c2b30a961c7242144d96a) | 只有慢分配成功且已决定原样存页才可跳过二次压缩。`writestall` 只计慢路径，先量实际命中。保留零句柄失败约定、厂商分配标志及流的重新获取，注入失败和超限，验证可压缩页仍重试、流获取和归还配对。 |
| 5 · 暂缓 | 5.5 [小 I/O 快速路径](https://github.com/torvalds/linux/commit/fa53228721876515adabc7bc74368490bd97aa3b)和[跨页修复](https://github.com/torvalds/linux/commit/59db8ba2f6528a9c39668f9ed8c81eac1dff3b38) | 两条须配对。逻辑块 512 B、物理块 4 KiB、上限 8 扇区、无 chunk，从扇区 1 发单向量 4 KiB 请求，[旧上限](https://github.com/Piracola/android_kernel_xiaomi_sm8350/blob/3ef794938be970de06b7d8f80e2cc12df53c57fa/block/blk-merge.c#L146-L161)使其拆为 7+1，原样套用会放行。保留上限判断并验证跨页、克隆、dm、加密和特殊请求后再测 4 KiB 随机读 CPU 成本与尾延迟。 |

**PSI 要分三种情况测。** 先核实有效启动参数。默认只开全局统计时，分组不应再分配计数内存，cgroup v2 不应出现 `*.pressure`。追加 `psi=1` 无法撤销[内置禁用位](https://github.com/Piracola/android_kernel_xiaomi_sm8350/blob/3ef794938be970de06b7d8f80e2cc12df53c57fa/kernel/cgroup/cgroup.c#L6394-L6405)，全开对照用移除此参数的独立虚拟机配置。两种启用场景均须保留全局读取和阈值通知，Android 侧另查 LMKD。全关时用 `psi=0`，读取和创建触发器应返回 `-EOPNOTSUPP`。

**暂不移植的原因。** 现有 uclamp 已具备[静态键快速路径](https://github.com/torvalds/linux/commit/46609ce227039fd192e0ecc7d940bed587fd2c78)。[6.11 PSI 状态计算](https://github.com/torvalds/linux/commit/0ec208ce9834929769ace0e2a506106192d08069)针对的循环已在本地 `ec01367` 的 ARM64 `psi_task_change` 中展开。WALT 有自己的负载和调频逻辑，本轮保留。暂无线索支持引入 MGLRU 或整体替换调度器、F2FS、EROFS、UFS 路径。

**明确排除**已经引发[并发槽位泄漏](https://github.com/torvalds/linux/commit/ce4be9e4307c5a60701ff6e0cafa74caffdc54ce)的提前释放、[因写入失败撤销](https://github.com/torvalds/linux/commit/37887783b3fef877bf34b8992c9199864da4afcb)的删除 zram 慢分配，以及[上游已撤销](https://github.com/torvalds/linux/commit/8b52c7261e04f1325f47e2b173a9d4b980e8f858)的 Binder 自旋锁改造。保留安全策略、热保护、频率和功耗限制。

## 首轮离线证据

**手机配置。** [A 的四项作业](https://github.com/Piracola/Xiaomi-Civi-1S/actions/runs/52072485050)与 [B 的四项作业](https://github.com/Piracola/Xiaomi-Civi-1S/actions/runs/52072761025)均通过。八份报告已按 GitHub 提供的压缩包摘要校验。各配置成对比较，最终配置、14,466 行符号表、设备树、BakaSU 调用点、硬件报告及装载顺序一致。模块版检查 110 个模块，内置版 105 个。每组覆盖 390 个原厂位置，无线配置取并集覆盖 392 个。构建保留两条 Binder 冻结相关的未使用函数告警。四份 B 的 `__zram_bvec_write` 均能看到偏移 4088 的末字加载，A 则先加载相邻两字。

**比较次数有增有减。** 对两个实际函数单独计数。只改末字，A 比较 511 次，B 比较 1 次。只改第二个字，从 1 次增至 2 次。整页相同仍各 511 次。首尾分属不同缓存行，不能把少做的比较直接换算成手机加速比例。

**函数测试。** 主机 GCC 配合 ASan、UBSan，以及 Clang r416183b 编译后由 QEMU 执行的 ARM64 版本，各通过 133,124 例。四种重复字模式逐一翻转 4 KiB 中的每一位，另测 2,048 个混合页。核对返回值、输出字及原页不被改写。漏查首个内部字、倒数第二字、末字，只比较末字高半部，写错输出、失败时改写输出、改坏输入、越界读取八种错误均被检出。

**真实驱动的虚拟机对照。** 在 `3ef794938be9` 加定时器修复的裁剪内核上仅切换 zram 补丁，保留 4 KiB、ThinLTO、CFI、lockdep 和 RCU 检查。QEMU 6.2 模拟 Cortex-A72，使用内存盘，无手机驱动组合或 BakaSU。单核、四核各跑 A/B，另做十对四核交替复跑，两版各 12 次启动、36 组测试通过。每次分别用 LZO-RLE、LZ4、Zstd，向虚拟 zram 普通对齐直写，逐页读回，检查两个进程各自和共享槽位的覆盖写、错误计数及重置。清零指令和丢弃请求会[绕过目标函数](https://github.com/Piracola/android_kernel_xiaomi_sm8350/blob/3ef794938be970de06b7d8f80e2cc12df53c57fa/drivers/block/zram/zram_drv.c#L1566-L1574)。`mm_stat` 的 `same_pages` 只表示当前等值页数，不能统计提前退出次数。

**反例和回退。** 临时把末字比较改成只看高 32 位后，来宾读回不符，测试进程退出。恢复正确源码、反向应用补丁后，重编的虚拟机 Image 与原对照逐字节相同，四核复测通过。项目 B 的差异在独立 Git 索引反向应用也精确还原 A 的树。十对复跑中 A 有 3 次、B 有 2 次出现 `NOHZ: local_softirq_pending 02`，回退复测也出现过，均早于 zram 注册。保留这一现象，不推断真机原因。

**构建范围。** 虚拟机写路径内联至 `zram_bvec_rw`。A 先读相邻两字，B 先读偏移 0 和 4088。两版均有 `__next_node_in` 和 `embms_tm_multicast_recv` 静态符号提示。A 全量编译另有 `remove_pagetable` 未使用，B 增量编译未重编该文件。手机工作流另含 [eMBMS 修复](../patches/embms-linkage.patch)。两种配置的检查结果分开记录。

## 首轮如何判定

**离线。** 由[同一工作流](../.github/workflows/compat.yml)按精确提交构建两组各四个配置。逐项核对源码和成品指令、最终配置、符号 CRC、依赖、BakaSU 调用点、设备树、硬件报告及正常和恢复装载顺序。同配置 A/B 覆盖集合须相同，各 390 个原厂位置，两种无线配置取并集 392 个。按 `inventory.json` 的 `evidence` 排除 `other-radio-not-selected` 后按目录组和原厂文件名去重。版本串随提交改变，禁止跨批混用模块。分类或读回错误、越界、新增告警及未解释的差异均停止晋级。

**实机另行准入。** 先满足[恢复与实机条件](assembly.md#恢复与实机准入)，经授权再用同一台机器分别验证 A、B 启动和功能，确认正在使用 zram。绝不向在用的交换设备写测试数据。用同一批应用与内存压力回放触发自然换出，固定刷新率、压缩算法、交换配置、充电状态、起始温度和采集方式。每轮记录普通 4 KiB 写入的成功数、错误数、延迟、页面类别分布、PSI、LMKD、切换帧时、温度和能耗，只留聚合指标。先核实探针权限、漏记和空载开销。采集不可靠或负载分布明显漂移则整对作废，不放宽系统策略。

**建议的取舍线。** 开测前固定每轮工作量，至少 10 对有效样本，AB、BA 各半，每版每轮至少 1,000 次目标调用。以每对 `__zram_bvec_write` 的 p95 耗时降幅为主指标，配对降幅中位数至少 5%，按轮配对重采样的 95% 置信区间下界大于零。应用切换 p95 帧时、写入 p99、单位工作能耗的配对退化中位数均不得超过 2%。新增错误、数据异常、杀进程增加或更早触发热限频直接否决。样本不足、采不到主指标、噪声掩盖差异或分支未命中均保留 A。只有本机交互指标也有可重复改善，才能报告体验提升。
