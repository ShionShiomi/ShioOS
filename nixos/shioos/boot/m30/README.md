# M30: UFS supplier control tree, HONOR YLP-W00

The 6,551-byte FDT is a generated dependency graph for the **public board U-Boot supplier preflight**, not an install or boot image. Its only source input is the pinned public Linux 7.4 DTB (118,518 B, SHA-256 `2a83629b064d91b282bcf8fc582b8143200bc7a28969ab255146a4a94a2ff138`). Compare [upstream board code](https://github.com/ydog0654/honor-ylp-linux/tree/911e9d3f1aacd0346c3b9f434fb3d64266c3364e/u-boot). All source properties, provider IDs and addresses in the projection come from that input. The graph has 39 nodes, 200 retained properties and a synthetic root compatible string. It retains both UFS power domains, the six interconnect fabrics and their voter, RPMh clocks and domains, divider, regulator branches, shared USB/UFS L1D supply, core/PHY reset endpoints and TLMM reset GPIO. No live mailbox values, command-DB contents or device-owner leases are inputs.

## Reproduce

Use Python 3.8+, Debian dtc 1.7.2, Unicorn 2.1.1 and pyelftools 0.32. Keep the ELF, DTBs and the vendor tree outside the public source directory.

    python3 build-suppliers.py ../m29/build-control.py /private/public-base.dtb /private/ylp-ufs-suppliers.dtb
    python3 check-board-elf.py /private/u-boot-public.elf /private/composed-hlos.dtb /private/ylp-ufs-suppliers.dtb

M29's hash-checked parser intentionally refuses a vendor dump as the generator input. For the independent verification use the M29 private replay's **base index 0 + product overlay index 2** from the A-slot root-after vendor_boot/dtbo backup. This case tests two compatible descriptions; it does not identify the active B-slot runtime tree. The 6,551-byte output SHA-256 is `1ae75ce8594b5a2c8d3a00f9882b8cb5695da312e144e8bc87848bf8b37dd442`.

## What ran

The M24 original board ELF SHA-256 `c54bc26f86771e0bb378ba590795be03031582b812e39c45247a288b4c78aa66` is mandatory. The test loads its real linked sections and performs its standard AArch64 relative relocations in guest RAM. It provides ordinary, hash-pinned flat-tree ABI test inputs only: a U-Boot global data pointer, two checked FDTs, a stack, and the destination for the resolver. It calls **unchanged board instructions** for fdt_check_full, ylp_resolve_resources and ylp_suppliers_prepare, not rewritten or stubbed functions. The chip address space, device IO, storage and network are absent. Code hooks **count calls only** and never synthesize returns.

A successful prepare verifies UFS host/PHY power-domain arguments, both ICC paths and voters, and the relevant drivers, operations and children in the real linked driver tables. It does **not** mean the devices have bound successfully at runtime; there is no call to hardware probe, vote, claim, block read or the firmware entry point. In particular the tree includes regulator and GPIO properties used at later bind/probe stages that prepare alone does not fully validate.

For controls use the actual M29 resource-only DTB, or alter only a private copy of M30 using dtc's fdtput: remove qcom,bcm-voters from /soc@0/interconnect@1680000, remove power-domains from /soc@0/ufs@1d84000, or disable the RPMh RSC at /soc@0/rsc@18900000. Results in preflight-results.json. Nothing here is a board power-state measurement.

## Why keep the ELF and FDT separate?

The 0005 board patch's prepare_dm() takes the tree from its **separately packaged input**, not from a compiled-in ELF section. Adding an unused ELF section would not supply the board's intended input. M30 therefore retains the exact reviewed executable, produces its control data separately, and does not fabricate a selection record, memory placement authority or physical storage mapping. It is not a Linux boot DTB, flash partition, or complete board boot package. No device was written.

Only original tooling and sanitized result summaries belong in the public repository. MIT for new source files as marked; incorporated DT data retains underlying upstream terms. The public source package contains no stock trees, binaries, credentials, personal identifiers, firmware or copied third-party source.


Optional follow-on static check: `python3 check-links.py /private/ylp-ufs-suppliers.dtb`. This confirms the paired shared-rail references and regulator constraints, reset provider arguments, RPMh metadata and the divided-clock parent. A separate wrong-L1D fixture was rejected. This is not execution of regulator or reset callbacks.
