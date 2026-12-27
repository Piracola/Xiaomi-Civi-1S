# Civi 1S 的 UFS 只读诊断

[内核补丁](../patches/ufs-health.patch)把标准描述符和软件统计接入 [mi_memory](../drivers/zijin/ddr.c)。保留原有 DDR 组，在 `/sys/class/mi_memory/mi_memory_device/ufshcd0/` 下提供五个只读属性，另有只读的 `/proc/mv`。当前覆盖范围不包括厂商私有健康报告 `hr` 和序列号。

## 来源与证据强度

同机型[公开原厂 mi_memory.ko](https://github.com/mseoje05-cell/civi1s/blob/dec45d95f5ca563cc1614532ea6d150a5be75807/vendor_modules/mi_memory.ko) 的 SHA-256 为 `ca5efe45b33626dffeffc008b99e422065d3e82fd24ee0cc82c3f1bd3e33cba7`，与[清单](stock-manifest.csv)一致。核对其只读数据和重定位，确认属性名、设备描述符的 35 组名称、偏移与宽度、健康描述符的 5 个字段名、`show_hba` 的 40 个标签及进制格式和 `/proc/mv` 的两行格式。[小米 veux 的字段表](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/61397e524093d1ccb94769b5460825e2eaf8871e/drivers/misc/mi-memory/mi_ufs_info.c#L39-L289)与 [5.4.302 的描述符定义](https://github.com/Piracola/android_kernel_xiaomi_sm8350/blob/3ef794938be970de06b7d8f80e2cc12df53c57fa/drivers/scsi/ufs/ufs.h)共同校验全部 40 个描述符字段。

同一提交的 [5.4.274 原厂 Image](https://github.com/mseoje05-cell/civi1s/blob/dec45d95f5ca563cc1614532ea6d150a5be75807/Image) 的 SHA-256 为 `1edfb64bf2773a4dc9ac2933ef4d662049ea75d112f61239d6324f46595cdc7f`。补丁中的 13 个错误文本均能匹配镜像中独立的换行结尾字符串。触发条件参考[小米同族 UFS 驱动](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/61397e524093d1ccb94769b5460825e2eaf8871e/drivers/scsi/ufs/ufshcd.c)和目标驱动各自的错误分支。字符串只能验证文本，原厂的具体触发时机、重试次数及事件先后仍需对照实机。

## 字段与计数口径

| 接口 | 读数及限制 |
| --- | --- |
| `dump_health_desc` | 返回长度、类型、预寿命终止状态和 A、B 两个寿命估计原始码。保留原厂的 `Device Descriptor` 行前缀。寿命码不直接换算成百分比。 |
| `dump_device_desc` | 按[字段表](../drivers/zijin/ufs_info.h)解码前 43 字节，多字节值按大端读取。`iSerialNumber` 只表示字符串表索引，不解析序列号。 |
| `/proc/mv` | 先输出 DDR 厂商及容量，再输出 UFS 厂商、容量档、型号和修订版。参照[小米 mv.c](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/61397e524093d1ccb94769b5460825e2eaf8871e/drivers/misc/mi-memory/mv.c#L18-L64)，把几何描述符中的 512 字节扇区数折算成整数 GiB，再向上分入 32、64、128、256、512 或 1024 档。折算值 ≤16 或 >1024 时返回错误。型号与修订版保留有效字符串，未照搬同族代码的短缓冲区截断。 |
| `show_hba` | 17 项主机控制器状态、23 项统计。电源模式仅在[切换成功](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/9aba441cf6cd86f1e81ee6a2608e9102b05c52a7/drivers/scsi/ufs/ufshcd.c#L5759)时累计，Hibern8 成功退出次数沿用基线已有的计数及重置逻辑。 |
| `err_state`、`err_reason` | 当前控制器绑定周期内的诊断事件累计数和最近 10 条固定事件名，最新在前。沿用[小米的记录顺序](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/61397e524093d1ccb94769b5460825e2eaf8871e/drivers/misc/mi-memory/mem_interface.c#L48-L65)，改用按主机号隔离的环形缓冲和 64 位十进制计数。无事件时读数为 0、原因列表为空。 |

PA 和 DL 参照[小米按位统计](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/61397e524093d1ccb94769b5460825e2eaf8871e/drivers/scsi/ufs/ufshcd.c#L304-L322)，一次中断中多个有效位可分别累加。PA 的 LINE_RESET 单独计一次，即使没有 lane 错误也计数，沿用基线的 IRQ 处理判定。DME 按有效错误记录累计。[高通原有 err_count](https://github.com/Piracola/android_kernel_xiaomi_sm8350/blob/3ef794938be970de06b7d8f80e2cc12df53c57fa/drivers/scsi/ufs/ufs-qcom.c#L3620-L3659)只统计有限历史中的有效条目，两套总数可能不同。

同一故障可以触发多个诊断事件。例如关链路准备阶段进入 Hibern8 失败，可同时记录进入失败、关链路失败及挂起失败。`ufshcd_abort` 记录处理入口，即使命令随后确认已完成也会保留。`wait_for_dev_cmd_fail` 按[小米口径](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/61397e524093d1ccb94769b5460825e2eaf8871e/drivers/scsi/ufs/ufshcd.c#L2987-L2992)排除已成功清命令的 `-EAGAIN`，连续出现此返回值也不累计。因此不能用 `err_state` 推算独立失败的 I/O 数。

## 安全边界与验收

每次读取按 [Yupik 设备树](https://github.com/Piracola/android_kernel_xiaomi_sm8350/blob/3ef794938be970de06b7d8f80e2cc12df53c57fa/arch/arm64/boot/dts/vendor/qcom/yupik.dtsi#L46) 的 `ufshc1` 定位控制器，核实兼容串和驱动绑定。内核导出 `zijin_ufs_read_info`，只接受四种固定查询，向调用方复制数据，不导出控制器或 SCSI 设备指针。设备引用和设备锁保护绑定生命周期。软件统计不唤醒设备。读取描述符要求逻辑单元 0 在线、运行时电源管理引用有效、控制器可用且未进入错误恢复或电源切换。返回长度、类型、字符串索引或内容无效时拒绝输出，型号及修订版索引与序列号索引相同时拒绝查询。

[生命周期测试](../tests/ufs_lifecycle.py)覆盖申请电源引用前与各项描述符查询前的状态检查，拒绝空白型号和修订号。已发出的命令及同一描述符内部重试无法由这层检查撤销。基线中未找到 `ufshcd_mark_shutdown_ongoing()` 调用点，模拟关机标志只能核对分支。

[标准健康接口](https://github.com/Piracola/android_kernel_xiaomi_sm8350/blob/3ef794938be970de06b7d8f80e2cc12df53c57fa/drivers/scsi/ufs/ufs-sysfs.c#L443-L460)只能核对预寿命终止状态和寿命估计。[小米的 hr](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/61397e524093d1ccb94769b5460825e2eaf8871e/drivers/misc/mi-memory/mi_ufs_info.c#L605-L815)按厂商分派，部分路径使用私有命令或写缓冲区。尚无证据证明标准查询能返回相同报告，因此不创建 `hr`，不发送私有或写入命令，不注册 `dump_string_desc_serial`，不修改安全策略。

在固定内核基线上用 `git -C kernel apply --check --whitespace=error ../patches/ufs-health.patch` 检查补丁。[主机测试](../tests/ufs.c)用 `cc -std=gnu11 -Wall -Wextra -Werror tests/ufs.c -o /tmp/zijin-ufs && /tmp/zijin-ufs` 检查精确文本、截断、短描述符、大端值和容量边界。[两种配置](https://github.com/Piracola/Xiaomi-Civi-1S/actions/runs/51914175414)已核对 `zijin_ufs_read_info` 的内核导出、`mi_memory` 导入及同批版本。后续[构建摘要](build-summary.csv)对应 51916861070。这些检查无法确认真实闪存响应。

待用户另行授权实机验证后，先核对别名、逻辑单元、节点权限和原厂服务读取情况，再与标准健康节点及设备标称容量对照。观察正常负载和休眠恢复前后的读取、延迟及错误记录。不要在系统盘上注入错误、强制解绑或尝试厂商命令。缺少私有属性是否影响服务、不同闪存型号的版本字符串及电源管理并发行为仍待验证。
