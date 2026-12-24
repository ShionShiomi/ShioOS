# ShioOS
为 AI 汐设计的原生 Linux 系统实验：在 NixOS 上给她一个能观察、写入并运行应用的本地环境。荣耀平板 MagicPad3 Pro / YLP-W00 是长期移植目标。**这里的系统验证来自通用 ARM64 虚拟机，不是可刷入这台平板的 ROM。**

## 现在能用什么？
- **M43，Droidloom 独立系统代次**：实际构建全新原生 ARM64 NixOS 代次与 32 GiB ext4，包含 M42 新内核/67 个匹配模块、Denial、AI、Droidloom 原版 Android 镜像；632 路径闭包及镜像内容验证通过，26.1 GiB 非保留空闲。尚未真机引导或启动 Android Framework，不替换 M41。[独立构建源码与证据](nixos/shioos/droidloom/staged/README.md)
- **M41，单系统安装候选**：实际板级 Linux 7.4、持久根盘入口及完整 Android sparse ext4 三件套已构建。未验证物理引导与刷写通路，不能把候选当成正式可安全刷入的 ROM。[安装候选的源码与边界](nixos/shioos/boot/m41/README.md)。
- **Droidloom 安卓兼容**：M40 ARM64 NixOS 可选包与真实虚拟机 Binder/Android 原生命令已验证；更新的板级上游报告真机 Droidloom 测试通过。已同步[上游固定内核配置](nixos/shioos/droidloom/ylp-upstream/README.md)，M42 的 ARM64 离线 Nix 软件包已真实构建，10 个 ELF 及动态依赖核验通过；尚未验收实机 Android Framework。
- **M28，修复 ARM64 固定 GNU 动作的子进程握手超时**：实际 Nix MCP 测试 sort/wc 共 10/10，创建、读回、监视器及拒绝越界/覆盖均通过，保持原权限和时限。[修复与证据](nixos/shioos/tests/m28/README.md)。原 M26 根盘不变；[新版完整 M28 根盘](nixos/shioos/tests/m28/stage2/README.md)已另行构建并从盘上入口通过 10/10。
- **M26，AI 动作接口已进入 ARM64 根盘**：保留 M19 原代次并装入 M21，实际通用 ARM64 启动测试验证普通用户 MCP 握手、读取授权拒绝写入、创建文件及内容读回、监视器初始就绪。GNU sort 返回 `spawn_failed`，完整动作验收未通过；[构建与测试证据](nixos/shioos/tests/m26/README.md)。这是派生 stage-2 根盘，非平板启动镜像。
- **M21，可选专用项目工作区**：汐可以在你明确授权的普通用户目录中读写资料、用真实 GNU 工具处理文件、启动和观察本会话的项目监视器。[安装和本地 MCP 配置](nixos/shioos/actions/WORKSPACE.md)；已单独合入 M26 派生根盘，原 M19 不变；不是整机 Root 或平板验证。
- **M19，已验收的 ARM64 stage-2 根文件系统**：NixOS + Denial 桌面 + 原只读 shioctl。B 版带 36 个公开板级模块作为不加载的数据。原始 ext4 为 2,677,014,528 字节，SHA-256 `f4efbe374f20649869f0eb97419d4f0200eabfa476dbd1d53c61b936903c80fb`。后来恢复出的同一代次 ext4 为 `2625a838…`，字节与历史盘不同；[完整双摘要](docs/versions.json)。它不是含平板启动链的烧录镜像，本源码树不含该二进制。
- **M20，新增可选本地动作**：AI 可以创建和按版本修改笔记、运行两种固定任务（GNU sort/wc）、启停本会话启动的索引应用。实际普通用户测试从 40 字节的三行待办写起，排序去重后写回 27 字节；同一进程看见新版本，计词 4，停止返回 0。[动作工具及约束](nixos/shioos/actions/README.md)
- **公开版进一步收紧了同名 systemd 用户单元**：只能查状态，不替用户启停未验证来源的单元；汐自己启动的预览进程仍可正常启停。动作默认关闭，不监听网络，也不存在不经确认的任意 Root shell。**M20 不是已写入 M19 根盘的更新。**

## 先试用户空间，不要刷平板
在普通 Linux 用户下运行（Python 3.10+、GNU coreutils、systemctl 可执行文件；不用 sudo）：
```sh
python3 -IB nixos/shioos/actions/tests/run.py
```
临时笔记会自动清理，测试不会启停宿主系统服务。有 Nix 时可构建原生软件包并测真正的安装入口：
```sh
pkg=$(nix-build --no-out-link nixos/shioos/actions/native.nix --arg ownerUid "$(id -u)")
SHIO_TEST_ENTRY="$pkg/bin/shioctl-actions" python3 -IB nixos/shioos/actions/tests/test_m20_stdio.py
```

## 源码与系统构建
- [系统/桌面/AI 的实际源码](nixos/shioos/) · [公开板级集成与校验](nixos/shioos/board-integration/) · [M19 存储及验证工具](nixos/shioos/tests/m19/)
- [如何从固定的公开基线组装 M19 / 当前完整源码](docs/reproduce.md) · [版本与验收范围](docs/versions.json) · [许可和来源](LICENSE.md)
- 不含真实用户会话、账号、真机原始备份、设备唯一标识、私有板级固件/校准或刷写工具。设备引导、恢复、显示和触控均需单独验证。公开的 Linux 板级实现来自 [ydog0654/honor-ylp-linux](https://github.com/ydog0654/honor-ylp-linux)，ShioOS 并不代表上游或荣耀。

## 真机启动格式研究
[M22 AOSP v4 离线研究工具](nixos/shioos/boot/m22/README.md)：只验证打包和解析，不是可刷镜像，也未在平板真实启动。

[M23 配套 vendor_boot 离线研究](nixos/shioos/boot/m23/README.md)：官方格式与原版 U-Boot 局部解析成功，非已验证真机启动镜像。

[M24 YLP-W00 U-Boot 交叉编译](nixos/shioos/boot/m24/README.md)：实际板级 ELF 已构建，但尚无对应控制 DTB，未部署。

[M25 板级原生 Linux 启动内容卷](nixos/shioos/boot/m25/README.md)：实建 64 MiB ext4，并通过上游实际 C 读取路径的 14 项宿主测试；需合法已运行的板级 U-Boot 与匹配设备启动信息，不能直接 Dioxamine 启动或刷入。

[M27 只读根盘的早期启动交接](nixos/shioos/boot/m27/README.md)：1,018,030 B ARM64 initramfs，在通用 ARM64 6.18.68 参考环境从 /init 切入 M26 NixOS，底盘 SHA 不变；7.4 板级内核仅核查配置，尚未经真机启动。
