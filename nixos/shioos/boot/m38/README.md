# M38 — native ARM64 RAM-resident bring-up component

Preserve MagicOS. The tablet's verified super layout has no unallocated space, and userdata is intentionally untouched. This stage has no dependency on a persistent root block device. It does not mount any partition, expose network services, or alter Android metadata, the other slot, firmware or security policy.

- Kernel: byte-identical M33 board-specific Linux 7.4, packaged as M34 vanilla Android v4 kernel-only.
- Generic ramdisk: real static ARM64 BusyBox, independent PID1, RAM root verification, proc/sysfs/devtmpfs/tmpfs only, local console banner and shell, local read-only hardware presence helper.
- Standard split pair: matches the roles and sizes of the existing Android 16 split boot/init_boot format. The stock matching vendor_boot, dtbo and real firmware handoff have not been validated with this pair.
- Additional combined v4 container is a **format alternative only**, not the stock split layout; no proof that this bootloader accepts it for any operation. Neither layout is a deployable or authorized flash image.

Both new containers were built twice, official AOSP unpack recovered exact kernel and/or generic ramdisk; independent header/payload/padding and CPIO checks passed. The exact new compressed archive was run on generic ARM64 QEMU Linux 6.18.68 with no drive or NIC. It entered the independent PID1 RAM stage and a real BusyBox console, `shio-status` returned hardware-presence information, and `/proc/mounts` contained only rootfs, proc, sysfs, devtmpfs and tmpfs. That is userspace verification, **not execution of the M33 kernel or the Honor hardware**. No physical device was written or booted. No Denial desktop or full AI root is included in this first-light package.

## Rebuild offline

Use Python 3.12 with lz4 4.4.5, fixed M34 boot, verified BusyBox and the four pinned AOSP files in M22. The BusyBox binary is the identical unmodified one included in M35. The build verifies the input digests. Supply a fresh output directory.

    python3 build.py --m34 /path/to/m34-boot.bin --busybox /path/to/busybox --aosp /path/to/mkbootimg-checkout --out new-output

Source references: M33 kernel https://github.com/ShionShiomi/ShioOS/tree/4731f77c118cd799f1d0c4c07f8f9c6c8b030d9c ; AOSP android-16.0.0_r4 https://android.googlesource.com/platform/system/tools/mkbootimg/+/954bc3ead5e679005fddf3484d247f2557b3c2c9 ; Debian BusyBox https://sources.debian.org/src/busybox/1%3A1.37.0-6/ ; linked glibc https://sources.debian.org/src/glibc/2.41-12%2Bdeb13u4/ .

Sources public; binary artifacts private. Linux GPL-2.0-only, BusyBox GPL-2.0, new init and assembly MIT. No OEM bytes or identifiers are included.
