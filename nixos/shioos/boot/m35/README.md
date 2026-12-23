# M35：供 M28 根盘使用的 Android v4 init_boot 组件

这是实际的独立 generic ramdisk：标准 Android v4 外壳，无 kernel；内含 LZ4 legacy 压缩的 CPIO、静态 ARM64 BusyBox 和 ShioOS 自己的 /init。不是完整系统或可刷包，不要通过 Dioxamine 启动。未修改签名、AVB 或官方授权策略。

**离线已过**：两份独立构建逐字节相同；官方 AOSP 解包后内核零字节，ramdisk 一致；独立 v4 头/填充检查，LZ4 解码，10 个 newc 条目逐项核对；真实 M28 整盘 SHA、卷、Nix init、修复后的 AI 组件与三个链接逐一读回。参数解析及负向验证见 result.json。未启动这份新 /init、未运行 QEMU、未碰平板。此前 M27 的运行结果不是 M35 的真机证据。

## 输入与交接前提

M34 是板级 kernel-only v4 文件，本件是 generic-only v4 文件；M28 私有 ext4 是单独的 stage-2 依赖。还需要受支持的引导入口、匹配的 vendor 引导信息与 DT、内核可用的实际根介质映射和交接配置。M32/M33 的构建记录表明 Linux 7.4 编入 legacy-LZ4 解码支持，不能证明真机接受此文件、识别 UFS 或进入 M28。

启动方须明确提供四个单次参数：`shio.test=ro-m28`、`shio.rootdev=<由平台明确提供的单一只读块节点>`、`fstab=no`、`systemd.gpt_auto=0`。不指定、猜测或扫描真实分区，不接受间接链接、可写设备或未知目标。运行时先核实只读、精确长度和整个原始 M28 ext4 的 SHA-256 及 UUID，再按 ro,noload 挂载；验证代次、包内容标识和链接；RAM upper/work 承担临时写入，然后才尝试交接给 NixOS。全盘校验要读约 2.68 GB，启动耗时未经测量。普通 Android 文件不是自动可用的块介质。这一实验契约不是完整安全启动认证，也不会沙箱化后续 NixOS。

## 普通 Linux 开发机复现

输入：已持有的 M28 普通 ext4 文件（2,677,014,528 B、SHA 069413d0b681960bd24c0693eba78163970fe95f4ebc898fe52a6ebdfb631f17）；ShioOS 源码 4731f77c118cd799f1d0c4c07f8f9c6c8b030d9c；[AOSP mkbootimg](https://android.googlesource.com/platform/system/tools/mkbootimg/+/954bc3ead5e679005fddf3484d247f2557b3c2c9)；[Debian BusyBox ARM64 包](https://deb.debian.org/debian/pool/main/b/busybox/busybox-static_1.37.0-6+b9_arm64.deb)内未改动的 usr/bin/busybox。使用 Python 3.11+、debugfs、lz4 v1.10.0。输出路径必须不存在。

    python3 -IB build.py --root /path/to/M28.ext4 --project /path/to/ShioOS --aosp /path/to/mkbootimg --busybox /path/to/busybox --out new-output
    python3 -IB test.py --project /path/to/ShioOS new-output

M27 脚本沿用原 MIT 声明。私有组件含 Debian BusyBox；保留[对应源码](https://sources.debian.org/src/busybox/1%3A1.37.0-6/)、[版权和许可](https://sources.debian.org/src/busybox/1%3A1.37.0-6/debian/copyright/)及[静态链接的 glibc 对应源码](https://sources.debian.org/src/glibc/2.41-12%2Bdeb13u4/)。AOSP 工具在主机运行，依其 Apache-2.0 声明，不复制到目标。公共目录不含二进制、密钥、原厂备份或私有文件系统。
