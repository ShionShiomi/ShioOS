# Fixed GNU workspace processes: ARM64 stage-2 follow-up

Only a **fixed-command**, local, ordinary-user process component is affected.
No network model/endpoint or command-string interpreter is introduced. No tablet
or partition is required. This is **not** a boot image.

## Diagnosis

On the unchanged M26 ext4, an ordinary UID 1000 in a fresh ARM64 QEMU guest
called the installed component's actual private spawn path using its installed
immutable GNU sort configuration: the first attempt raised
`fixed child handshake timeout` (1,079 ms including setup and cleanup). The
second handshake finished in 941 ms, and the real GNU sort returned 0 with
the correct result. A timeout is directly observed in the reproduction; the
old public MCP response alone cannot independently identify its own cause.

## Change and limits

The isolated Python child no longer loads the parent's subprocess management,
configuration, regular expressions or pathlib. The fixed Nix CPython also
provides the low-level ctypes operations used to set exactly the two original
constant Linux prctl guards without importing all of high-level ctypes and
sysconfig. This path is tied to the shipped Linux CPython implementation.
The executable still resolves and is checked twice; the fixed argv0 is kept.
The 1-second handshake, 2-second recipe deadline, parent death SIGKILL, no new
privileges, ordinary UID/capability checks, all resource ceilings and cleanup
are unchanged. Externally visible failure categories do not echo inputs,
filenames, exception strings or environment data.

## Verified result
Fresh generic ARM64 VM, UID 1000, no effective/bounding capabilities, no
network. The actual patched package first ran real GNU sort and wc four times
each through MCP, then ran another sort and wc in the creation/watch session
(10/10). Round-trip milliseconds for the initial four pairs: 795/937,
567/460, 542/499, 495/464. These are tool-request times, not handshake
timings. The watcher observed a real revision change and stopped; file
readback, no overwrite, no path escape and read-only denial passed.
The original disk SHA was unchanged after shutdown. 71 host regressions
passed, including a real readback of SIGKILL as the child death signal after
exec. The intermediate import-only change was rejected; these positive
results apply only to the exact package in `evidence.json`. This is one
complete virtual run, not a hard real-time performance guarantee.

## Reproduce (ordinary Linux account)

The fix is already applied to the current public ShioOS tree. From the pre-M28 source tree (e.g. commit `c06554847fe197d5909ad32ef0dfb0ffd58b7470`), first apply the archived patch; omit the two `git apply` commands on the current tree:
```sh
git apply --check /path/to/fixed-child-startup.patch
git apply /path/to/fixed-child-startup.patch
python3 -IB nixos/shioos/actions/tests/run.py
pkg=$(nix-build nixos/shioos/actions/native.nix --argstr system aarch64-linux --argstr buildSystem x86_64-linux --arg ownerUid 1000 --no-out-link)
```
Leave readiness at its default. For cross-packaging on another host choose its
actual supported build system. The targeted interpreter, GNU coreutils and
systemd remain the existing M26 ARM64 dependencies.

To replay against M26, copy its published `nixos/shioos/tests/m26` harness
into a **new scratch directory**, replace the copy's `vm/probe.py` with
`verify_guest.py`, and copy the whole fixed package into `vm/pkg`
(`cp -aL` is **not** needed: preserve its internal bin symlink, e.g.
`cp -a "$pkg" scratch/vm/pkg` with an absolute resolved Nix store path).
Run that harness's `verify_vm.py` with the M26 root, official 6.18.68 ARM64
kernel and matching initrd as documented upstream. No network, host disk
writes or tablet operations are performed by the guest. The package itself is
presented in a read-only test sidecar; the original disk remains unchanged.
`diagnose_baseline.py` may instead be used as `vm/probe.py` for the original
M26 failing path; that diagnostic is not the end-to-end acceptance probe and
will intentionally not satisfy the success-only outer verifier.

The existing M26 ext4 still contains the original package. To integrate the
replacement permanently, build a new stage-2 root, register the new Nix
output/closure and update its GC root and stable executable link together.
Do not flash either the NAR or the ext4. Rebuilding the full disk, booting an
HONOR tablet and rendering a graphical desktop are not part of this check.

The separate [M28 installed root disk](stage2/README.md) has now also passed its own complete guest test from the installed entry point. The M26 disk remains unchanged.
