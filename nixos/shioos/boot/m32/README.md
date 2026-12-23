# M32 — YLP-W00 Android-v4-path Linux kernel component

This changes the **kernel**, not the bootloader: enable Linux's legacy-LZ4 ramdisk reader and standard bootconfig parser in the real YLP-W00 Linux 7.4 port. No extra kernel command line is forced or embedded. No kernel, bootloader or partition signature policy was changed. The private raw `Image` is not an Android partition file, installation package or tested boot image. Do not copy it to a partition.

## Why these two options

On the owner's **root-after, A-slot** snapshot (not a pristine ROM or B-slot measurement), the v4 `boot` contains a raw ARM64 Image and no ramdisk; `init_boot` contains a generic LZ4-legacy ramdisk; `vendor_boot` has a single LZ4-legacy PLATFORM fragment and an XBC payload. The vendor header requests `bootconfig` on the kernel command line. Stock and prior board Image have the same file-level architecture: native ARM64 branch, little-endian flags 0xa, text offset zero, AArch64 PE32+ EFI application with an executable, file-backed entry. **Both could fit a container; that alone says nothing about the contents' runtime compatibility.** The config embedded in the stock kernel enables both consumers; the previous board kernel's embedded config enables neither. Independent gzip-only boot profiles do not have this particular LZ4 requirement.

## Build

Use the exact board-source commit below, the upstream host prerequisites (LLVM/LLD 21.1.8, make, host C compiler, bison, flex, m4, bc, ELF/OpenSSL development headers and xz), and two nonexistent directories. The used Debian compiler package was `1:21.1.8-3~bpo13+2` on an x86-64 host; the script itself requires a clean fixed board checkout. It checks the official kernel archive digest, applies the complete board series, verifies the full board source manifest, starts from preview.config, changes just the two settings and builds `Image` and the original board DTB. No OEM or private data is needed.

```sh
git clone https://github.com/ydog0654/honor-ylp-linux.git board-src
git -C board-src checkout --detach 911e9d3f1aacd0346c3b9f434fb3d64266c3364e
curl -fLO https://cdn.kernel.org/pub/linux/kernel/v7.x/linux-7.4.tar.xz
bash build-kernel.sh board-src linux-7.4.tar.xz new-linux new-obj
```

The root-after backup ZIP is optional for reproducing the following *read-only* profile/consumer checks. Never publish it, its private boot parameters or its ramdisks. The comparison uses the preexisting board-components ZIP, not an assumed copy of the stock image.

```sh
python3 audit-boot-abi.py owner-backup.zip original-board-components.zip new-obj/arch/arm64/boot/Image
# Also needs qemu-aarch64 user-mode, host liblz4 and the toolchain above:
bash test-consumers.sh new-linux new-obj owner-backup.zip
# Kernel ELF match table versus stock FDT(s); requires fdtoverlay (dtc 1.7.2):
python3 test-clock-binding.py owner-backup.zip new-obj/arch/arm64/boot/dts/qcom/kaanapali-honor-ylp-w00.dtb new-obj/drivers/clk/qcom/gcc-kaanapali.o
```

The consumer test runs the two unchanged AArch64 Kbuild objects (`lib/decompress_unlz4.o` and `lib/lz4/lz4_decompress.o`) against each real compressed fragment and their standard concatenation, comparing decompressed bytes to an independent library. The host adapter supplies a bounded allocator, byte copying, standard input and output, **not** a substitute decoder. It does not execute ramdisk contents. Linux's own 7.4 bootconfig tool parses the vendor XBC text and a synthetic trailer round-trip. None of this executes the complete kernel, the bootloader, device tree selection or a tablet.

## Remaining independent board work

* The public repository does not document a device installation entry. At this revision its only branch was main, there were no tag refs, and the original preview README likewise excludes deployment inputs. Current README, Chinese guide, build/hardware/integration docs and `u-boot/README.md` distinguish integrating a tablet from building the sources; the 0005 entry comment explicitly rules out a stock reset/firmware ABI. The later private loader's volume contract is not the published example's.
* **Device-tree selection and handoff remain separate from this codec fix.** All eight stock vendor base trees have root `qcom,msm-id` and `qcom,board-id` properties; the public Linux base has neither. This is an observed difference, **not proof of any specific selection algorithm**. The audit never prints their values, copies selectors, builds an overlay or alters stock data. No assumption is made about which base or overlay the bootloader selects. Linux still needs the correct running tree, valid live-memory/reservation data and the appropriate stage1/root. Raw GKI headers do not establish an accessible UEFI boot menu or on-device acceptance of a different kernel.
* A separate offline check extracts the global clock controller driver's actual `of_device_id` table from its AArch64 Kbuild object (not a guess from a device name). The public DT has a matching compatible. A simple Linux kernel swap cannot be assumed to bind clocks on an unchanged vendor DT: inspect `clock-results.json` for the base and product-overlay comparisons. A driver-table mismatch does not imply equivalent hardware descriptions or make string substitution a fix.
* Stock generic `/init` belongs to Android, not ShioOS. This milestone deliberately does not install or repack it. No proprietary firmware, device identifiers, backup bytes, signing keys, OEM utilities, Android boot partitions, U-Boot payload or root disk is included. No USB transfer, partition write or OEM authentication/rollback test was performed. The new kernel does **not** establish a bootable or flashable system.

Primary references: [board source](https://github.com/ydog0654/honor-ylp-linux/tree/911e9d3f1aacd0346c3b9f434fb3d64266c3364e), [published U-Boot scope](https://github.com/ydog0654/honor-ylp-linux/blob/911e9d3f1aacd0346c3b9f434fb3d64266c3364e/u-boot/README.md), [v4 boot headers](https://source.android.com/docs/core/architecture/bootloader/boot-image-header), [split generic boot](https://source.android.com/docs/core/architecture/partitions/generic-boot), [vendor ramdisks/bootloader](https://source.android.com/docs/core/architecture/partitions/vendor-boot-partitions), [ARM64 Linux boot ABI](https://docs.kernel.org/arch/arm64/booting.html), [kernel.org 7.x checksums](https://cdn.kernel.org/pub/linux/kernel/v7.x/sha256sums.asc). Original helper scripts and adapter: MIT; Linux, board patches and third-party components retain their own licenses. No third-party code or owner data is vendored in this source directory.
