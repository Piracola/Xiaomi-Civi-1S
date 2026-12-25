# Civi 1S 相机日志接口

HyperOS V816.0.11.0.ULPCNXM 的[启动配置](https://github.com/gm-stuffs/xiaomi_zijin_dump/blob/46e85ebfda2745999995caa6fbf67489b56eb6a3/vendor/etc/init/hw/init.qcom.rc#L270)引用 `/dev/camlog`。[libcameraopt.so](https://github.com/gm-stuffs/xiaomi_zijin_dump/blob/46e85ebfda2745999995caa6fbf67489b56eb6a3/system_ext/lib64/libcameraopt.so) 的 `cameraopt::MQSMessageManager::sendMessageToMqs` 以读写方式打开该节点，对 256 字节缓冲区中的文本取长度，按该长度写入后关闭。此路径未调用 ioctl。这里只确认了写入端，尚未确认读取端或实机运行情况。

[原厂样本](https://github.com/mseoje05-cell/civi1s/blob/dec45d95f5ca563cc1614532ea6d150a5be75807/vendor_modules/cameralog.ko)与[上述系统的 vendor 模块](https://github.com/gm-stuffs/xiaomi_zijin_dump/blob/46e85ebfda2745999995caa6fbf67489b56eb6a3/vendor/lib/modules/cameralog.ko)具有相同的 SHA-256 值 `065e6b7bb34e31e0f8d85eefab324437a98628a7765d1842a280577d0b8eb606`。[GKI 变体](https://github.com/gm-stuffs/xiaomi_zijin_dump/blob/46e85ebfda2745999995caa6fbf67489b56eb6a3/vendor/lib/modules/5.4-gki/cameralog.ko)的版本信息不同，但两份 ELF 的 `.text`、`.rela.text`、`.rodata` 字节相同，`camlog_send_message` 的 CRC 均为 `0x0b8a021c`。

## 接口语义

原厂模块中 `camlog_send_message(void)` 的 36 字节函数体只有一次对 `printk` 的调用，内容为固定的调试事件。[小米 redwood 实现](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/7d08fb515ffb638ec39b317ff85ff2646520718c/techpack/camera/drivers/cam_log/cam_log.c)与其吻合。[移植实现](../drivers/zijin/cam_log.c)保留该导出与日志级别。调用它不会生成相机消息、打印消息正文或唤醒等待者。

字符设备共享一条待取文本。写入按首个 NUL 前的长度返回，覆盖旧消息并唤醒等待者。关闭也会唤醒，但不会创建或清空消息。存在未读数据时 `poll` 返回 `POLLIN | POLLRDNORM`，读出内容末尾追加一个换行，读完后返回 0。

移植保留 1024 字节存储空间，最多接收 1023 字节并预留换行。过长写入返回 `-EMSGSIZE`，复制失败保留未读数据，短读可继续。原厂 ioctl 未定义具体操作，只记录日志并返回成功。当前实现让未支持的命令返回错误。未改变节点权限或 SELinux 策略。

## 验证

运行 `python3 tests/camlog.py` 可在主机上编译实际文件操作回调，模拟内核的等待队列与用户内存复制。测试覆盖两次独立调试事件、关闭唤醒、短读、覆盖、内嵌 NUL、错误路径，以及 1 到 1023 字节的全部写入长度。主机测试不覆盖多线程调度。实机获准后仍要确认原厂服务能打开节点并正常读写。
