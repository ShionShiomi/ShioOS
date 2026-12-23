# M28 installed ARM64 stage-2 system

This builds a **separate** ordinary file from the pinned M19 input, keeping
its NixOS generation and Denial package, not a tablet boot/flash image.
No bootloader, partition writes, OEM backup, credentials, preconfigured
account, network service or privileged model shell are added.

First build the fixed owner-1000 ARM64 Nix action package as described in
the [companion fixed-child patch README](../README.md). With that exact package present in
the Nix store, the M26 toolchain and the owner's private M19 base:

```sh
python3 -IB build_stage2.py --base-zst /path/to/M19.ext4.zst --output /path/to/new-M28.ext4
zstd -T2 -7 -c /path/to/new-M28.ext4 > /path/to/new-M28.ext4.zst
python3 -IB verify_vm.py --root /path/to/new-M28.ext4 --kernel /path/to/official-6.18.68-Image --initrd /path/to/official-matching-initrd
```

The builder validates the input, package NAR, runtime closure, installed
bytes and modes, registration and filesystem consistency. The check for this
version boots the exact accepted raw disk in a temporary writable snapshot
with a separate read-only **test scripts only** volume; the product runtime
is loaded from the installed `/opt/shioos/bin/shioctl-actions`. No model or
other devices are needed. Run via a normal local account, never as root.
UID 1000 in the guest is created only in the test snapshot. The starting
disk remains unchanged. The root disk builder and verifier work on local files
alone and must not be pointed at hardware. See `result.json` for evidence and
which boundaries were actually tested.
