# YLP-W00：公开板级组件与 ShioOS 的离线配对

这是 Linux 构建机上的开发工具，**不是刷机包、安装器、stage 1、固件或启动方案**。不连接平板、不写块设备、不加载模块。本轮只处理已公开的 YLP-W00 **VB** 基础构成；能识别基础 DTB 的板型，不等于识别了手边平板的具体板次。

## 版本边界

- [板级公开导出](https://github.com/ydog0654/honor-ylp-linux/tree/32b89a3705814aaebb60d6f061794daf8e3a3e02)：Linux v7.4，源码提交 `87b69755cfd30f028f8f8822a7f1ea88036f7d88`。编译环境固定 Nixpkgs `c555305170f8bdcc9d420912c04cdf3d6d61d08c` / LLVM 21.1.8。只有这一版普通（非 trace）配置进入此验收。不可混用旧 CI 的 7.4-rc6 或 QEMU 的通用 6.18 内核、DTB 和模块。
- [ShioOS 侧](https://github.com/ShionShiomi/honor-ylp-linux/tree/c6bf51e1ded9ea01f52603c53eafcf8168aa91c7)：补丁针对这个提交。默认不启用板级模块数据，新选择不改变原 Denial + MCP 的默认 ext4。
- `build-lock.json` 是本次独立实编的模块清单。编译器和源内容相同仍可能受运行环境影响；不匹配会拒收，而非默许另一个构建。若需采用新版本，先单独重跑、审阅它的来源和变化，再更新锁定记录。

## 复验（云或本地普通 Linux；不要在平板上运行）

1. 将随附源码补丁应用到上述 **ShioOS 提交的干净本地副本**，先执行 `git apply --check 补丁文件`。板级源码用上面的**另一仓库的确切提交**。构建目录必须新建，不能指向系统目录或任何设备。
2. 按[固定上游构建指南](https://github.com/ydog0654/honor-ylp-linux/blob/32b89a3705814aaebb60d6f061794daf8e3a3e02/docs/build.md)的 1–3 节进行完整构建（`full`），保留输出目录作为 `OBJ`。仅 `check` 不含完整 Image/模块，不能用于配对。
3. 在 ShioOS 仓库根目录，设置新目录名 `BOARD`（尚不存在）、上一步的 `OBJ`（已存在），以及普通工作目录。需要 Python 3.10+、kmod（depmod、modinfo、modprobe）、dtc（fdtget）、e2fsprogs（debugfs、e2fsck；合成测试另需 mke2fs）。以下只读输入；写出的是新开发目录与 JSON。使用受信的本机构建产物。

   ```sh
   TOOL=nixos/shioos/board-integration
   python3 -IB "$TOOL/test_pair.py"
   python3 -IB "$TOOL/board_pair.py" pack --obj "$OBJ" --out "$BOARD"
   python3 -IB "$TOOL/board_pair.py" verify-board --board "$BOARD"
   ```

   `pack` 检查基础 Image / DTB / 配置、模块机器类型、名称、同套 vermagic 和锁定摘要；将 34 个内置树编译出的**可加载模块**及 2 个外部模块整理至单一 `lib/modules/7.4.0-ylp-preview/`，生成离线依赖索引。两者是 36 份 .ko，不是 36 份内建驱动。根据本次 System.map 与 modules.builtin 检查未解析引用，并对每个模块做 `--show-depends` 只读查找；不执行输出中的加载命令。

4. 任选一种联合输出。新 Nix 表达式仅在显式调用时生效。下例的 `--arg boardDir` 须传不含空白的绝对 **Nix 路径字面量**（例如 `/home/me/shio-work/public-board`，不是带引号的 Nix 字符串）；构建机须支持现有项目所需的 AArch64 builder 或仿真。

   ```sh
   BOARD=$(realpath "$BOARD")
   # A：原 ext4 保持不动；输出引用公开板级目录、原 stage2 和复验报告。
   nix-build "$TOOL" --arg boardDir "$BOARD" --no-out-link
   # B：新的 stage2 另外携带只读模块数据。报告检查镜像内每个 .ko。
   nix-build "$TOOL" --arg boardDir "$BOARD" --arg includeBoardModules true --no-out-link
   ```

   若已有按 M6/M8 的方式构建并校验的固定官方 Denial 发行包，可按原构建传入 `--arg shioDenialAssets /绝对/目录`。两种输出都**不是**启动镜像。B 将经校验的文件放在新代次的 `/etc/shio/board-modules/lib/modules/7.4.0-ylp-preview/`，不注册到系统常规模块路径，不添加 udev 规则、模块加载服务、sudo、网络登录或启动器。故 B 不会使硬件自动工作。原 stage2 的现有服务/账户行为照旧，不改 A 的镜像。此目录只用于匹配内核版本时的只读查验或后续受控集成。

   也可以只检查**已有**两个输入，不创建新的 ext4：

   ```sh
   python3 -IB "$TOOL/board_pair.py" pair --board "$BOARD" --rootfs "$ROOTFS" \
     --generation "$TOP" --report pair.json
   ```

   其中 `ROOTFS` 是普通 ext4 文件，`TOP` 是同配置 Nix 构建的完整系统代次路径。若期望 B，额外加 `--expect-module-tree`，这样 A 不会误通过。所有镜像检查均为只读；报告文件已存在时拒绝覆盖。

## 能说明与不能说明什么

工具验证公开基础 DTB 与真实产物完整性、模块与内核/依赖的一致性、ext4 完整性和标签、三个入口链接、实际镜像中的 ARM64 Denial 与 Flutter ELF、MCP 的入口。**离线配对通过不等于板级内核启动过该用户空间**，更不证明有桌面首帧、触摸可用或 GPU 加速。真实 QEMU 既有验证用通用内核；不要替换为目标板 DTB 去模拟荣耀板。

[上游集成说明](https://github.com/ydog0654/honor-ylp-linux/blob/32b89a3705814aaebb60d6f061794daf8e3a3e02/docs/integration.md)指出，公共基础树含继承的 3200×2136 framebuffer，但原生显示、PCIe0、ADSP 多个关键节点未启用。上游在[单台 VB 的集成测试](https://github.com/ydog0654/honor-ylp-linux/blob/32b89a3705814aaebb60d6f061794daf8e3a3e02/docs/hardware.md)使用了组合 DTB、板型匹配固件、早期用户空间和既有桌面。此开发包不包含相同的完整组合设备树、固件/校准、与设备匹配的 stage 1、整机恢复方案或真机验收。只把公开文件放在一起既不是完整引导链，也不能推断屏幕和休眠可用。获得独立确认且有权使用的配套输入之前，部署判定始终为 **false**。

真产物反例（仅操作子目录中的副本）：`python3 -IB "$TOOL/test_real_failures.py" --board "$BOARD" --rootfs "$ROOTFS" --generation "$TOP"`。这里传 A 的原始 ext4，反例包含“没有内置只读模块的 A 不能冒充 B”。

要由目标用户空间自身解析模块，可在完整 Nix store 可访问的 ARM64 构建机上调用 `python3 -IB "$TOOL/verify_stage2_kmod.py" --generation "$TOP" --board "$BOARD"`；x86-64 主机另加 `--qemu-aarch64 /本机/qemu-aarch64`。只查询依赖，不加载模块；这是用户态查询，不是启动过板级内核。现有手动 CI 将在补丁合入后固定到 Linux 7.4 正式版，但其旧式下载包不包含完整 Kbuild 元数据。本工具的 `pack` 使用完整本地 `full` 输出目录，不把 CI 的精简包当作等价输入。
