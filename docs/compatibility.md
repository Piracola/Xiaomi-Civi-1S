# Civi 1S 驱动离线验收

[四组构建 51916861070](https://github.com/Piracola/Xiaomi-Civi-1S/actions/runs/51916861070)使用[移植提交 4fb7a7d0f3](https://github.com/Piracola/Xiaomi-Civi-1S/commit/4fb7a7d0f312d22da5c663ae0e7b28ad50ceefb59dc629dc8031d239e44de83b)与[内核基线 3ef794938be9](https://github.com/Piracola/android_kernel_xiaomi_sm8350/commit/3ef794938be970de06b7d8f80e2cc12df53c57fa)。本机为 WCN6750，两种链接方式都保留 qGKI。QCA6490 只用于核对原厂清单中的另一组无线文件。未连接、修改、刷写或重启手机。

## 如何读验收表

[原厂清单](stock-manifest.csv)按位置记录 111 个普通 vendor 文件、230 个 vendor 的 GKI 文件、1 个普通 vendor_boot 文件、45 个 vendor_boot 的 GKI 文件和 5 个恢复环境文件。[来源说明](stock-sources.md)记录了版本与 SHA-256 的核对范围。共 392 个位置、387 种文件内容、320 个文件名、319 个目标路径。重复目录、恢复环境和两个无线变体都会影响计数。

| 组合与日志 | 内置位置 | 独立模块位置 | 本组未选无线位置 | 实际独立 ELF | 导入 / 导出 | 正常 / 恢复装载检查 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| [modular-6750](https://github.com/Piracola/Xiaomi-Civi-1S/actions/runs/51916861070/job/160514687088) | 217 | 173 | 2 | 110 | 6419 / 1000 | 106 / 6 |
| [builtin-6750](https://github.com/Piracola/Xiaomi-Civi-1S/actions/runs/51916861070/job/160514687111) | 228 | 162 | 2 | 105 | 5443 / 944 | 101 / 6 |
| [modular-6490](https://github.com/Piracola/Xiaomi-Civi-1S/actions/runs/51916861070/job/160514687085) | 217 | 173 | 2 | 110 | 6443 / 1000 | 106 / 6 |
| [builtin-6490](https://github.com/Piracola/Xiaomi-Civi-1S/actions/runs/51916861070/job/160514686766) | 228 | 162 | 2 | 105 | 5467 / 944 | 101 / 6 |

[逐项进度](driver-progress.csv)把原厂文件与目标路径配对，四个配置列分别给出 `module` 或 `built-in` 的证据。后缀标明别名、符号、设备树匹配串、导出和初始化入口等检查。`other-radio-not-selected` 表示对照配置负责该位置。每组覆盖 390 个位置，两组无线变体的并集覆盖 392 个位置。`runtime_check` 是后续应观察的行为，尚未在手机上执行。

[构建摘要](build-summary.csv)保存 Image、设备树、配置、导出表、检查报告和 GitHub 归档的 SHA-256。[装载计划](load-plan.csv)给出每个模块的相对构建路径、实际文件摘要、直接依赖与前置软依赖。独立 ELF 数量包括未自动装载的模块，不能与原厂位置数相加。完整装载条件见[启动与恢复](loading.md)。

## 旧模块为什么不能沿用

每组都按原厂位置核对了 23,531 条版本化导入。其中 11,134 条同名且版本值相同，12,379 条同名但版本值不同，18 条未在新导出表中找到。其中 392 条 `module_layout` 全部不匹配。进度表中 `old_absent` 统计原厂要用但新表找不到的名字，`old_crc_changed` 统计同名但版本值不同的引用。对新 ELF，工作流另查同批 `Module.symvers`、实际导出和依赖。新旧两种核对不能互相替代。

| 未沿用的原厂符号或调用组 | 位置引用数 | 处理与边界 |
| --- | ---: | --- |
| `mi_disp_set_fod_queue_work` | 5 | 保留触控上报及合成端就绪事件。完整的原厂图层和指纹会话联动仍缺。 |
| `mi_display_pm_suspend_callback_set` | 3 | 涉及长按电源键与关机时序。未在没有硬件依据时改动强制重启路径。 |
| `mi_power_save_battery_cave`、`power_debug_print_enabled` | 2 | 已移植电量显示公式。内核继续使用基线读数，未补无调用方的日志开关。 |
| `is_early_cons_enabled` | 1 | 原厂调试串口路径使用。K9E 声卡无对应切换 GPIO，新版耳机检测不依赖它。 |
| `memblock_mem_size_in_gb` 和六个 UFS 接口 | 7 | 改用板级容量读取及标准 UFS 描述符和统计，详见[存储核对](ufs.md)。 |

四组与相应 5.4.302 基线的 `CONFIG_MODVERSIONS`、`CONFIG_CFI_CLANG`、`CONFIG_SECURITY_SELINUX` 均开启，允许正常卸载，禁止强制加载和强制卸载。基线未启用 `CONFIG_MODULE_SIG`，本轮保持原配置。每组构建日志仍有两条基线 Binder 未使用函数警告，分别涉及 `binder_ioctl_freeze` 与 `binder_ioctl_get_freezer_info`。没有人为改写符号版本、增加空接口或用跳过校验来消除差异。

## 按硬件复核

| 范围 | 已有离线证据 | 剩余风险 |
| --- | --- | --- |
| 板级和供电 | [合并设备树检查](../tests/board.py)解析 3,730 个节点与 1,603 个 phandle，核对 UFS 与 PHY、主屏供电、触控中断、指纹 GPIO、PM7325B 温度源和 20 级限流表 | 默认主屏仍指向模拟屏，依赖启动加载器正确选屏。连接关系不能证明上电时序。 |
| [充电与温控](charger.md) | K8 协议 41 项常量、6 个只读节点和闪光灯导入。5 个模式的 50,005 组电量样本逐一对照原厂算术和内核读数 | 调试与电池认证私有服务未补齐。尚待实测固件回复、低电、充电、发热、关机充电和用户态模式写入。 |
| [显示](display.md)与[显示服务](display-hal.md) | 两档刷新率、十组局部高亮模板、补偿表、错误恢复。接口测试覆盖 4,096 级温控状态、三组各 4,096 个息屏背光组合和 32/64 位请求 | 依赖真实面板选择、校准、合成器和服务权限。仍缺通用特性控制与完整局部高亮请求链。 |
| [触控与指纹](touch.md) | Synaptics、Xiaomi Touch、Goodix 指纹与备用 [GT9916](gt9916.md) 分别核对注册、输入或资源回收。实际触控型号按设备树与探测决定 | 未验证固件、并发中断、解锁、取消或息屏唤醒。 |
| [无线](wlan.md)与[红外](infrared.md) | WCN6750 对应 ICNSS2，QCA6490 对应 CNSS2。两者分别检查 6 个数据包处理函数、统计调用和导出。红外核对 SPI 连线、传输和解绑错误 | 无线固件、服务事件计数、蓝牙、红外波形与实际休眠续航。 |
| [相机、闪光灯和音频](media.md) | 34 个相关模块、4 条相机路由、6 组 MI2S、两颗 AW882xx。手电筒模拟覆盖 768,000 组请求。[相机日志](camlog.md)覆盖 1 至 1,023 字节 | DSP 启动、传感器探测、真实发光和散热、录音通话、扬声器、耳机及日志服务权限。 |
| [DDR 与 UFS](ufs.md) | `mi_memory` 提供 DDR 信息、五项 UFS 只读属性和 `/proc/mv`，检查短描述符、大端字段、容量与同批依赖 | 私有健康报告 `hr` 和序列号未提供。真实寿命字段、厂商字符串及挂起恢复尚待核对。 |
| 其他独立模块 | [九个候选](../tests/verify_modules.py)覆盖无线统计、相机日志、内存、SLA、AKSys、DTP 两端、bootinfo 和 fragmentize。小米源码按固定摘要导入，bootinfo 另修复参数解析与释放 | SLA 与外设服务仍待验证。fragmentize 仅编译检查，未加载或执行内存压力测试。 |

## 后续实机验证方案

本轮到离线验收为止。下列步骤都没有执行，实际操作手机需要用户另行确认。

1. **先审核启动条件。** 确认当前系统版本、配套分区和可恢复的原厂备份。按[装载记录](loading.md)核对模块可见目录、早期与恢复环境、无线文件名、启动参数、主屏选择和验证机制。先明确一种可回退的短时测试方式。缺少恢复能力或镜像不匹配时停在这一步。
2. **优先观察存储和供电。** 首次获准启动后检查 UFS、文件系统、显示、触控、温度、电量和重启原因。遇到存储错误、黑屏、持续高亮、循环重启、温度异常或保护状态不可读时，停止该轮并按已确认的恢复方案回退。
3. **再分项核对服务。** 检查有线供电和断开、待机恢复、无线与蓝牙、声音和摄像头，随后核对 60/120 Hz、息屏、指纹按下与取消。先检查温控、常规照明与熄灭，再决定是否验证更高负载。记录硬件型号、对应提交、配置、触发动作和原始错误，按模块逐项更新进度。

## 早期记录

[首轮九模块结果](build-results.csv)、[111 个 vendor 映射](module-map.csv)和[十个差异模块的旧导入](stock-imports.csv)对应 [51637481198](https://github.com/Piracola/Xiaomi-Civi-1S/actions/runs/51637481198) 前后的基线，保留供追溯。当前状态以本页顶部四组报告、[逐项进度](driver-progress.csv)和对应源码为准。
