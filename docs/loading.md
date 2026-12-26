# 保留 HyperOS 的装载核对

[原厂清单](stock-manifest.csv)记录了文件位置。两套 5.4.302 都是 qGKI，需使用同一次构建的内核、配套设备树和独立模块。目标仍是保留原厂 Android 和 HyperOS。此处仅给出离线依赖关系，未生成分区镜像、替换启动脚本或操作手机。

## 原厂启动脚本的实际行为

已从[小米 0.12.0 更新包](stock-sources.md)读取两个脚本，并确认以下公开 0.11.0 链接所指文件逐字节相同。

| 脚本 | 0.12.0 SHA-256 | 影响 |
| --- | --- | --- |
| [vendor_modprobe.sh](https://github.com/gm-stuffs/xiaomi_zijin_dump/blob/46e85ebfda2745999995caa6fbf67489b56eb6a3/vendor/bin/vendor_modprobe.sh#L8-L46) | `92d40f9514afe2b1a7c97bad06b1c1655e554dbcfc959d07b6cbdcd50f9c47a9` | 先列举普通目录并试装，失败则换到 5.4-gki。后台批量装载时跳过 qca_cld3_wlan、cnss2、fragmentize。 |
| [init.target.rc](https://github.com/gm-stuffs/xiaomi_zijin_dump/blob/46e85ebfda2745999995caa6fbf67489b56eb6a3/vendor/etc/init/hw/init.target.rc#L38-L40) | `227bf154a751d2c77a085b7b494457c6b707464082c1d569db58f24fc257eaa0` | early-init 执行上面的脚本，再主动请求 30 个音频和平台名称。[early-fs](https://github.com/gm-stuffs/xiaomi_zijin_dump/blob/46e85ebfda2745999995caa6fbf67489b56eb6a3/vendor/etc/init/hw/init.target.rc#L84-L87) 对两目录再次请求 cnss2、icnss2。[boot](https://github.com/gm-stuffs/xiaomi_zijin_dump/blob/46e85ebfda2745999995caa6fbf67489b56eb6a3/vendor/etc/init/hw/init.target.rc#L269-L271) 还请求 qca_cld3_wlan 和 qca_cld3_qca6390。 |

在 30 个显式名称中，28 个存在于普通 vendor 目录。另一个 `cdsprm` 在原厂 vendor 的 GKI 目录，目标已内置。`tfa98xx_dlkm` 不在任何一份原厂模块清单里，K9E 声卡有两颗 AW882xx。两个目录均无 `qca_cld3_qca6390.ko`。这些额外请求必须在系统集成时逐一核对，不能用空模块来让调用返回成功。批量逻辑存在并行加载，单照抄 modules.load 的行序不足以保证成功。

## 可验证的依赖关系

[Android 的早期模块装载机制](https://source.android.com/docs/core/architecture/kernel/kernel-module-support)依赖可见目录、加载清单与依赖表。新构建应重新生成匹配文件名和内核的依赖、别名和软依赖元数据。原厂脚本的路径、文件名、内部模块名要分别验证。下列结果均为离线约束。

| 阶段 | 要核对的关系 |
| --- | --- |
| 最早期 | 原厂 vendor_boot 的 45 个 GKI 候选全部改为内置。PDC 用 IRQCHIP_DECLARE 进入早期中断表。模块版先提供同批的 msm_drm，内置版移除该加载请求，避免后续重复。 |
| 常规启动 | 闪光灯由新的 qti_battery_charger_main 提供电池读数，再供 camera 使用。原厂 K8 文件名改变。保留电池和温控路径，核对所有显式请求。 |
| 无线 | 本机按 WCN6750 走 icnss2 和 mi_cnss_statistic，另一个构建只用于 QCA6490 的对照。两份 WLAN 驱动的内部名均为 wlan，不能同时加载。原厂 6750 文件名和新产物 wlan.ko 存在差异。 |
| 音频 | 先满足 mmhardware_sysfs_dlkm，再装 APR 和 WCD938x。还要遵守 machine_dlkm 对 bt_fm_slim 的前置软依赖。声卡需要 [Yupik 基础设备树的六组收发节点](media.md)。 |
| 恢复环境 | 依次核对 q6_pdr_dlkm、q6_notifier_dlkm、snd_event_dlkm、mmhardware_sysfs_dlkm、apr_dlkm、adsp_loader_dlkm。原始恢复脚本第 4 个文件缺失，新增项来自实际新 APR 导入。 |

`inventory.json` 中 `dependency_order` 覆盖所有已编译独立模块，用于检测环和缺失项。`load_plan.early` 和 `vendor_after_early` 只描述从原厂需求推导的一种可行顺序。`deferred` 是后者的末尾子集，不能再加载一次。恢复环境另列。`not_requested` 保留未进入该计划的模块，包含内存压力测试 fragmentize。未分别执行 init、modprobe、udev 或 Android 服务，不能据此确认实际的文件访问权限、参数、自动加载、重复请求和失败回退。

## 设备树与启动限制

工作流直接使用 `fdtoverlay` 将本次构建的 yupik.dtb 与 zijin-sm7325-overlay.dtbo 合并，[核验程序](../tests/board.py)逐级检查父节点状态、UFS 控制器到 PHY 的引用、无线芯片、手指触控和指纹设备、两颗功放、红外、闪光灯以及充电散热映射。原厂对照来自校验过的 vendor_boot 中的基础树索引 7 和 dtbo.img 索引 8。两份索引从 0 起算。dtbo.img 的 SHA-256 为 `3eda69942e20bceff4c62041681869b850993a9a61cd985bbc3f44a63aebedcd`，与 0.12.0 的目标摘要一致。

两边都存在 K9E 面板，默认引用却是模拟面板。启动加载器仍需给出正确的主屏名称，[显示探测代码](https://github.com/Piracola/android_kernel_xiaomi_sm8350/blob/3ef794938be970de06b7d8f80e2cc12df53c57fa/techpack/display/msm/dsi/dsi_display.c#L6173-L6191)才会选中正确节点。离线合并不能证明启动时机、供电时序或实际选择，报告固定保留 `boot_panel_selection_verified=false`。
