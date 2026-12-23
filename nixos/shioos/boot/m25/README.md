# M25 · YLP-W00 VB 公开读卷器的 Linux 内容卷

这是 **M24 板级 U-Boot 能读取的文件系统格式**，不是 Android boot.img、不是整盘或可刷分区，也不是包含桌面的 NixOS 根盘。编译出的板级代码先要已从合法支持的入口运行、拿到可信控制树/启动选择及原厂运行时树，并定位正确卷，才会进入这次验证的读取阶段。没有把本卷装进设备，没有把生成的文件系统 UUID 当作平板标识，没有生成硬件选择记录。**勿在 Dioxamine 中启动或刷入本卷。**

## 生成了什么

独立的 64 MiB（16,384 × 4,096 B）干净无日志 ext4 文件，严格特征位为 0 / 0x42 / 3。四个启动文件位于卷根目录：24,343,040 B 的板级 Linux 7.4 内核、118,518 B 的 VB 基础树、561 B 的 gzip 最小 initramfs、27 B 的 cmdline。另有 ext4 工具创建的空 lost+found。PID 1 仅尝试在继承的标准输出写一个标记，然后等待；不挂载分区，不运行服务，不启动桌面，不保证能在实机屏幕上看到标记。

本轮两次独立从相同组件构建得到完全相同的卷；随后 ZIP 和散装文件两个构建入口也对比相等。
- 原始 67,108,864 B：`32b13ce9b241a3a40dc9c8f1d25c803c68c7d092ce2c3a7d1595efc376be7536`
- 私有 .ext4.zst 6,733,531 B：`a5e5062ecac3cb5a5739cf9c2d8686f3b0af3a2ede10099af12b8b7414ab01c3`
- e2fsck 五阶段检查、debugfs 四文件逐字节提取、zstd 解压回读均通过。

## 在开发机复现（不接平板）

需要 64 位小端 Linux、Python 3、e2fsprogs（本次为 1.47.2，mke2fs/debugfs/e2fsck 在 PATH）、C 编译器、OpenSSL 和 libfdt 开发文件。先 `sha256sum -c SHA256SUMS`。以下输出目录须不存在。

1. 已持有之前交付的“真机移植输入组件-非刷机包.zip”，运行 `python3 build_volume.py 组件包.zip output`。也可以把三个已核对的文件命名为 `Image`、`kaanapali-honor-ylp-w00.dtb`、`firstlight-initramfs.cpio`，同精确板级 `kernel.config` 一起放到普通目录，运行 `python3 build_volume.py --components components output`。构建器仅接受锁定的三个内容摘要。上游内核及 DT 输入来自[公开版本](https://github.com/ydog0654/honor-ylp-linux/tree/911e9d3f1aacd0346c3b9f434fb3d64266c3364e)，最小 PID 1 和 CPIO 源码在[本仓 M22](../m22/source/initramfs)。
2. 按[上游说明](https://github.com/ydog0654/honor-ylp-linux/blob/911e9d3f1aacd0346c3b9f434fb3d64266c3364e/u-boot/README.md)准备指定提交并应用其公开板级补丁。用 `sh host/build-test.sh /path/to/prepared-uboot host-out` 编译源自同一树、11 份源文件/头文件逐个核对 SHA 的宿主测试程序。
3. `python3 host/test-volume.py host-out/verify output/*.ext4 output/manifest.json`。本次 14 项预期结果匹配：两次接受正确卷（每次 99 次块读、四个摘要通过、finish 回调一次），12 次拒绝不匹配输入或模拟短读。记录在 evidence。测试不需要 root、挂载、原厂固件或设备连接。

## 测到了哪一步

真实原版 C：ylp_read_volume → clean_ext4/load_release/exact → ext4fs_probe/mount/open/read → inode/extent 寻址 → 板级补丁版 fs_devread。回读数据由原分支核对四项长度与 SHA-256。宿主只把底层块读映射到普通只读文件，用普通进程内存替代板级物理地址，提供已知的测试期望记录、OpenSSL SHA 函数及独立 finish 回调。这个回调调用原版 ylp_image、libfdt 结构检查，不是实际整板的 finish、ylp_tree、控制器停机或跳入内核。硬件状态提示没有编入宿主测试。读卷器没有替换为 debugfs；后者只用于独立交叉检查。此项没有运行 AArch64 板级 ELF、模拟器或实机，也没有验证上游私有开发引导器（其卷契约与公开版本不同）。

## 来源与许可

本目录发布独立构建器、宿主适配器与测试记录，不复制 U-Boot/Linux 源码、第三方补丁、二进制、原厂镜像、真实设备摘要或私有参数。源码各文件按各自 SPDX 声明；不对上游文件追加授权。原始 [U-Boot COPYING](https://github.com/u-boot/u-boot/blob/e82ab63cb18f9abefde245ac9757e112749dcabf/COPYING)、[板级来源/许可](https://github.com/ydog0654/honor-ylp-linux/blob/911e9d3f1aacd0346c3b9f434fb3d64266c3364e/LICENSE.md)、[Linux COPYING](https://github.com/torvalds/linux/blob/87b69755cfd30f028f8f8822a7f1ea88036f7d88/COPYING)。私有卷中内核及 DTB 的来源和适用许可不变；此文档不授予额外二进制分发许可。
