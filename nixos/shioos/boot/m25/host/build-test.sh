#!/bin/sh
# SPDX-License-Identifier: MIT
# Build unchanged original reader/filesystem translation units from a prepared tree.
set -eu
test "$#" -eq 2 || { echo "usage: build-test.sh PREPARED_UBOOT NEW_OUTPUT_DIRECTORY" >&2; exit 2; }
src=$(realpath "$1"); out=$(realpath -m "$2"); here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
(cd "$src" && sha256sum -c "$here/source-lock.sha256")
mkdir "$out"; cd "$out"; mkdir -p inc src
while read -r checksum path; do
  case "$path" in *.h) cp "$src/$path" "inc/${path##*/}";; *.c) cp "$src/$path" "src/${path##*/}";; esac
done < "$here/source-lock.sha256"
# Keep original on-disk types and all actual ext4 mount, inode, extent and IO code.
# Shims map host I/O, logging, memory allocation and time; no filesystem API is mocked.
for h in blk.h config.h fs_internal.h log.h memalign.h part.h div64.h fs.h rtc.h compiler.h ylp_sm8850.h ylp_screen.h linux/time.h linux/compat.h asm/cache.h asm/byteorder.h u-boot/sha256.h u-boot/uuid.h; do
  mkdir -p "inc/$(dirname "$h")"; printf '/* Offline host glue. */\n' > "inc/$h"
done
${CC:-cc} -std=gnu11 -O2 -ffunction-sections -fdata-sections -fno-strict-aliasing \
  -DYLP_HOST=1 -DCONFIG_YLP_SM8850_BACKEND=1 -Iinc -I"$here" -include "$here/compat.h" \
  src/*.c "$here/verify.c" -Wl,--gc-sections -lcrypto -lfdt -o verify
