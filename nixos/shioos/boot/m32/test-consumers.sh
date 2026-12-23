#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
set -euo pipefail
if [ "$#" != 3 ]; then echo "usage: test-consumers.sh PREPARED_KERNEL KBUILD_OUTPUT OWNER_SLOT_A_BACKUP_ZIP" >&2; exit 2; fi
src=$(realpath "$1"); obj=$(realpath "$2"); backup=$(realpath "$3"); here=$(cd "$(dirname "$0")" && pwd)
tmp=$(mktemp -d); trap 'rm -f "$tmp"/{decoder-entry.o,decoder,bootconfig}; rmdir "$tmp"' EXIT
clang --target=aarch64-linux-gnu -ffreestanding -fno-builtin -fno-stack-protector -O2 -c "$here/lz4-test-entry.c" -o "$tmp/decoder-entry.o"
ld.lld -static --build-id=none -e _start -o "$tmp/decoder" "$tmp/decoder-entry.o" "$obj/lib/decompress_unlz4.o" "$obj/lib/lz4/lz4_decompress.o"
make -s -C "$src/tools/bootconfig" OUTPUT="$tmp/" CC=cc
python3 "$here/test-ramdisk-consumers.py" "$backup" "$(command -v qemu-aarch64)" "$tmp/decoder" "$tmp/bootconfig"
