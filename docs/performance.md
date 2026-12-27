# Civi 1S 的 Linux 5.4.302 性能补丁回移

**首轮 zram 等值页判断已通过离线验收，暂不可刷。** 这个补丁能让一部分页面提前结束比较，也会让另一部分页面多读一次。还没有 Civi 1S 的实测收益，保留主线对照。下一项优先评估关闭分组压力统计（PSI）时的额外开销。

## 用哪两个版本比较

[设备内核 3ef794938be9](https://github.com/Piracola/android_kernel_xiaomi_sm8350/tree/3ef794938be970de06b7d8f80e2cc12df53c57fa) 已含首轮硬件补丁。两组沿用 K9E、HyperOS V816.0.12.0.ULPCNXM、Clang r416183b、4 KiB 页、ThinLTO、CFI 和普通内核配置，均未编入 BakaSU。主测 `modular-6750`，用 `builtin-6750` 核对内置驱动，两组 6490 仅检查另一无线配置。

| 版本 | 组成和用途 |
| --- | --- |
| [A · 3f5a429](https://github.com/Piracola/Xiaomi-Civi-1S/commit/3f5a429495d1f8ac14f7bbdf86ff5e6c6035f1ea2c9c82037cea31beff39689c) | 普通内核主线，保留[定时器和触控修复](stability.md)，包含关机、K8 充电与温度缓存、PMIC 诊断和 K9E 息屏提交修复。 |
| [B · 588241d](https://github.com/Piracola/Xiaomi-Civi-1S/commit/588241d10795f609904ec7bda7e521c6bce1b028bc68206bbaa9b68181ae7a37) | 在 A 上单独应用 [zram 补丁](https://github.com/Piracola/Xiaomi-Civi-1S/blob/588241d10795f609904ec7bda7e521c6bce1b028bc68206bbaa9b68181ae7a37/patches/zram-same.patch)，运行[差分测试](https://github.com/Piracola/Xiaomi-Civi-1S/blob/588241d10795f609904ec7bda7e521c6bce1b028bc68206bbaa9b68181ae7a37/tests/zram_same.py)，另存源码摘要及最终写路径反汇编。 |

复现对照时检出 A。若要从本分支撤掉候选，`git revert 588241d` 会连同测试和工作流入口一起撤销，保留后续文档。同步更新 README，重跑四组。主线更换内核、配置或驱动时，重新做同版本对照，禁止跨批混用镜像或模块。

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

**普通内核。** [主线 A](https://github.com/Piracola/Xiaomi-Civi-1S/actions/runs/52075236269) 和 [实验 B](https://github.com/Piracola/Xiaomi-Civi-1S/actions/runs/52076289879) 各四项作业均通过。八份诊断包的摘要和提交已核验。[A 的最后四行](runtime-builds.csv)和 [B 的四行](performance-builds.csv)按配置配对，最终配置、14,466 行符号表、设备树、模块依赖、装载顺序与硬件报告一致。模块版检查 110 个独立模块，内置版 105 个。每组覆盖 390 个原厂位置，两种无线配置合计 392 个。两条 Binder 冻结相关的未使用函数告警与 A 相同。

**成品指令。** 四份 B 的 `__zram_bvec_write` 都先读取偏移 0、4088，比较后有条件跳转，再按 8 字节步长检查偏移 8 至 4080。普通版 A 的工作流未保存这一段反汇编。复放 A 主循环的 23 个补丁后，zram 源文件与基线逐字节相同。B 在末尾多应用一个补丁，四份报告的源码摘要均与本地复放一致。

**对照补证。** 此前[含 BakaSU 的独立试验](https://github.com/Piracola/Xiaomi-Civi-1S/blob/8cd7fb7c8be29ea0392d9e38ca11543b69e4b2f8f497871897bb52153d2caa69/docs/performance.md)保留了两侧反汇编。取其中对照组 `__zram_bvec_write` 偏移 `0x30–0x9f` 的 112 字节，在与普通版 A 同提交、同配置的本地 `modular-6750` Image 中仅匹配一处。该处先比较相邻两字。这项本地检查只覆盖一个配置，不能替代 A 的四份 CI 反汇编。

**比较次数有增有减。** 对两个实际函数单独计数。只改末字，A 比较 511 次，B 比较 1 次。只改第二个字，从 1 次增至 2 次。整页相同仍各 511 次。首尾分属不同缓存行，不能把少做的比较直接换算成手机加速比例。

**函数测试。** 主机 GCC 配合 ASan、UBSan，以及 Clang r416183b 编译后由 QEMU 执行的 ARM64 版本，各通过 133,124 例。四种重复字模式逐一翻转 4 KiB 中的每一位，另测 2,048 个混合页。核对返回值、输出字及原页不被改写。漏查首个内部字、倒数第二字、末字，只比较末字高半部，写错输出、失败时改写输出、改坏输入、越界读取八种错误均被检出。

**真实驱动的虚拟机对照。** 在 `3ef794938be9` 加定时器修复的裁剪内核上仅切换 zram 补丁，保留 4 KiB、ThinLTO、CFI、lockdep 和 RCU 检查。QEMU 6.2 模拟 Cortex-A72，使用内存盘，无手机驱动组合或 BakaSU。单核、四核各跑 A/B，另做十对四核交替复跑，两版各 12 次启动、36 组测试通过。每次分别用 LZO-RLE、LZ4、Zstd，向虚拟 zram 普通对齐直写，逐页读回，检查两个进程各自和共享槽位的覆盖写、错误计数及重置。清零指令和丢弃请求会[绕过目标函数](https://github.com/Piracola/android_kernel_xiaomi_sm8350/blob/3ef794938be970de06b7d8f80e2cc12df53c57fa/drivers/block/zram/zram_drv.c#L1566-L1574)。`mm_stat` 的 `same_pages` 只表示当前等值页数，不能统计提前退出次数。

**反例和回退。** 临时把末字比较改成只看高 32 位后，虚拟机读回不符，测试进程（PID 1）退出，按预期触发内核恐慌。恢复正确源码、反向应用补丁后，重编的虚拟机 Image 与原对照逐字节相同，四核复测通过。在独立 Git 索引上反向应用 B 对 A 的差异，也能还原项目 A 的树。十对复跑中 A 有 3 次、B 有 2 次出现 `NOHZ: local_softirq_pending 02`，回退复测也出现过，均早于 zram 注册。保留这一现象，不推断真机原因。

**构建范围。** 虚拟机写路径内联至 `zram_bvec_rw`。A 先读相邻两字，B 先读偏移 0 和 4088。两版均有 `__next_node_in` 和 `embms_tm_multicast_recv` 静态符号提示。A 全量编译另有 `remove_pagetable` 未使用，B 增量编译未重编该文件。手机工作流另含 [eMBMS 修复](../patches/embms-linkage.patch)。两种配置的检查结果分开记录。

## 首轮如何判定

**离线。** 由[同一工作流](../.github/workflows/compat.yml)按精确提交构建两组各四个配置。复核 A、B 源码及 B 的 ARM64 成品指令，逐项比对最终配置、符号 CRC、依赖、设备树、硬件报告及正常和恢复装载顺序。同配置 A/B 覆盖集合须相同，各 390 个原厂位置，两种无线配置取并集 392 个。按 `inventory.json` 的 `evidence` 排除 `other-radio-not-selected` 后按目录组和原厂文件名去重。版本串随提交改变，禁止跨批混用模块。分类或读回错误、越界、新增告警及未解释的差异均停止晋级。

**实机另行准入。** 先满足[恢复与实机条件](assembly.md#恢复与实机准入)，经授权再用同一台机器分别验证 A、B 启动和功能，确认正在使用 zram。绝不向在用的交换设备写测试数据。用同一批应用与内存压力回放触发自然换出，固定刷新率、压缩算法、交换配置、充电状态、起始温度和采集方式。每轮记录普通 4 KiB 写入的成功数、错误数、延迟、页面类别分布、PSI、LMKD、切换帧时、温度和能耗，只留聚合指标。先核实探针权限、漏记和空载开销。采集不可靠或负载分布明显漂移则整对作废，不放宽系统策略。

**建议的取舍线。** 开测前固定每轮工作量，至少 10 对有效样本，AB、BA 各半，每版每轮至少 1,000 次目标调用。以每对 `__zram_bvec_write` 的 p95 耗时降幅为主指标，配对降幅中位数至少 5%，按轮配对重采样的 95% 置信区间下界大于零。应用切换 p95 帧时、写入 p99、单位工作能耗的配对退化中位数均不得超过 2%。新增错误、数据异常、杀进程增加或更早触发热限频直接否决。样本不足、采不到主指标、噪声掩盖差异或分支未命中均保留 A。只有本机交互指标也有可重复改善，才能报告体验提升。
