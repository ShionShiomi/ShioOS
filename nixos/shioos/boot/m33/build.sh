#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-only
set -euo pipefail
if [ "$#" != 4 ]; then echo "usage: build.sh M32_PREPARED_LINUX M32_KBUILD_OUTPUT BOARD_SOURCE DTC_1.7.2_FDT_CHECK_C" >&2;exit 2;fi
s=$(realpath "$1");o=$(realpath "$2");b=$(realpath "$3");c=$(realpath "$4");here=$(cd "$(dirname "$0")" && pwd)
test "$(git -C "$b" rev-parse HEAD)" = 911e9d3f1aacd0346c3b9f434fb3d64266c3364e
(cd "$s"; sha256sum --strict --quiet -c "$b/kernel/files.sha256")
grep -qx 'CONFIG_RD_LZ4=y' "$o/.config"
grep -qx 'CONFIG_BOOT_CONFIG=y' "$o/.config"
# M32 prepared kernel is a development tree; do not run this on other work.
python3 "$here/prepare.py" "$s" "$b" "$c"
export LANG=C.UTF-8 LC_ALL=C.UTF-8 KBUILD_BUILD_USER=ylp KBUILD_BUILD_HOST=preview KBUILD_BUILD_VERSION=1 KBUILD_BUILD_TIMESTAMP='2026-12-15 00:00:00 UTC'
"$s/scripts/config" --file "$o/.config" -e SHIO_YLP_NATIVE_FDT
args=(-C "$s" O="$o" ARCH=arm64 LLVM=1 HOSTCC=cc LOCALVERSION= -j"$(nproc)")
make "${args[@]}" olddefconfig
grep -qx 'CONFIG_SHIO_YLP_NATIVE_FDT=y' "$o/.config"
make "${args[@]}" qcom/kaanapali-honor-ylp-w00.dtb
test "$(sha256sum "$o/arch/arm64/boot/dts/qcom/kaanapali-honor-ylp-w00.dtb"|cut -d' ' -f1)" = 2a83629b064d91b282bcf8fc582b8143200bc7a28969ab255146a4a94a2ff138
make "${args[@]}" Image
sha256sum "$o/arch/arm64/boot/Image"
