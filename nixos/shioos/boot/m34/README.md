# M34 — YLP-W00 actual M33 board-kernel v4 container (offline)

This is the actual M33 Linux 7.4 board variant, not the earlier M22 format-only payload. M33 includes the compiled optional early-FDT composition entry and the M32 stock-ramdisk codec support. M34 puts exactly those kernel bytes into the standard Android header v4 split-kernel container, using the official pinned AOSP packer; it is **NOT-FOR-FLASH**, unsigned, and not a complete ShioOS OS image.

The AOSP build produces default empty boot command-line and OS-version fields, no boot ramdisk, no boot signature, no appended data, no AVB footer. These are independent output defaults, not copied OEM records. The user's root-after slot-A snapshot confirms its own boot uses header v4, 1,584-byte header and no boot ramdisk; the original ARM64 runtime footprint reported by its Image header is larger than M33's. Slot-A observations say nothing about the current slot-B loading or verification behavior. No stock bytes are included in this delivery.

## Reproduce

Use the private exact M33 delivery ZIP (SHA256 6403044ea7e76791645bf6c86a36b40cb5987f15ea4ed2a284a1ce3af6bdc0e3), authorized owner slot-A backup ZIP (used **only** for read-only header comparison), and four files from the official [Android 16 r4 mkbootimg](https://android.googlesource.com/platform/system/tools/mkbootimg/+/954bc3ead5e679005fddf3484d247f2557b3c2c9) commit 954bc3ead5e679005fddf3484d247f2557b3c2c9. The exact SHA256 and Git blob digests must pass before executing any upstream code.

```
python3 build.py --official aosp-tool-dir --m33-zip owner-m33.zip --stock-zip owner-slot-a-backup.zip --out new-output-dir
```

For the M33 kernel itself, the complete fixed-source build recipe, configuration change and link verification are in ../m33. Official [Android boot header reference](https://source.android.com/docs/core/architecture/bootloader/boot-image-header), [Android split boot/init_boot reference](https://source.android.com/docs/core/architecture/partitions/generic-boot), and [ARM64 boot ABI](https://docs.kernel.org/arch/arm64/booting.html) define only their respective public interfaces, not Honor's authorization/deployment path.

The build independently checks exact candidate length, alignment, header values, payload bytes and zero padding; builds twice; uses the official unpacker to read the entire actual M33 Image back and confirm the ramdisk zero-length. Twelve deliberate corruptions (bad magic, versions/sizes, modified header/payload/padding, data appended/truncated) are rejected by the independent verifier. The offline output is deliberately not partition-padded or named boot.img.

## What is still not verified

M33's exact unchanged FDT composition checks rejected all eight static OEM base trees and all six successful product-overlay combinations. Those lack the required firmware-populated runtime board marker. A real legitimate kernel entry has not been demonstrated. M34 does not establish acceptance by the tablet's bootloader; does not change boot verification, permissions or partition state; does not provide init_boot/vendor_boot/rootfs or a full installation/restoration workflow. The proper live FDT and compatible later stages remain necessary. No real device was accessed or flashed. Do not flash these offline artifacts.

License: new helper MIT. Linux, board upstream and official AOSP tool retain their respective published licenses. No third-party source is vendored here; no owner backup, device identifier, command-line string, firmware, key, signature, or other OEM-specific private data is published.
