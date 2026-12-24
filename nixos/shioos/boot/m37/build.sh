#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-only
set -euo pipefail
if [ "$#" != 4 ]; then echo 'usage: build.sh M33-Image UPSTREAM-0005-PATCH DTC-1.7.2-DIRECTORY OUTPUT-DIRECTORY' >&2; exit 2; fi
img=$(realpath "$1");patch=$(realpath "$2");dtc=$(realpath "$3");out=$(realpath -m "$4");here=$(cd "$(dirname "$0")" && pwd)
mkdir -p "$out"
python3 - "$img" "$patch" "$out" <<'PY'
import hashlib, pathlib, struct, sys
img,patch,out=map(pathlib.Path,sys.argv[1:])
def sha(b): return hashlib.sha256(b).hexdigest()
b=img.read_bytes()
assert sha(b)=="b5a03127d25e5d9c60dad0155072123d75ad4a9d34e5183f81fe7dbd5dc2288e"
magic=b"\xd0\x0d\xfe\xed"; i=-1; found=[]
while True:
    i=b.find(magic,i+1)
    if i<0:break
    if i+8>len(b):continue
    n=struct.unpack_from(">I",b,i+4)[0]
    if n==118518 and sha(b[i:i+n])=="2a83629b064d91b282bcf8fc582b8143200bc7a28969ab255146a4a94a2ff138":
        found.append(b[i:i+n])
assert len(found)==1
board=found[0]; (out/"public-board.dtb").write_bytes(board)
lines=patch.read_bytes().splitlines(keepends=True)
i=lines.index(b"+++ b/drivers/ufs/ylp_compose.h\n")+2
header=b"".join(x[1:] for x in lines[i:i+219])
assert sha(header)=="532ca4c1afb7d7ce35a64a94ae49a09307d007e26de9138875f762f4cf46ed46"
(out/"ylp_compose.h").write_bytes(header)
with (out/"board.inc").open("w") as f:
    f.write("static const unsigned char board[] __attribute__((aligned(8))) = {\n")
    for i in range(0,len(board),32):f.write(",".join(map(str,board[i:i+32]))+",\n")
    f.write("};\n")
PY
test "$(sha256sum "$dtc/libfdt/fdt_check.c" | cut -d' ' -f1)" = 17475451c6fece9b27097b3a3709540299e2316ca33a1c37605b97230ff31c7e
cp "$here/probe.c" "$out/probe.c"
cd "$out"
cc -DHOST_TEST -O2 -I "$dtc/libfdt" probe.c "$dtc/libfdt"/fdt*.c -o probe-host
zig cc -target aarch64-linux-musl -static -Os -s -I "$dtc/libfdt" probe.c "$dtc/libfdt"/fdt*.c -o shio-ylp-fdt-check
sha256sum shio-ylp-fdt-check
