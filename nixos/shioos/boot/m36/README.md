# M36 — Offline component assembly (not an installable image)

This exact-byte transport archive combines the actual M34 board-kernel Android v4 container, the M35 generic-init_boot startup component, and the existing M28 Denial + AI root disk. No new partition layout, signature, or installation operation is produced. The M35 verified root dependency is checked against the streamed, decompressed M28 root, and all three members are reread after archiving.

Reproduce with Python 3.10+ and zstd:

    python3 assemble.py --boot M34.zip --init_boot M35.zip --rootfs M28.ext4.zst --out ShioOS-M36-YLP-W00-OFFLINE-ASSEMBLY-NOT-FOR-FLASH.zip

Required but unverified: real device boot entry, runtime board FDT, vendor boot and firmware compatibility, appropriate explicit read-only block mapping, and device boot/recovery. This archive is not a single boot.img, disk image, installer, or proof of hardware compatibility. No raw OEM data added; constituent artifacts retain their existing licensing and notices. Keep the binary archive private.
