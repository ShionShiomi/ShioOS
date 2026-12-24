# M37 — local runtime device-tree contract checker

User's YLP-W00 Android runtime reported the exact VB board marker and a readable 949708-byte FDT. This is the next read-only input check, not a boot or installation workflow.

The statically linked ARM64 userspace program opens only `/sys/firmware/fdt` for reading. It validates the raw FDT, checks the published board marker and layout, and runs the original unmodified 219-line YLP composer against the exact public DTB embedded in M33. Outputs are only fixed labels and integer status codes; the composed tree and source bytes exist only in the process's memory. No device-tree bytes, identifiers, bootargs or keys are written or transmitted. There is no hardware register I/O, partition access, shell execution, network operation, or bootloader interaction.

Build from the M33 raw Image, public upstream 0005 patch at commit 911e9d3f1aacd0346c3b9f434fb3d64266c3364e and official dtc v1.7.2 source. The script checks the exact M33, DTB and composer digests; the board description can also be rebuilt using M32/M33 public source instructions. Toolchain: Zig 0.15.2, host C compiler. libfdt userspace implementation is official dtc v1.7.2, not Linux's linked kernel objects.

Offline host tests: original standalone public board rejected (-15); malformed short input rejected; truncated public tree rejected (-8). ARM64 binary is ELF64 AArch64, static, no interpreter; actual tablet execution is pending. A zero compose-result with zero structural-check would establish only that this running Android's FDT is accepted by the offline composition contract, not that a different boot receives the same tree or that Linux boots. 

Sources:
- https://github.com/ydog0654/honor-ylp-linux/tree/911e9d3f1aacd0346c3b9f434fb3d64266c3364e
- https://github.com/dgibson/dtc/tree/v1.7.2
- https://github.com/ShionShiomi/ShioOS/tree/4731f77c118cd799f1d0c4c07f8f9c6c8b030d9c/nixos/shioos/boot/m33

License: GPL-2.0-only; libfdt GPL-2.0-or-later OR BSD-2-Clause. No owner or OEM binaries or private data are in public source.
