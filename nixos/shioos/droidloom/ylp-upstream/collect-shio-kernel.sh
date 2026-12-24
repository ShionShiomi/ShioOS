#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Run only after the completed Image/modules build. Package host files, not a flash image.
set -euo pipefail
[[ $# == 3 ]] || { echo "usage: $0 PREPARED_LINUX COMPLETED_OUTPUT NEW_PACKAGE_DIR" >&2;exit 2; }
src=$(realpath "$1"); out=$(realpath "$2"); dst=$(realpath -m "$3")
here=$(cd "$(dirname "$0")" && pwd)
[[ ! -e "$dst" ]] || { echo "new package directory required" >&2; exit 2; }
: "${TARGET_CLANG:?use the same toolchain as the completed build}"
for file in vmlinux System.map modules.order .config arch/arm64/boot/Image arch/arm64/boot/dts/qcom/kaanapali-honor-ylp-w00.dtb; do test -s "$out/$file"; done
"$here/check-droidloom.sh" "$out/.config"
for symbol in RD_LZ4 BOOT_CONFIG SHIO_YLP_NATIVE_FDT; do grep -qx "CONFIG_$symbol=y" "$out/.config"; done
llvm-readelf -h "$out/vmlinux" | grep -q 'AArch64'
llvm-nm "$out/vmlinux" > "$out/shio-kernel-symbols.txt"
grep -q 'shio_ylp_prepare_fdt' "$out/shio-kernel-symbols.txt"
grep -q 'shio_ylp_board_begin' "$out/shio-kernel-symbols.txt"
# Rust Binder, EROFS and loop must be linked, not just declared in a fragment.
grep -qi 'binder' "$out/shio-kernel-symbols.txt"
grep -q 'erofs' "$out/shio-kernel-symbols.txt"
grep -q 'loop_init' "$out/shio-kernel-symbols.txt"
export KBUILD_BUILD_USER=ylp KBUILD_BUILD_HOST=preview KBUILD_BUILD_VERSION=1
export KBUILD_BUILD_TIMESTAMP='2026-12-15 00:00:00 UTC'
args=(-C "$src" O="$out" ARCH=arm64 LLVM=1 CC="$TARGET_CLANG" HOSTCC=cc LOCALVERSION= -j"$(nproc)")
# The upstream external keyboard relay is built against this exact output.
relay="$out/relay"; mkdir -p "$relay"
cp "$src"/drivers/input/keyboard/ylp-pogo-relay/{relay.c,serial.c,rx.h} "$src/lib/crc/crc-itu-t.c" "$relay/"
if grep -qx CONFIG_CRC_ITU_T=m "$out/.config"; then
    printf '%s\n' 'obj-m := ylp-oem.o' 'ylp-oem-y := serial.o relay.o' > "$relay/Makefile"
else
    printf '%s\n' 'obj-m := crc-itu-t.o ylp-oem.o' 'ylp-oem-y := serial.o relay.o' > "$relay/Makefile"
fi
make "${args[@]}" M="$relay" modules
mkdir -p "$dst"
cp "$out/arch/arm64/boot/Image" "$dst/Image"
cp "$out/arch/arm64/boot/dts/qcom/kaanapali-honor-ylp-w00.dtb" "$dst/kaanapali-honor-ylp-w00.dtb"
cp "$out/.config" "$dst/kernel.config"
cp "$here/lock.json" "$dst/upstream-lock.json"
release=$(make -s "${args[@]}" kernelrelease)
make "${args[@]}" INSTALL_MOD_PATH="$dst" DEPMOD=true modules_install
modpath="$dst/lib/modules/$release"
mkdir -p "$modpath/extra"
cp "$relay"/*.ko "$modpath/extra/"
# Do not expose local build/source symlinks or host paths.
rm -f "$modpath/build" "$modpath/source"
depmod -b "$dst" "$release"
printf '%s\n' "$release" > "$dst/kernel-release.txt"
printf '%s\n' 'Standalone kernel and exact matching modules; physical boot and Droidloom framework not verified. Not a partition flash package.' > "$dst/NOT-FOR-FLASH.txt"
(
 cd "$dst"
 find . -type f -print0 | sort -z | xargs -0 sha256sum > "$out/shio-kernel-package-sha256sum"
 cp "$out/shio-kernel-package-sha256sum" SHA256SUMS
)
echo "Collected $release in $dst"
