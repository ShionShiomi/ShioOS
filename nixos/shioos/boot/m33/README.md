# M33 — optional standard ARM64 Linux FDT composition

This milestone is real **kernel integration**, not an Android partition image. The new experimental Image enables an otherwise default-disabled Kconfig option. Linux's normal ARM64 entry still requires a legitimate bootloader to enter it, and no signature, OEM authentication or flashing policy has been changed. The standalone private Image is not a boot.img or a verified installation package.

## Why transplant the whole published consumer/provider tree

The previously built M32 kernel supports the stock ramdisk codec. However, the GCC clock consumer ABI differs. In the eight OEM A-slot base DTBs the GCC register window and its three cell widths match the public Linux base, but six named UFS clocks have different numerical selectors. Example: the OEM interface clock specifies GCC ID 154 while the Linux binding assigns that value to RX lane 1, not the interface clock. Merely adding an OF alias for the vendor-compatible string could consequently select the wrong clock.

| UFS consumer | OEM ID (static snapshot) | Linux ID | Public Linux driver enable-register offset |
|---|---:|---:|---|
| core_clk | 155 | 146 | 0x77018 |
| iface_clk | 154 | 145 | 0x77028 |
| core_clk_unipro | 170 | 158 | 0x7706c |
| tx_lane0_sync_clk | 168 | 156 | 0x7702c |
| rx_lane0_sync_clk | 164 | 152 | 0x77030 |
| rx_lane1_sync_clk | 166 | 154 | 0x770d8 |

Public binding and driver reference: prepared 7.4 sources include/dt-bindings/clock/qcom,kaanapali-gcc.h and drivers/clk/qcom/gcc-kaanapali.c. The public driver table maps the respective symbols to branch operations at these offsets; these are **public driver offsets, not claims about the vendor's register programming**. The bus aggregation clock ID and UFS host power-domain number happen to match numerically. Linux's UFS host also declares reset ID 25 (the public driver describes GCC_UFS_PHY_BCR, offset 0x77000), whereas the stock static UFS consumer does not declare a GCC reset phandle. The stock UFS clock list includes core_clk_ice, supplied through a separately described ICE device on Linux. Identical numeric values do not prove reset, power-domain or register semantics. The vendor's released 6.12.23 GKI package did not provide the SM8850/YLP custom DT sources; it cannot establish the exact .170 6.12.38 OEM GCC driver tables. No new vendor alias or clock-ID patch is attempted.

## Implementation

The public board's own 0005 patch contains an exact YLP-W00 VB FDT composition function, explicitly identified in its source as originating from a Linux kernel handoff. This release uses that *unmodified* function; it does not use the U-Boot entry shim, its offsets, or selector. The install script extracts its exact 219-line file from immutable public commit 911e9d3 and checks the source digest before wiring it to Linux. It also installs unmodified dtc v1.7.2 fdt_check_full from the pinned official release, because Linux 7.4 declares that symbol but doesn't include its implementation in the existing kernel library.

The adapter is called by setup_machine_fdt, **after** the platform's original FDT has been mapped and **before** early_init_dt_scan interprets the kernel's board and RAM graph. The original ARM64 startup, KASLR processing and kernel entry remain unchanged. Full FDT validation checks both explicit inputs. The original ylp_compose checks the incoming live board identity, reserved-memory geometry, address/size cells and framebuffer contract; copies memory and chosen data from that real input; and retains the actual reservation map. Failed validation halts before device-tree scanning; the original boot path remains unchanged when the option is disabled. No vendor board selector, private property value, fabricated runtime memory coordinates or credentials are added by our code.

The output buffer belongs to the kernel image permanently, in .bss (not freed with init memory). It has a bounded 2 MiB capacity and is reserved via memblock, with the original FDT reservation left in place. The real public DT is linked in init data; after composition the input fixmap is remapped read-only, and Linux scans the new kernel-owned FDT through its correct physical address. The actual finalized Image embeds the same byte-for-byte public board DT as M32. No root/init, partition mapping, bootloader authentication, or firmware policy changes are part of this kernel increment.

## Rebuild and test

Start from a **fresh dedicated M32 prepared source/output pair** produced by ../m32/build-kernel.sh. This script deliberately modifies that development tree; do not use other working checkouts. It pins the original setup.c, Makefile and Kconfig source bytes in addition to the publicly published board source manifest. Requirements: LLVM/LLD 21.1.8, original M32 tools, fdtoverlay, QEMU AArch64 user mode.

    curl -fLo fdt_check.c https://raw.githubusercontent.com/dgibson/dtc/v1.7.2/libfdt/fdt_check.c
    bash build.sh new-linux new-obj board-src fdt_check.c
    python3 verify-linked.py new-obj

For private read-only backup checks (not required to compile):

    bash test.sh new-linux new-obj owner-slot-a-backup.zip

The host test compiles the actual Linux-vendored libfdt source and exact wrapper, checks all eight vendor bases and the six successfully composed product trees, with no simulated valid identity. Two overlay attempts naturally fail due to missing fixups. The separate AArch64 test links the actual Kbuild objects and tests the eight original trees, public base, and two malformed inputs using user-mode memory only. No firmware is executed, no fake verification responses are supplied, and no valid runtime input is synthesized. The link verifier decodes real AArch64 BL instructions for the kernel call chain, checks the embedded DT bytes both in ELF and Image, and validates the output buffer's permanent section.

## Proven boundary

The new kernel is linked twice to identical bytes. All tested static stock trees are rejected by the unchanged live-input contract, as is the public standalone base; they are not a replacement for the device's boot-firmware-populated tree. This **is not evidence that the live firmware tree will be rejected, nor evidence that it will pass**. The earliest positive board experiment still requires a legitimately entered kernel and a real runtime FDT supplied in x0 satisfying the original public contract. The stock static inputs provide no validated substitute for that state. Nothing in this experiment tests the device's bootloader's willingness to accept a replacement kernel, refresh of early firmware/SoCCP, kernel execution on actual silicon, stage1, root mounting or flash recovery. Do not flash this artifact.

Primary sources:
* Board port/0005: https://github.com/ydog0654/honor-ylp-linux/tree/911e9d3f1aacd0346c3b9f434fb3d64266c3364e
* Official Linux archive: https://cdn.kernel.org/pub/linux/kernel/v7.x/linux-7.4.tar.xz
* Original complete checker: https://github.com/dgibson/dtc/blob/v1.7.2/libfdt/fdt_check.c (SHA-256 17475451c6fece9b27097b3a3709540299e2316ca33a1c37605b97230ff31c7e)
* ARM64 standard ABI: https://docs.kernel.org/arch/arm64/booting.html

License: new kernel integration GPL-2.0-only; test adapter MIT. The immutable public upstream composer is GPL-2.0-only; dtc checker GPL-2.0-or-later OR BSD-2-Clause. Original third-party source is obtained from pinned public locations during build, not republished in this directory. No owner/OEM binary, proprietary DT/property contents, device identifiers or secrets are included. Stock test records report only non-identifying technical compatibility results.
