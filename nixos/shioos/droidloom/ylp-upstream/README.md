# YLP ARM64 Droidloom 上游适配（2026-12-24 同步）

板级仓库固定到 [a9e922f](https://github.com/ydog0654/honor-ylp-linux/tree/a9e922f4a6a611a9a6dc91bd1eda04f821115592)，相比 M33 所用 911e9d3 新增 13 个提交、30 个 Linux 补丁，现共 78 个补丁、471 个源文件哈希。Droidloom 自身仍为 M40 使用的 d2ceea0，0.1.0-71。板级作者已在公开说明中确认更新后的日用内核通过一次真机 Droidloom 测试；完整 APK、GPU/媒体和功耗矩阵尚未公开验收。这不是 ShioOS 本身的真机测试。

## 可直接合入的配置

这份目录逐字保留上游 GPL-2.0-only 标记的 waydroid.config、filesystems.config 和最终 Kconfig 检查脚本；lock.json 固定原仓库源码。相比早期 M40 候选片段，它增加容器调度/控制组、FUSE、NAT 与 legacy iptables 支持、EROFS 各压缩算法及多个持久文件系统。上游已经包含 Rust Binder、DMA-BUF heap、PSI 和 loop，无需自行猜测。

构建上游独立内核（准备好固定 Linux 提交及 Nix 环境后），使用新工作目录：

```
./build-kernel.sh /path/to/pinned-board-checkout /path/to/linux-git /path/to/new-workdir
```

如需核查已构建的最终配置：`./check-droidloom.sh /path/to/output/.config`。这是上游要求的内建功能检查，不能用未解析的 config 片段代替。实际 Android 用户空间仍使用 M40 的可选 ARM64 Nix 模块，不包含 GApps。上游文档：[构建配置](https://github.com/ydog0654/honor-ylp-linux/blob/a9e922f4a6a611a9a6dc91bd1eda04f821115592/docs/build.md#droidloom-on-arm64)；[硬件状态](https://github.com/ydog0654/honor-ylp-linux/blob/a9e922f4a6a611a9a6dc91bd1eda04f821115592/docs/hardware.md)。

**边界：** 当前已拉取、锁定并对齐配置，尚未编译此新内核、接入 ShioOS 的 M33 实时 FDT 组合入口、构建完整 Droidloom 根盘或启动 APK。M41 的安装候选及其哈希保持不变，不能把新版上游 Image 直接替换到 M41。
