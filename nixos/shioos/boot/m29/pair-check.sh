#!/bin/sh
# SPDX-License-Identifier: MIT
# Arguments: prepared public U-Boot tree, private OEM HLOS DTB (overlay already applied), generated resource DTB
set -eu
test "$#" = 3 || { echo 'pair-check.sh PREPARED_UBOOT STOCK_COMPOSED.dtb RESOURCE.dtb' >&2; exit 2; }
src=$(realpath "$1"); here=$(CDPATH= cd -- "$(dirname "$0")" && pwd); tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT
(cd "$src"; sha256sum --quiet -c "$here/upstream-inputs.sha256")
mkdir "$tmp/inc"
ln -s "$src/include/ylp_resources.h" "$tmp/inc/ylp_resources.h"
ln -s "$src/dts/upstream/include/dt-bindings" "$tmp/inc/dt-bindings"
cc -O2 -DYLP_HOST -I"$tmp/inc" "$here/verify.c" "$src/drivers/ufs/ylp_resources.c" -lfdt -o "$tmp/check"
if [ "$2" = --build ]; then cp "$tmp/check" "$3"; else "$tmp/check" "$2" "$3"; fi
