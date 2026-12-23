#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-only
set -euo pipefail
if [ "$#" != 3 ];then echo 'usage: test.sh PREPARED_M33_LINUX M33_KBUILD_OUTPUT OWNER_BACKUP_ZIP' >&2;exit 2;fi
s=$(realpath "$1");o=$(realpath "$2");z=$(realpath "$3");h=$(cd "$(dirname "$0")"&&pwd)
d=$(mktemp -d);trap 'rm -f "$d"/{host.so,entry.o,arm64};rmdir "$d"' EXIT
c="$s/arch/arm64/kernel";l="$s/scripts/dtc/libfdt";dt="$o/arch/arm64/boot/dts/qcom/kaanapali-honor-ylp-w00.dtb"
# Compile exactly the kernel vendored FDT library plus the unchanged full-check source.
cc -fPIC -shared -I "$l" -I "$c" -Wl,--no-undefined "$c/ylp_checked.c" "$l"/fdt{,_ro,_wip,_rw,_sw,_strerror,_empty_tree,_addresses}.c -x c "$c/ylp_dtc_full.inc" -o "$d/host.so"
python3 "$h/test-stock.py" "$d/host.so" "$z" "$dt"
clang --target=aarch64-linux-gnu -ffreestanding -fno-builtin -fno-stack-protector -O2 -c "$h/arm64-test-entry.c" -o "$d/entry.o"
ld.lld -static --build-id=none -e _start -o "$d/arm64" "$d/entry.o" "$o"/arch/arm64/kernel/{ylp_checked,ylp_fdt_check}.o "$o"/lib/fdt{,_ro,_wip,_rw,_sw,_strerror,_empty_tree,_addresses}.o
python3 "$h/test-arm64.py" "$d/arm64" "$z" "$dt"
