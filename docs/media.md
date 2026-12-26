# Civi 1S 音频与相机核对

本次用[公开原厂模块](https://github.com/mseoje05-cell/civi1s/tree/dec45d95f5ca563cc1614532ea6d150a5be75807/vendor_modules)和 [5.4.302 基线](https://github.com/Piracola/android_kernel_xiaomi_sm8350/tree/3ef794938be970de06b7d8f80e2cc12df53c57fa)逐文件比较。32 个音频模块、相机和闪光灯共 34 个文件。基线覆盖了原厂的 170 个设备别名和 648 个导出名。两套基线的同一组模块各有 670 个导出名。名称覆盖只能证明接口存在，不能证明处理逻辑或运行时协议一致。

## 声卡运行需要配套基础设备树

原厂 [Yupik 基础设备树](https://github.com/mseoje05-cell/civi1s/blob/dec45d95f5ca563cc1614532ea6d150a5be75807/dtb.img)第 7 号条目用 6 个节点同时描述 MI2S 的接收与发送。[新版平台驱动](https://github.com/Piracola/android_kernel_xiaomi_sm8350/blob/3ef794938be970de06b7d8f80e2cc12df53c57fa/techpack/audio/asoc/msm-dai-q6-v2.c#L7178-L7249)逐方向读取 `qcom,msm-mi2s-lines`，对应新版 `yupik.dtb` 的 12 个节点。按接口编号配对后，六组收发掩码依次为 (3,0)、(1,0)、(0,3)、(1,2)、(1,2)、(0,3)。新旧接线一致，数据格式不同。沿用整份旧基础设备树会使新驱动无法读到收发配置。

原厂 `mbhc_dlkm` 唯一找不到的导出是 `is_early_cons_enabled`。[耳机检测源码](https://github.com/Piracola/android_kernel_xiaomi_sm8350/blob/3ef794938be970de06b7d8f80e2cc12df53c57fa/techpack/audio/asoc/codecs/wcd-mbhc-v2.c#L1900-L1933)只在串口调试分支使用它。原厂与新版 K9E 声卡均无 `qcom,uart-audio-sw-gpio`，新版模块也无此导入。实际 USB-C 模拟音频路径使用 FSA4480 通知、WCD938x 编解码器和 MBHC。左右两个 AW882xx 放大器地址分别为 0x34 和 0x35。

原厂 `apr_dlkm`、`wcd938x_dlkm` 均未导入 `register_kobj_under_mmsysfs`。两者的新模块都需要该函数，提供者是 `mmhardware_sysfs_dlkm`。恢复环境也要在 APR 前提供它。名字相近的 `mmhardware_others` 导出另一接口 `register_otherkobj_under_mmsysfs`，无法满足此依赖。

## 相机与手电筒共用的通道

原厂与新版的相机模块均直接调用 `qti_flash_led_prepare` 和 `qti_flash_led_set_param`，两者均由闪光灯提供。原厂闪光灯依赖 K8 充电模块，新版应核对当次导出表中 `qti_battery_charger_get_prop` 的提供者。两个相机模块都没有直接调用 `camlog_send_message`。

[原厂叠加层](https://github.com/mseoje05-cell/civi1s/blob/dec45d95f5ca563cc1614532ea6d150a5be75807/dtbo.img)第 8 号条目与新版 K9E 叠加层有相同的四条传感器路径。下表按设备树引用解析，不把逻辑索引当作镜头型号。

| 传感器 | CSI PHY | CCI 主控制器 | 闪光灯索引 | 闪光和常亮通道 | 开关 |
| --- | --- | --- | --- | --- | --- |
| 0 | 1 | 1 | 0 | 0 | 0 |
| 1 | 0 | 0 | 3 | 1、2 | 1 |
| 2 | 2 | 0 | 2 | 0 | 0 |
| 3 | 3 | 1 | 1 | 0 | 0 |

PM8350C 有四个物理通道，设备树另有 ID 为 4 的 `flashlight`。[小米同机型实现](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/0091b8a2fe6600c7056a0c7f93e1e45af7492c3e/drivers/leds/leds-qti-flash.c#L524-L603)经第三个开关路由。原厂模块也包含同名入口及 `qcom,flashlight-current-ma` 属性。基线通用驱动会把该入口当成物理通道，连初始化也按 ID 计算寄存器偏移。

[本次补丁](../patches/media.patch)把虚拟入口从物理通道表分离，按名称核实专用开关 `led:switch_2` 和掩码 2 指向的 `led:torch_1`。亮度受设备树与物理常亮通道上限、现有电池及温控计算共同限制。路由不符时不注册虚拟入口。相机占用、开关定时器活动或保护读数失败时拒绝开启。关闭失败时保留独占，允许再次关闭。补丁保留原有保护参数，增加触发器查询的生命周期保护及初始化失败时的资源回收。

## 相机日志接口

HyperOS V816.0.11.0.ULPCNXM 的[启动配置](https://github.com/gm-stuffs/xiaomi_zijin_dump/blob/46e85ebfda2745999995caa6fbf67489b56eb6a3/vendor/etc/init/hw/init.qcom.rc#L270)引用 `/dev/camlog`。[libcameraopt.so](https://github.com/gm-stuffs/xiaomi_zijin_dump/blob/46e85ebfda2745999995caa6fbf67489b56eb6a3/system_ext/lib64/libcameraopt.so) 的 `cameraopt::MQSMessageManager::sendMessageToMqs` 以读写方式打开该节点，对 256 字节缓冲区中的文本取长度，按该长度写入后关闭。此路径未调用 ioctl。这份相邻版本的证据只覆盖写入端。

[原厂样本](https://github.com/mseoje05-cell/civi1s/blob/dec45d95f5ca563cc1614532ea6d150a5be75807/vendor_modules/cameralog.ko)与[上述系统的 vendor 模块](https://github.com/gm-stuffs/xiaomi_zijin_dump/blob/46e85ebfda2745999995caa6fbf67489b56eb6a3/vendor/lib/modules/cameralog.ko)具有相同的 SHA-256 值 `065e6b7bb34e31e0f8d85eefab324437a98628a7765d1842a280577d0b8eb606`。[GKI 变体](https://github.com/gm-stuffs/xiaomi_zijin_dump/blob/46e85ebfda2745999995caa6fbf67489b56eb6a3/vendor/lib/modules/5.4-gki/cameralog.ko)的版本信息不同，但两份 ELF 的 `.text`、`.rela.text`、`.rodata` 字节相同，`camlog_send_message` 的 CRC 均为 `0x0b8a021c`。

原厂模块中 `camlog_send_message(void)` 的 36 字节函数体只有一次对 `printk` 的调用，内容为固定的调试事件。[小米 redwood 实现](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/7d08fb515ffb638ec39b317ff85ff2646520718c/techpack/camera/drivers/cam_log/cam_log.c)与其吻合。[移植实现](../drivers/zijin/cam_log.c)保留该导出与日志级别。调用它不会生成相机消息、打印消息正文或唤醒等待者。

字符设备共享一条待取文本。写入按首个 NUL 前的长度返回，覆盖旧消息并唤醒等待者。关闭也会唤醒，但不会创建或清空消息。存在未读数据时 `poll` 返回 `POLLIN | POLLRDNORM`，读出内容末尾追加一个换行，读完后返回 0。

移植保留 1024 字节存储空间，最多接收 1023 字节并预留换行。过长写入返回 `-EMSGSIZE`，复制失败保留未读数据，短读可继续。原厂 ioctl 未定义具体操作，只记录日志并返回成功。当前实现让未支持的命令返回错误。未改变节点权限或 SELinux 策略。

## 离线验收与剩余风险

[主机模拟](../tests/media_route.py)从补丁后的 C 源码提取虚拟入口与物理回读回调，用模拟的硬件接口测试错路、忙、亮度缓存与已接受值不一致、限流、错误回滚、关闭重试和 768,000 组请求。物理节点回读的是驱动已接受的设置。写入成功或亮度回读都不足以证明实际点亮、电流和散热效果。[构建检查](../tests/media.py)核实设备树接线、同批模块依赖、导出名称和闪光灯回调。两组旧构建都因缺少新路由被正确拒绝。

[`python3 tests/camlog.py`](../tests/camlog.py) 在主机上编译文件操作回调，检查调试事件、关闭唤醒、短读、覆盖、内嵌 NUL、复制错误和 1 至 1023 字节的全部写入长度。未覆盖多线程调度。目标系统的服务权限和实际读写仍需实测。

获准试机后，先核对实际使用的设备树、加载顺序、音频 DSP 初始化和充电温控状态。再验证扬声器左右声道、耳机插拔、通话和录音、各摄像头预览、相机与手电筒互斥及熄灭。遇到异常发热、熄灭失败或重复探测失败应立即停止。当前没有实机验证。
