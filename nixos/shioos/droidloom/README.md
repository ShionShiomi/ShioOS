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
