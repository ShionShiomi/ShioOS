# M48: ABL handoff gate
Experimental YLP-W00 board boot component; physical boot unverified.
This uses the standard raw AArch64 Image protocol, with a 2 MiB
fixed-layout payload matching the publicly documented YLP port.
The new gate checks EL1, MMU/cache state and x1-x3; masks DAIF and selects
SP_EL1 before delegating to the unchanged module. If loaded at the module's
required physical base, no copy is performed. If the source is disjoint,
the existing M46 FDT/range checks protect the fallback RAM-only relocation.
Partial overlap stops. The fallback accepts an absent initrd as the public
U-Boot layout does; mismatched pairs and overlaps still fail.

Private inputs (not included): the exact M46 pre-relocated module.fragment,
control.fdt, and owner-only selection.bin. The corresponding GPL-2.0
U-Boot sources and patches are referenced by M46/M47. Original port:
https://github.com/ydog0654/honor-ylp-linux/tree/de4ac2dea0e1c8acba96209e3393d45d3cd92154/u-boot
The wrapper and tests are MIT. The AOSP v4 packer uses a genuine owner's
template and a standard unsigned footer; it does not claim OEM signing.
No device backups or firmware are published here.

Reproduce in an isolated directory with inputs/ and src/:
```
mkdir build
aarch64-linux-gnu-gcc -c -ffreestanding -fno-pic -fno-stack-protector -fno-builtin -fno-unwind-tables -fno-asynchronous-unwind-tables -mgeneral-regs-only -mstrict-align -Os -o build/firstlight.o src/firstlight.c
aarch64-linux-gnu-gcc -c -o build/entry.o src/entry.S
aarch64-linux-gnu-ld -static --build-id=none -T src/link.ld -o build/m48.elf build/entry.o build/firstlight.o
aarch64-linux-gnu-objcopy -O binary build/m48.elf build/Image
gcc -O2 -DHOST_TEST src/firstlight.c -o build/host-parser
python3 src/test-parser.py
python3 src/test-gate.py
python3 src/pack.py owner-stock-boot.img build/Image avbtool.py boot.img
```
The test gate interprets only the small linked instruction stream, not
the platform or peripherals; 18 cases passed. Twelve synthetic FDT
parser cases passed. The input module, selection, and control tree
read back exactly, and repeated linking produced identical Image bytes.
No actual device is accessed by these tests.
