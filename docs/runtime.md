# 主线稳定性与实机准入

本轮目标是让 Xiaomi Civi 1S 在保留原厂 HyperOS V816.0.12.0.ULPCNXM 的前提下，使用普通 5.4.302 qGKI 驱动。先合入已复核的独立修复，验证断线、温控、显示和定时器，再核对整套构建。后续仍须用同一提交重建配套分区，验证签名、兼容性、独立恢复和设备状态。未达到[准入条件](assembly.md#恢复与实机准入)前不刷写。当前结果只支持继续离线验证。

## 改动与验证

[第一笔合并](https://github.com/Piracola/Xiaomi-Civi-1S/commit/67905e2ff413468cc8f884a85b0503240631ca6bb6b61414f756a76d732be8f1)纳入[定时器与触控自检修复](stability.md)，默认运行普通内核四组验收。[第二笔合并](https://github.com/Piracola/Xiaomi-Civi-1S/commit/1fd4f509a94a40ebade7eaca3520a8f3de2ee424cdfdb800edc8d40d8499b1c1)加入以下三项修复。[第三笔合并](https://github.com/Piracola/Xiaomi-Civi-1S/commit/3f5a429495d1f8ac14f7bbdf86ff5e6c6035f1ea2c9c82037cea31beff39689c)进一步修复充电温度缓存和日志参数类型。历史配套镜像 `aac5cf9557` 早于这些修复。

| 项目 | 修复前可复现的问题 | 修复后证据 |
| --- | --- | --- |
| [强制关机](../patches/forced-poweroff.patch) | 静态助手路径为空时，内核可能把没有执行的关机命令当成成功，跳过应急处理 | [测试](../tests/forced_poweroff.py)直接编译助手、关机和临界温控函数，硬件动作由计数器代替。空路径触发一次立即处理，原有延时保护仍安排一次。非强制关机、重启和可用助手正常成功的路径保持原行为 |
| [K8 充电与温控](charger.md) | 超时与应答相邻时返回值和已确认档位可能矛盾。恒流写入可能吞掉错误。断线后旧温度可被重新缓存 | [测试](../tests/charger.py)覆盖先应答后唤醒、发送中重连、上线通知迟到、写入被拒、无效温度和休眠。断线后无新样本时不写回旧值 |
| [息屏显示](display.md#息屏亮度边界) | 非阻塞提交在等待锁之后才开始计时，工作线程还可能持锁等待其他资源 | [测试](../tests/display_feature.py)覆盖提交和工作阶段的锁竞争、恰好到期、换会话、指纹高亮、ESD 和传输结果不明。保留硬件所有权与安全会话检查 |

在独立临时副本中分别改回 3 种关机错误、6 种充电错误和 4 种显示错误。13 个反例均经过编译并在预期的运行断言处被拒绝。重新解包内核并应用全套补丁后，相关源文件与本地编译输入逐字节一致。对两个充电源文件和 PMIC GLINK 目标另做了 ARM64 `W=1` 且目标启用 `-Werror` 的编译。扩大到全局会被基线 vDSO 的四条缺少声明警告阻断，不能称整树零警告。

## ARM64 虚拟机与原厂对照

使用 QEMU 6.2 的四核 `virt` 和 Clang r416183b。对照组与实验组使用相同配置，包含 HZ 250、PREEMPT_RCU、PROVE_RCU、PROVE_LOCKING、CFI、SELinux、Android Binder 和空的静态助手路径。测试环境没有 SM7325 外设、手机启动链或外接磁盘。

**强制关机**　两次测试都已加入定时器修复，仅在临时测试树内添加相同的启动期调用 `orderly_poweroff(true)`。未加关机补丁时运行到用户空间，观察 10 秒后由主机结束虚拟机。加补丁后内核记录强制处理和 `Power down`，虚拟机退出码为 0。此处没有模拟真实过热。实际[临界温控](https://github.com/Piracola/android_kernel_xiaomi_sm8350/blob/3ef794938be970de06b7d8f80e2cc12df53c57fa/drivers/thermal/thermal_core.c#L472-L544)另有 10 秒延时工作，调度延时不保证断电时限。触发代码没有进入提交或手机内核。

**启动提示**　交替启动未经修改的基线和仅加入定时器补丁的基线，各 20 次。前者 7 次、后者 2 次出现 `NOHZ: local_softirq_pending 02`，均早于用户空间启动。两组均完成探测，未在未经修复的内核上运行定时器压力测试。原始基线也能复现这条[定时器软中断提示](stability.md#arm64-运行对照)。未证明根因或修复效果，未压制日志。

**后台冻结**　40 次启动均能通过 Binder 版本查询，协议为 8。测试程序只查自己的冻结状态，均得到 `EINVAL`。基线[停用了冻结控制和状态查询](https://github.com/Piracola/android_kernel_xiaomi_sm8350/commit/861247c4d305d9aa5f1c07badb562e385a1e7139)。保留原有选择，未发起冻结操作。

本地从[已核验的原厂 OTA](stock-sources.md)重建 system 并校验分区摘要。核对该版 `services.jar`、`libandroid_servers.so`、`libbinder.so`，相应路径与 Android 14 的 [Binder 查询](https://android.googlesource.com/platform/frameworks/native/+/refs/tags/android-14.0.0_r1/libs/binder/IPCThreadState.cpp#1549)、[JNI 错误转换](https://android.googlesource.com/platform/frameworks/base/+/refs/tags/android-14.0.0_r1/services/core/jni/com_android_server_am_CachedAppOptimizer.cpp#531)和[系统服务能力探测](https://android.googlesource.com/platform/frameworks/base/+/refs/tags/android-14.0.0_r1/services/core/java/com/android/server/am/CachedAppOptimizer.java#1057)一致。若系统走到此探测，查询失败会被捕获并判为不支持。此结论只覆盖该功能路径，尚未验证实际后台调度、功耗或小米的附加策略。

## 主线构建

[独立分支](https://github.com/Piracola/Xiaomi-Civi-1S/actions/runs/52074113530)、[合入主线](https://github.com/Piracola/Xiaomi-Civi-1S/actions/runs/52074493661)与[温度修复后的主线](https://github.com/Piracola/Xiaomi-Civi-1S/actions/runs/52075236269)共 12 个作业全部成功。已逐份下载诊断报告，核对压缩包 SHA-256、基线、移植提交、配置与装载清单。[逐项记录](runtime-builds.csv)保留作业编号、版本和摘要。以下对应最后的代码提交 [3f5a429495](https://github.com/Piracola/Xiaomi-Civi-1S/commit/3f5a429495d1f8ac14f7bbdf86ff5e6c6035f1ea2c9c82037cea31beff39689c)。

| 配置与作业 | 独立模块数 | 正常启动检查 | 早期检查 | 恢复检查 |
| --- | ---: | ---: | ---: | ---: |
| [modular-6750](https://github.com/Piracola/Xiaomi-Civi-1S/actions/runs/52075236269/job/161019023735) | 110 | 106 | 1 | 6 |
| [modular-6490](https://github.com/Piracola/Xiaomi-Civi-1S/actions/runs/52075236269/job/161019023911) | 110 | 106 | 1 | 6 |
| [builtin-6750](https://github.com/Piracola/Xiaomi-Civi-1S/actions/runs/52075236269/job/161019023749) | 105 | 101 | 0 | 6 |
| [builtin-6490](https://github.com/Piracola/Xiaomi-Civi-1S/actions/runs/52075236269/job/161019023563) | 105 | 101 | 0 | 6 |

每组核对原厂清单的 392 个位置，覆盖其中 390 个，另 2 个属于未选的无线型号。两种无线配置合计覆盖 392 个位置。各启动阶段有重叠，不能相加为独立模块数。上述数字只表示离线检查范围。

与[上一轮稳定性构建](https://github.com/Piracola/Xiaomi-Civi-1S/actions/runs/52069014729)按相同配置逐组核对。三轮的配置、14,466 项导出符号表和设备树摘要文件逐字节相同。板级、无线、音视频、模块依赖及模拟装载顺序一致。每组日志均有两条 Binder 冻结相关函数未使用的警告。各批次内核与模块的版本串不同，必须配套使用。

电脑上独立编译了 `5.4.302-qgki-modular-3f5a429495-6750-local`。110 个独立模块通过检查，核对了 6,419 次导入、1,000 次导出，正常启动与恢复模式分别检查 106 和 6 项装载计划。早期目录单独检查 1 项。用 libfdt 和 Android libufdt 合并设备树，两者板级结论相同。另用原厂包中的充电、闪光灯模块核对 48 项请求编号与符号版本。两份原厂文件的摘要与[公开样本](charger.md#板型与协议)相同。本地与同一提交的 CI `modular-6750` 相比，`Module.symvers` 行序不同，排序后逐行一致。

本地保存的是原始内核、设备树、核验过的装载目录及报告。148 份文件已回读比对 SHA-256。从导出的 Image 回读版本串，逐一解析早期、常规和恢复目录下的 113 份模块文件。去重后为 106 个模块，版本串和 6,364 条符号校验值与本地构建匹配。另有 4 个模块按计划不装载。

两次装载检查中早期与恢复目录的压缩大小各差 2 字节，仅改变归档内的时间戳即可复现。未压缩大小、所有模块摘要、装载顺序和其他报告字段均一致。只有模块子树经过归档测试，尚未重建本轮完整分区。

## 原厂启动脚本与设备树

从同版原厂包取出 6 份脚本，按摘要核验后调用[脚本适配](../tests/hyperos_init.py)。WCN6750 模块版和内置版分别批量请求 101、97 项，另有 4 项按启动阶段单独请求。模块版在早期装载 `msm_drm`，两者的恢复环境各请求 6 项。在临时副本中对 6 份脚本分别改动一个字节，再对两种配置各测试混用内置清单、恢复顺序颠倒、漏掉无线和重复装载。14 个错误样例均按预期被拒绝。未在手机上执行脚本。

按从零开始的索引，在新版基础树的临时副本上保留原厂基础树 7 的启动参数，叠加原厂 DTBO 中的覆盖树 8。libfdt 和 Android libufdt 的[板级检查](../tests/board.py)均通过，3,730 个节点、1,602 个 phandle。两种工具各自去掉空闲空间后的摘要均与[历史配套结果](assembly.md#主屏充电和存储)相同。两者之间有 109 个父节点的子节点顺序不同，属性差异仅见于 `/__symbols__`。仍需关注[温控、供电和面板时序](charger.md#温控通知与设备树顺序)。这组检查与 CI 使用源码编译覆盖树的组合不同。

## 后续实机门槛

首先核对同批配套分区、信任条件和回退证据，获准后再验证实机。优先检查存储及挂载、实际选屏、正常多指、温度读数和充电状态。随后检查休眠唤醒后温度是否及时更新，核对亮屏和息屏下指纹按下、抬起、取消后的局部高亮与恢复。不要通过人为过热来测试保护。屏下指纹完整联动、固件应答特性、真实关机与恢复能力仍需确认。
