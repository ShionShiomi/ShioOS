# M27 · 从 ARM64 initramfs 交接到 M26 NixOS（只读根盘）

本阶段解决 **Linux 内核已开始执行 /init 之后** 的交接：只使用明确命名的只读测试盘，核对大小、ext4 UUID、NixOS init 与 M21 标识文件，然后挂载只读底盘 + RAM 可写层并切到 M26 的真实 init。M25 的首次启动标记卷不变；M26 的根盘和代次也不变。没有制作 Android boot.img、U-Boot 控制树或可刷包。**不要在 Dioxamine 启动或刷入此 CPIO。**

## 实测

- 最终压缩 initramfs 1,018,030 B，SHA-256 `c6d5bc7f2691f622a0c725cce47e496801fe2c2645fd1b3e7ab07a509fc4ac8e`，两次独立构建逐字节相同。
- 新 /init 在通用 QEMU ARM64、官方内核 6.18.68 上实际运行：只给一个以 readonly 打开的 M26 测试盘，ext4 报只读且不回放日志；在 RAM upper 成功写入并确认 lower 没有该文件；switch_root 到 M26 的确定 init；看见 NixOS activation、systemd 262.2 作为 PID 1、完整卸载、正常断电。M26 底盘前后 SHA 都是 `bd109962c9414b141e9cbf3739cd73aaf01fe752e5653c771d2079ee156a023b`。第一次实际运行发现 /dev/fd 链接缺失，修复后相同交接复验通过。
- **7.4 是配置核查，不是本轮执行内核。** 精确 YLP-W00 VB Image 和配置摘要已锁定；initrd/gzip、devtmpfs、Qualcomm UFS 和 PHY、SCSI 磁盘、GPT、ext4、overlay 等必要功能编入内核。不能据此证明真实硬件所有权、驱动探测、实际根介质、引导程序或板级树正确。测试机另从其官方配套 initrd 取了 6.18.68 的 overlay 模块；该通用测试模块不在交付的 stage1 内，模块签名检查产生 taint 提示，没有更改内核验签策略。立即关机这一测试也出现关机阶段的 journal socket 提示，最终全部卸载成功。没有在这里重测桌面或 AI 工具。

## 根盘与挂载边界

没有默认磁盘、按标签枚举、自动选择分区或等待用户输入的 shell。Test launch 必须显式给出一个已由测试平台以只读方式提供的普通块设备名称，以及独立的只读实验授权参数。没有传设备、设备可写、容量不匹配或代次不匹配就停止。启动器不修改设备只读标志，不使用磁盘作 upper/work。ext4 挂载使用 ro,noload；UUID 为测试镜像预置的 `44444444-4444-4444-8888-888888888888`，而不是荣耀平板身份。M19 与 M26 共用这个 UUID，所以另外核对两个实际文件的内容。它们用于版本识别，不是整个文件系统的认证。测试驱动另外在宿主核验整份 M26 的 SHA。

M26 生成的 fstab 仅一行：按标签挂根，无额外分区或 swap。为了不让后续 systemd 按同名标签重新选盘，试验要求 `fstab=no` 和 `systemd.gpt_auto=0`，禁用两种磁盘挂载生成器。见 [fstab](https://www.freedesktop.org/software/systemd/man/latest/systemd-fstab-generator.html) 和 [GPT auto](https://www.freedesktop.org/software/systemd/man/latest/systemd-gpt-auto-generator.html)。这不意味着启动完整 NixOS 后内核或 udev 永远不会探测硬件，因此验收仅隔离单盘虚拟来宾，不用作实机操作指引。真正的 U-Boot/HLOS 交接和介质提供方式仍是独立问题。

## 在普通 Linux 开发机重建

1. `sha256sum -c SHA256SUMS`。获取并校验 [Debian ARM64 busybox-static 1:1.37.0-6+b9](https://deb.debian.org/debian/pool/main/b/busybox/busybox-static_1.37.0-6+b9_arm64.deb)，取出包内 `usr/bin/busybox`。DEB SHA `c833be48abfa16bc19c4966ec93e289ff1ce5d2f1476cad3a57bd105378cd15c`；ELF SHA `7d93682be37cf6ed46699f6fff546b80bf133cf8ec342c2d04bc23387f78bc34`。本次核验了 Debian InRelease 签名、Packages 索引及包摘要。
2. `python3 build.py path/to/busybox new-initramfs.cpio.gz`。输出必须是新文件。Python 3.11+，不需要设备、mount、root 或网络。原内核和根盘核验：`python3 test/inspect_inputs.py Image kernel.config M26.ext4`（需 debugfs）。
3. 已有原 M26 根盘以及 M26 所用官方配套内核/initrd 时，`python3 test/vm.py /path/to/qemu-system-aarch64 M26.ext4 generic-Image generic-initrd new-initramfs.cpio.gz new-log-dir`。断网，只有只读 raw 文件，执行一次最小交接并关机。实际部署映射不是 /dev/vda；该名字只存在虚拟测试场景，不是平板分区建议。

## 来源及许可

源码目录无第三方二进制或复制的上游源码。新的脚本按各自 SPDX 声明。私有 CPIO 含未修改的 Debian BusyBox 静态 ARM64 ELF，BusyBox 的 GPL-2.0-only 及相关组件许可保持原样：[Debian 对应 BusyBox 源码/打包](https://sources.debian.org/src/busybox/1%3A1.37.0-6/)、[BusyBox 版权与许可](https://sources.debian.org/src/busybox/1%3A1.37.0-6/debian/copyright/)、[Built-Using：glibc 2.41-12+deb13u4 源码](https://sources.debian.org/src/glibc/2.41-12%2Bdeb13u4/)。硬件适配来源见[公开 YLP port](https://github.com/ydog0654/honor-ylp-linux/tree/911e9d3f1aacd0346c3b9f434fb3d64266c3364e)。没有重新授权第三方作品或包含原厂私有数据。
