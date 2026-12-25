# Civi 1S 红外发射

原厂和基线都有 `ir-spi.ko`，但使用两套不同的接口。基线的 [rc-core 驱动](https://github.com/Piracola/android_kernel_xiaomi_sm8350/blob/3ef794938be970de06b7d8f80e2cc12df53c57fa/drivers/media/rc/ir-spi.c)接收脉冲时长，自行生成波形。小米 [zijin-s-oss](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/0091b8a2fe6600c7056a0c7f93e1e45af7492c3e/drivers/media/rc/ir-spi.c) 提供 `/dev/ir_spi`，接收用户态已经编码的字节流。只更换别名会让驱动与调用方对数据格式的理解不一致。

## 同机型证据

[公开原厂模块](https://github.com/mseoje05-cell/civi1s/blob/dec45d95f5ca563cc1614532ea6d150a5be75807/vendor_modules/ir-spi.ko) 的 SHA-256 为 `c68321fc4aceaa1cdf646546f0336d2b949c3d7d2cbdbd092bdd7c2698680f4e`。其设备别名匹配 `ir-spi`，包含 `ir_spi_chardev_write`、`ir_spi_chardev_ioctl`，实际依赖 `misc_register` 和 `spi_sync`。在原厂模块的初始化和控制回调中核对到 1,920,000 Hz、32 位字长、150,000 字节初始缓存以及命令值 `0x40046911`，与小米源码一致。该命令沿用 `LIRC_SET_SEND_MODE` 编号，参数是字节数，零表示按每次写入的长度发送。

[原厂 DTBO](https://github.com/mseoje05-cell/civi1s/blob/dec45d95f5ca563cc1614532ea6d150a5be75807/dtbo.img) 零起算第 8 项的机型为 zijin。其 `qupv3_se15_spi` 已启用，子节点 `ir-spi@0` 的片选为 0，总线频率上限为 19.2 MHz。[原厂基础设备树](https://github.com/mseoje05-cell/civi1s/blob/dec45d95f5ca563cc1614532ea6d150a5be75807/dtb.img) 中的 Yupik 与基线都使用 `/soc/spi@a9c000`，GPIO 60 至 63 对应活动态 `qup17` 和休眠态 `gpio`，驱动强度均为 6 mA，禁用上下拉。总线频率上限和波形发送速率分别核对。

## 变更与验证

[补丁](../patches/infrared.patch)仅修改 zijin 红外子节点的 `compatible`，保留电气参数。原有 `ir-spi-led` 仍走 rc-core。新增的 `ir-spi` 路径使用独立设备状态，串行提交 SPI 传输。解绑时停止接收新打开请求，等待当前传输结束，旧文件句柄保留到关闭，禁止继续访问已解绑的总线。

补丁将单次请求限制在小米初始缓存大小以内，并要求 4 字节对齐。控制器上限更低时取更低值。超出范围直接报错。未照搬可无限扩容的行为，也没有放宽设备节点权限或修改 SELinux。原厂服务能否打开设备、最长实际波形长度和红外发射质量仍需实机确认。

[离线测试](../tests/infrared.py)提取补丁后的真实回调，用主机编译器和模拟 SPI 设备验证注册失败、读入错误、多句柄、长度边界、传输失败及解绑后关闭。它还读取构建所得的 DTB、DTBO、模块 ELF，检查总线、引脚、子节点和两套驱动接口。测试不操作硬件，未覆盖真实并发时序或光学输出。
