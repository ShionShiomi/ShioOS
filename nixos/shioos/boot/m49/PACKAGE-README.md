# ShioOS M49 — YLP-W00 VB 完整单系统安装候选
这是三个彼此匹配的镜像组成的完整离线安装包，不是仅 boot 组件。
目标设备：HONOR MagicPad3 Pro 13.3（YLP-W00 VB）。尚无真机启动验证。
此包不包括原厂恢复包或 Droidloom；后者所在 M43 尚未与此启动链兼容。

| 文件 | 对应分区 | 内容 |
| --- | --- | --- |
| boot.img | boot_a | M48 U-Boot，96 MiB Android v4，标准无签名 hash footer；不声称 OEM 签名 |
| recovery_a.img | recovery_a | 64 MiB ext4，Linux 7.4 Image、板级 DTB、M41 initramfs、cmdline |
| userdata.img | userdata | Android sparse，展开为完整 2.49 GiB M28 ARM64 NixOS / Denial / AI 动作接口文件系统 |

已逐项重验 M48 selection 绑定的四文件长度和摘要、Recovery UUID、init 的原始源码、root 展开 SHA/CRC、两个 ext4 只读检查和根代次文件，然后对整个 ZIP 回读。保留原厂 A 槽 init_boot、vendor_boot、dtbo、vbmeta、super、metadata、ABL 和 GPT；不包含替代这些内容的镜像。不混用 M41 的直接启动 boot/init_boot，或 M43 的根文件系统。

**警告：userdata 是替换 Android 数据区的持久根盘，刷入会破坏现有用户数据。** 上次真机失败后据报原厂 boot/recovery 刷回、userdata 擦除，设备仍返回 Fastboot。本包只交付配套文件，不自动写设备；在确保原厂可恢复与传输通路可靠前，不建议再写。userdata.img 大于此前设备单次 Fastboot 下载上限，需支持正确 Android sparse 再分块传输的客户端；不得把普通分割文件当作多个独立镜像。现有根盘不会自动扩大或改 GPT。

源代码：https://github.com/ShionShiomi/ShioOS/tree/main/nixos/shioos/boot/m48
完整包只向所有者私有发布；含所有者绑定信息，不公开分发。原 U-Boot GPL-2.0、Linux、AOSP、Debian 和 Nix 组件许可证保持不变；BusyBox 版权随包附带，对应源 https://sources.debian.org/src/busybox/1%3A1.37.0-6/ 。
