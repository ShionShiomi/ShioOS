# ShioOS M50: public YLP boot layout rebuild

Experimental installation candidate, not a verified physical boot. The
source baseline is upstream honor-ylp-linux d66189d61f3025127b9cd5477b6e8d60dcfbd093
(Linux v7.4 87b69755cfd30f028f8f8822a7f1ea88036f7d88).
The boot layout follows the author's public documentation:
stock ABL/EFISP and Gunyah remain untouched; boot_a Android v4 carries
an ARMd/U-Boot loader; recovery_a is a 64 MiB ext4 volume, with four
bound files; userdata contains persistent ext4 labeled YLP-ROOTFS.
The M48 public-port-derived loader is rebuilt with the new volume
selection; it is NOT the author's private DEV19 loader. No verification
policy, GPT, ABL, EFISP, or other firmware changes are made.

The public board DTB is the inherited framebuffer/USB2 preview rather
than the author's fully integrated native panel, radio and audio tree.
The exact matching kernel modules are in both the first stage and the
root /lib/modules, without unauthorized proprietary firmware. The stage
one verifies kernel release, GPT name and size, ext4 label/UUID and NixOS
generation plus the paired kernel manifest prior to read-write root.
This is Denial + scoped AI actions; Droidloom requires a separate matched
Rust Binder and container build, and is not claimed here.

Rebuild using the upstream checked source tarball, GCC 14.2 cross compiler
and GNU binutils 2.44, public preview config, and a fresh Linux output
directory. Run build-kernel.sh (adapt paths if not using this workspace);
the normal U-Boot path composes the FDT exactly once. Use prepare-root.py
with the verified M28 root, stripped installed and depmod-processed modules,
Image and DTB; prepare-initramfs.py using init-template, verified ARM64
BusyBox and the generated root manifest; volume.py --components to build
the exact recovery volume; selection-record.py with the owner's actual
recovery_a PARTUUID; then build the M48 gate/link and pack.py per M48 README.
sparse.py converts the offline ext4 to a verified sparse transport
encoding. The raw root filesystem remains ext4, not an Android super image.

Keep all owner backups, actual partition identifiers/selection, firmware
and binaries private. Public code MIT except components with upstream
licenses (Linux and U-Boot GPL-2.0, BusyBox GPL-2.0); see the linked original
sources and prior M28/M45/M46/M48 source directories.
