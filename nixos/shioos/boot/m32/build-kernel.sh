#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
set -euo pipefail
if [ "$#" != 4 ]; then echo 'usage: build-kernel.sh UPSTREAM_GIT LINUX_7.4_TAR_XZ NEW_SOURCE_DIR NEW_OBJECT_DIR' >&2; exit 2; fi
overlay=$(realpath "$1"); archive=$(realpath "$2"); src=$(realpath -m "$3"); obj=$(realpath -m "$4")
[ ! -e "$src" ] && [ ! -e "$obj" ] || { echo 'refusing to reuse a build/input directory' >&2; exit 1; }
test "$(git -C "$overlay" rev-parse HEAD)" = 911e9d3f1aacd0346c3b9f434fb3d64266c3364e
test -z "$(git -C "$overlay" status --porcelain --untracked-files=all)"
test "$(cat "$overlay/kernel/upstream")" = 87b69755cfd30f028f8f8822a7f1ea88036f7d88
test "$(sha256sum "$archive" | cut -d' ' -f1)" = 59e4a4492710120c2bbbb4308a230137d40e5c3addfda656ef443153f02c5db6
export LANG=C.UTF-8 LC_ALL=C.UTF-8
mkdir "$src" "$obj"
tar -xJf "$archive" --strip-components=1 -C "$src"
(cd "$src"; while IFS= read -r p; do git apply --whitespace=error "$overlay/kernel/$p"; done < "$overlay/kernel/series"; cp "$overlay"/board/*.dts* arch/arm64/boot/dts/qcom/; sha256sum --strict --quiet -c "$overlay/kernel/files.sha256")
export KBUILD_BUILD_USER=ylp KBUILD_BUILD_HOST=preview KBUILD_BUILD_VERSION=1
export KBUILD_BUILD_TIMESTAMP='2026-12-15 00:00:00 UTC'
args=(-C "$src" O="$obj" ARCH=arm64 LLVM=1 HOSTCC=cc LOCALVERSION= -j"$(nproc)")
cp "$overlay/kernel/preview.config" "$obj/.config"
make "${args[@]}" olddefconfig
cp "$obj/.config" "$obj/config.reference"
"$src/scripts/config" --file "$obj/.config" -e RD_LZ4 -e BOOT_CONFIG
make "${args[@]}" olddefconfig
for key in RD_LZ4 DECOMPRESS_LZ4 LZ4_DECOMPRESS BOOT_CONFIG EFI EFI_STUB BLK_DEV_INITRD; do grep -qx "CONFIG_$key=y" "$obj/.config"; done
"$src/scripts/diffconfig" "$obj/config.reference" "$obj/.config" | tee "$obj/config.delta"
make "${args[@]}" Image qcom/kaanapali-honor-ylp-w00.dtb
sha256sum "$obj/arch/arm64/boot/Image" "$obj/arch/arm64/boot/dts/qcom/kaanapali-honor-ylp-w00.dtb" "$obj/.config"
