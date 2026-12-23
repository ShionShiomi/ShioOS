# YLP-W00: build a UFS resource control FDT, not a boot image

This is the first portion of a self-authored U-Boot control-tree integration. The generator creates a small FDT from a hash-pinned *public* Linux DTB by following clock/PHY/interconnect/IOMMU/GIC references and copying only the properties needed for resource resolution. No stock DT or memory dump is a build input. All devices and addresses come from the pinned source. The root's type is deliberately distinct from a Linux machine type. This output is **not a complete bootloader control tree**, an Android partition image or an installation instruction.

## Reproduce

Requires Python 3.8+, dtc/libfdt 1.7.2 (including fdtoverlay and development headers), a C compiler, and the prepared U-Boot sources. Board source: [public port 911e9d3](https://github.com/ydog0654/honor-ylp-linux/tree/911e9d3f1aacd0346c3b9f434fb3d64266c3364e). U-Boot base: [e82ab63](https://github.com/u-boot/u-boot/tree/e82ab63cb18f9abefde245ac9757e112749dcabf). Use the port's normal source preparation recipe. Get the public Linux DTB by building the upstream default board configuration; its SHA-256 is enforced by the generator.

    python3 build-control.py kaanapali-honor-ylp-w00.dtb ylp-ufs-resource-control.dtb
    ./pair-check.sh /work/prepared-u-boot /private/composed-hlos.dtb ylp-ufs-resource-control.dtb

Second command verifies seven source/header digests, compiles the upstream **unmodified** drivers/ufs/ylp_resources.c with the public host build option and links against libfdt. The adapter verifies both regular files with fdt_check_full before invoking ylp_resolve_resources. This entry point performs no MMIO, clock voting or device I/O.

For the private reproduction using the YLP A-slot snapshot: compile the adapter once (pass --build for the last two arguments), then:

    ./pair-check.sh /work/prepared-u-boot --build ./verify-ylp-resources
    python3 replay-backup.py /private/backup.zip ylp-ufs-resource-control.dtb ./verify-ylp-resources

This is a *root-after* vendor_boot_a / dtbo_a snapshot, not a proven pristine ROM and not evidence for the active B slot. The replay reads only those two named files from the ZIP, parses their v4/table headers, applies the YLP product overlay separately to each base and deletes temporary copies. It does not select the runtime board tree.

## Results on actual source data

- Public input: 118,518 bytes, SHA-256 2a83629b064d91b282bcf8fc582b8143200bc7a28969ab255146a4a94a2ff138.
- Two independent compilations: 2,560-byte DTB, SHA-256 4a62aa6525b0ef6cfded54b68c36999842b68b0e4625ae1a6dec69e053515628. Generated DTS: 4c658ba529250b2836cf18901aee5b1206bfba9f3c01c7f8d720bbdc9244ffad (SHA-256).
- All eight unmodified stock base DTBs have disabled UFS host and are rejected by the resolver. Product overlay index 2 (YLP) applies to indices 0, 1, 2, 3, 6, 7; all six composed OEM DTBs pass the unmodified upstream pair resolver with the independent ShioOS resource DTB. Indices 4 and 5 each lack ten external fixup symbols and are rejected by fdtoverlay; no fixups were edited.
- Independent resolver outputs for all passing pairs: UFS SID 96, mask 0, SPI 265, XO 76,800,000 Hz, reference 38,400,000 Hz, DDR 7,643,136 and CPU 819,200 kB/s (requested bandwidth, not measurements).
- Negative controls using a valid composed OEM DTB: drop dma-coherent, change SPI 265 to 266, or set the XO to 38.4 MHz. Each independently fails the original resolver.
- Only the resolver ran. Neither regulator and interconnect device-model binding, a real DMA lease, the first board entry, the runtime memory map nor storage/boot selection was executed or inferred. This FDT by design lacks the complete supplier/provider graph. Next component: add the regulator, power-domain, reset and RPMh provider bindings needed by ylp_suppliers_prepare and validate them against that consumer. Installation remains independent from those two resource stages. No partition write and no QEMU or tablet execution.

## Source boundaries

No backup, decompiled vendor DTS, vendor-derived binaries, board secrets or copied third-party source in this source package. The scripts/adapter are new, marked MIT. The input Linux board trees retain their existing per-file terms, including SoC includes; no blanket right to redistribute extracted firmware or stock trees is assumed. GPL-2.0-only resolver and public binding headers are supplied by the user's prepared upstream checkout. Generated binary is kept separately.
