# M40 — Droidloom ARM64 experimental integration (not a tablet image)

Droidloom 0.1.0-71 native host binaries and image, and unchanged base
0.1.0-49, were fetched directly from the upstream public package release.
All three SHA-256 digests matched GitHub's asset metadata; the detached
signatures also verified against the upstream-documented signing fingerprint.
No Google apps were fetched. No upstream binary is copied into this project.

## Real VM result

On a disposable ARM64 QEMU snapshot of the exact M28 ShioOS root (NixOS
27.05), using the official Debian 6.12.122 generic guest kernel and an initramfs
with its needed modules, systemd reached stage 2. The upstream ARM64
droidloomctl, doctor and GPU selector executed using the M28 glibc. Binder,
hwbinder and vndbinder ioctl(BINDER_VERSION) each returned 8. The genuine
Android system EROFS and vendor ext4 were attached as read-only virtual disks.
The Android runtime APEX was extracted into temporary RAM, mounted read-only,
and the unchanged Android toybox reported 0.8.13-android as UID 1000 in a
read-only chroot, exit 0 (the missing Android-generated linkerconfig was
warned about). This is native Bionic userspace execution on the ARM64 VM,
**not Android framework boot, an APK launch or Droidloom windowing**.

The official doctor returned 0, but the actual upstream GPU selector rejected
the QEMU virtio-pci render node. Do not confuse the pass code with readiness:
Droidloom requires a supported GPU driver and the published ARM64 image
does not include a virtio/software graphics fallback. No GPU identity spoof,
driver or security bypass was attempted. The guest powered off; the M28
root's full SHA-256 was unchanged.

## Board kernel gap

The exact final M33 configuration was extracted from the embedded IKCONFIG
inside the M38 split image, matching the already published M33 config digest.
Unlike the generic Debian test kernel, **Linux 7.4's Binder driver is Rust**.
The current M33 kernel lacks Rust/Binder, loop block devices and EROFS,
and DMA-BUF heaps and PSI are disabled. The candidate kernel fragment
must be separately merged and rebuilt with a matching Rust toolchain and
real Kconfig, verified and then tested on hardware. It has **not** been
compiled; M38 and MagicOS are unchanged. The ARM64 GPU still needs real Adreno
verification, and storage and Android framework startup remain unresolved.

## NixOS integration

Import this optional module in the ShioOS configuration, and explicitly enable
only once the target kernel and render node are ready:

    imports = [ ./nixos/shioos/droidloom/module.nix ];
    programs.shioDroidloom.enable = true;

The default is disabled, with no Droidloom mount or automatic boot.
When enabled the module uses pinned release URLs and hashes, imports the
upstream runtime services, and mounts the package's files read-only.
The upstream setup prompts for the local user's administrator approval; no
unattended root grant is introduced. The upstream Nix package has been
adapted for aarch64/no gapps; it keeps autoPatchelf confined to host
programs, leaving Android files unaltered. Actual NixOS module evaluation on
pinned nixpkgs c555305... confirms the disabled/default path and enabled
ARM64 derivation, package sources, read-only bind mount, and no automatic
daemon/user service start. **The full Nix derivation has not been built**.

Run the board config audit with the actual final .config; exit 2 means
required options are missing. The candidate fragment is not a flashable file.

Upstream provenance: https://github.com/denialwm/droidloom/tree/d2ceea0fa630261c8dfeb95ca2d2813c90ba8593
Install: https://github.com/denialwm/droidloom/blob/d2ceea0fa630261c8dfeb95ca2d2813c90ba8593/docs/INSTALL.md
Kernel 7.4 Android Binder Kconfig: https://github.com/torvalds/linux/blob/v7.4/drivers/android/Kconfig
Kernel EROFS: https://github.com/torvalds/linux/blob/v7.4/fs/erofs/Kconfig

Nix package/module adapted from Droidloom's GPL-3.0-or-later packaging; see
UPSTREAM-LICENSE. This evidence uses the exact prior M28 root and signed
upstream releases, not private Android user data or stock firmware.

## 2026-12-24 18:43 更新

同款荣耀平板的上游新增实际 Droidloom 适配，作者报告一次真机测试通过。新使用的 [上游固定配置和独立构建入口](ylp-upstream/) 取代 M40 早期猜测的内核候选片段；该上游版本尚未编译进 ShioOS，也未替换 M41。

### 为 YLP 单系统准备安卓存储

M41 的初始 ext4 只有约 2.49 GiB，而 Droidloom 官方建议至少 20 GiB 空闲。未来的独占 userdata 安装版可明确启用 `programs.shioDroidloom.prepareYlpStorage = true;`（默认关闭）。这个服务仅在根挂载、GPT 分区名、物理容量、文件系统 UUID 和 ShioOS 安装标记均匹配时在线扩大已有 ext4；不格式化、不改变分区表，也不处理其他设备。准备失败则阻止 Droidloom 守护进程启动，不影响普通 Linux 进入 multi-user。该功能尚未进入 M41，也未经真机执行。

## M42：实际 ARM64 NixOS 软件包

x86_64 主机通过 `package-arm64-cross.nix` 实际构建了 ARM64 软件包。显式使用目标 glibc 的动态链接器元数据，并将 ARM64 Wayland 服务器库作为直接链接依赖：之前的跨架构打包会跳过 ARM64 ELF，或者因三个程序缺少 libwayland-server.so.0 失败；修正后 autoPatchelf 报告零缺失。10 个宿主程序的 AArch64 interpreter、28 项直接依赖及 Android 原版镜像哈希已检查，所有镜像均不修改。构建结果与离线验证见 cross-build-result.json / verify-cross-package.py。完整闭包可由管理员离线导入，再通过本模块 package 选项使用。没有在真实设备开启 Android Framework、GPU、APK，也未覆盖 M41。

在 x86_64 Nix builder 上复现软件包：

```
nix-build package-arm64-cross.nix --no-out-link
```

这只在 x86_64 主机解包和重定位上游预编译 AArch64 ELF，不在 x86_64 运行 Android、不伪装 GPU。标准 ARM64 NixOS 原生构建仍使用 package.nix。预构建的闭包导入后，模块的 package 选项可以绑定真实 store path；已实际求值该覆盖模式及独占 userdata 的可选扩容服务。
