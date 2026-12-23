#!/bin/sh
# Build only ELF + independent uncompressed initramfs data; no boot packaging.
set -eu
test "$#" = 1 || { printf '%s\n' 'usage: AS=/absolute/aarch64-linux-gnu-as LD=/absolute/aarch64-linux-gnu-ld sh build.sh NEW_OUTPUT_DIR' >&2; exit 2; }
: "\${AS:?absolute path to trusted AArch64 GNU as required}"
: "\${LD:?absolute path to trusted AArch64 GNU ld required}"
case "$AS" in /*) ;; *) exit 2;; esac
case "$LD" in /*) ;; *) exit 2;; esac
src=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
out=$1
umask 077
mkdir -- "$out"
"$AS" -EL -o "$out/init.o" "$src/init.S"
"$LD" -m aarch64linux -static -nostdlib -z noexecstack --build-id=none -e _start -o "$out/init" "$out/init.o"
python3 -IB "$src/build-cpio.py" "$out/init" "$out/firstlight-initramfs.cpio"
sha256sum "$out/init" "$out/firstlight-initramfs.cpio"
