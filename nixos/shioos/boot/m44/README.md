# M44 U-Boot first light — one-partition experimental boot image
For the owner's unlocked HONOR YLP-W00 VB, preserves M41 init_boot and userdata. First light only, not a full Linux system. The image contains the genuine M24/M31 pre-relocated public U-Boot code and separate control tree, wrapped in a standard ARM64 Image and boot v4 template based on the owner's A-slot snapshot. The new hash footer is unsigned (NONE) and verified by AOSP tooling; no original OEM signature is claimed. Active B-slot compatibility and physical boot are not yet verified.

The wrapper draws a green tile at (32,32) only after live FDT board identity, the exact mapped splash framebuffer and memory contract are accepted. A second marker at (112,32): blue means EL2 and halt; red means safe placement/CPU guard rejected; yellow means EL1 placement passed and actual U-Boot payload is about to execute. The public U-Boot then writes its own first-stage markers and stops before opening the boot volume because the selection record is deliberately empty. No storage read/write by U-Boot occurs in this experiment.

Use only the boot partition for the actual active slot, not recovery/ABL/vbmeta or userdata. Retain the exact M41 boot.img and stock matching-slot backup on the phone. If screen stays black, report whether device reboots itself to Fastboot or requires manual reset. The inherited display scanout may already be off; no visible tile alone cannot establish whether the CPU executed. This image does not try to power hardware or bypass secure boot.

## Reproduction
From a private working directory, place the verified M31 module.fragment and control.fdt in inputs/ (SHA256 561f6da5bc2b5e1a9639742a4014981213cc4d2487557d77da83f7c59630a640 and 1ae75ce8594b5a2c8d3a00f9882b8cb5695da312e144e8bc87848bf8b37dd442). Copy this source directory as src. Use GCC14 AArch64 and binutils 2.44 (Debian trixie); the test requires host gcc and Python3.
```
mkdir build
gcc -O2 -DHOST_TEST src/firstlight.c -o build/host-parser
python3 src/test-parser.py
aarch64-linux-gnu-gcc-14 -c -ffreestanding -fpie -fno-stack-protector -fno-builtin -mgeneral-regs-only -mstrict-align -O2 src/firstlight.c -o build/firstlight.o
aarch64-linux-gnu-as src/entry.S -o build/entry.o
aarch64-linux-gnu-ld -T src/link.ld --build-id=none -o build/firstlight.elf build/entry.o build/firstlight.o
aarch64-linux-gnu-objcopy -O binary build/firstlight.elf build/Image
python3 src/pack.py owner-stock-boot.img build/Image avbtool.py boot.img
```
AOSP avbtool.py android-16.0.0_r4, SHA256 14dc8d6ec533f551ec05ffd9a986ced0fd1290a201f62c91dad329dd51dfe3ed. Firstlight wrapper source MIT; embedded U-Boot code GPL-2.0 per original [board port](https://github.com/ydog0654/honor-ylp-linux/tree/911e9d3f1aacd0346c3b9f434fb3d64266c3364e/u-boot) and pinned U-Boot e82ab63cb18f9abefde245ac9757e112749dcabf, reproduced by M24/M31. No owner backup, extracted AVB properties or firmware are published here. Actual result: ARM64 Image 892928 bytes; no unresolved symbols or relocations; ten host parser tests including seven rejects/partial outcomes, hash footer and archive decode verified. No simulated hardware or successful physical launch is claimed.
