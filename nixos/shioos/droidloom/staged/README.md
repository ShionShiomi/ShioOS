# M43 — 真正集成 Droidloom 的独立 ShioOS 代次（非直接刷机包）

M41 的 stage-1 固定旧 M28 代次，且 2.49 GiB ext4 不足以装下 Droidloom。实测 M28 原根盘有 501 个已登记 Nix store 路径；M42 的 237 个运行时路径中有 145 个复用，92 个需要新增。M43 创建新的原生 AArch64 NixOS 代次，而不是向旧盘偷偷置入文件；使用 M42 的真实 Image、67 个匹配模块、Droidloom 及 M28 的 Denial/AI 运行包。实际在隔离、无网络的 AArch64 构建来宾上完成 Nix 代次构建并导出 46 个新输出，宿主导入校验了全部 632 个依赖。构建来宾只用于 native Nix 编译，未运行 Droidloom、未测试平板引导。

## 源码及输入

- `profile.nix`：完全独立的新系统代次，外部启动器，不运行 bootloader 安装；绑定 M42 实际 Image、模块、AI 及 Android 容器。保持登录凭证锁定，不自动启用安卓框架或授予 Root。
- `bind-stage1.py`：仅在真实已构建的 NixOS 代次存在、引用实际 AI 和 Droidloom 包、M42 内核/配置/模块匹配时生成 stage-1；没有设备写入。要求新的 root UUID `44444444-4444-4444-8888-888888888843` 与模式 `shio.install=ylp-droidloom-v2`，M41 的旧 root 或旧启动组件不匹配。额外检查运行中内核的嵌入配置以及新 init 和 Droidloom 可执行文件摘要。
- `pack-stage1.py`：由固定 ARM64 BusyBox、绑定的 stage-1 和 M42 Image 生成标准 Android v4 结构组件（未签名、不是可直接刷入的文件），不调用 fastboot 或进行任何设备修改。
- `expandedRoot`：真实新代次的完整 Nix 闭包与注册表，先离线扩容到 32 GiB ext4，至少 20 GiB 非保留空闲空间；不在设备上重新分区或在线扩容。

输入 Nixpkgs 固定 `c555305170f8bdcc9d420912c04cdf3d6d61d08c`，递归 SHA256 `sha256-P2MPChVGraSc3Lt8RCUpTwu07reSinLxqmVV/rzq2io=`。从已授权的 M28/M42 发布中导入精确 store 闭包，再在能够真实执行 AArch64 的 Nix builder 上实例化并构建 `nativeGeneration`；在已含这些注册输出的主机上构建 `expandedRoot`。`example-inputs.nix` 固定本次真实的输入路径，可传 `--arg nixpkgs /path/to/pinned/nixpkgs`；没有实际所需输出的主机不能把求值结果当作已完成的代次。

本包依然不是荣耀官方签名镜像，也没有证明 Bootloader 会接受、物理 USB 批量传输稳定、Android Framework 与 Adreno 图形应用实际可用。**M41 不变，两套组件禁止混用。**
