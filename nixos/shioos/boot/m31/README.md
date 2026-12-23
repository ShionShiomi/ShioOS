# Public YLP ARMd passive fragments

This component packages the **part of the archived upstream board profile that can be assembled from public inputs**. It contains neither a complete installation image nor a launcher. It is not accepted as an Android boot image, a recovery update, a disk image or a Dioxamine upload.

The upstream [board entry and driver-model initialization](https://github.com/ydog0654/honor-ylp-linux/blob/911e9d3f1aacd0346c3b9f434fb3d64266c3364e/u-boot/patches/0005-ylp-arm64-entry-and-fdt.patch) expect a fixed-up board module and a *separately supplied* control tree. The EL1 entry explicitly is not a stock firmware ABI. The repository's [U-Boot README](https://github.com/ydog0654/honor-ylp-linux/blob/911e9d3f1aacd0346c3b9f434fb3d64266c3364e/u-boot/README.md) separates the exported source port from the author's deployed loader. The function that initializes the driver model does not look for a new section appended to a generic ELF, and the port has no ZIP parser. The ZIP is a transport envelope for two non-overlapping **ordinary files**, not the vendor's deployment format.

## Build

Python 3.10+, pyelftools; verification also uses Unicorn 2.1.1. Work with regular files only, provide the pinned board ELF and M30 supplier FDT. The output ZIP must not already exist:

    python3 build-fragments.py /private/m24.elf /private/m30.dtb /private/fragments.zip
    python3 verify-fragments.py /private/fragments.zip /private/m24.elf /private/composed-hlos.dtb

The first command copies the correct ELF linker's image extent (not the ELF's section headers or relocation-table scratch data), applies its 3,427 AArch64 RELATIVE relocations and appends exactly the zero-initialized BSS defined by the linker. The second record is the independent M30 supplier FDT. The first page, all intervening unprovided ranges and the heap are **absent** from the ZIP; they are not filled with zeros. Nothing here writes a device, fabricates a selector, supplies an execution lease, or generates an OEM update. The properties in the public archived geometry do not establish that the current tablet has delegated those ranges.

## Verification boundary

The verifier uses the original ELF only as a symbol/relocation oracle. From the ZIP it reads the module bytes and control FDT, independently checks every relocated word, verifies the untouched source bytes and zeroed BSS, and maps **the extracted bytes**, not a freshly relocated original ELF, into isolated emulator RAM. It calls only read/preflight routines using a private earlier A-slot backup's base-0 tree plus YLP overlay index 2. It does not call the EL1 entry, ylp_armd_main, device probe, or jump to Linux. No first page, device registers, real disk, credentials or authorization data are mapped or supplied. Positive results are evidence for the data fragments and their consumer path only, not for valid firmware entry, installation, storage ownership or boot on physical hardware.

The earlier M25 native-reader volume, M27 Linux stage 1 and M28 userspace are intentionally **not** put into this envelope: they are loaded at different stages and there is no verified device deployment mapping that would make concatenation a system image. Required before device install: an independently documented/authorized first entry, genuine run-time HLOS memory and ownership, a compatible selection/volume interface and actual install/rollback mapping for this firmware. No signing key or machine-unique secret is requested. Do not flash this archive or either member.

The public source contains independently written tooling and sanitized evidence only; the binary board module is GPL-2.0 and follows the original upstream per-file licenses. Source: pinned U-Boot e82ab63cb18f9abefde245ac9757e112749dcabf plus patches at the linked port, build configuration and provenance as in M24, public ShioOS M30 for the generated supplier FDT. Keep the binary privately as directed; publishing corresponding-source and notice obligations require separate consideration.

