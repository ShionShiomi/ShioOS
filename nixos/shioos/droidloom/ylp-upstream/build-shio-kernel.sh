#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Native YLP Droidloom kernel with ShioOS M33 standard-entry FDT adapter.
# Uses only a new work directory. No device access, signatures, or flash packaging.
set -euo pipefail
[[ $# == 4 ]] || { echo "usage: $0 BOARD_CHECKOUT LINUX_GIT DTC_1.7.2_FDT_CHECK_C NEW_WORKDIR" >&2; exit 2; }
here=$(cd "$(dirname "$0")" && pwd)
board=$(realpath "$1"); linux=$(realpath "$2"); checker=$(realpath "$3"); work=$(realpath -m "$4")
python3 - "$here/lock.json" "$board" "$linux" "$work" "$checker" <<'PY'
import hashlib,json,subprocess,sys
from pathlib import Path
lock=json.loads(Path(sys.argv[1]).read_text()); b,l,w,checker=map(Path,sys.argv[2:])
def git(p,*args):return subprocess.check_output(["git","-C",str(p),*args],text=True).strip()
def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
assert git(b,"rev-parse","HEAD")==lock["commit"],"wrong board revision"
assert not git(b,"status","--porcelain"),"board checkout modified"
assert git(l,"cat-file","-t",lock["linux_base"])=="commit","missing pinned Linux commit"
assert not w.exists() and all(not w.is_relative_to(p) for p in (b,l)),"new output outside source"
for f,h in lock["source_files_sha256"].items(): assert digest(b/f)==h,f
assert digest(checker)=="17475451c6fece9b27097b3a3709540299e2316ca33a1c37605b97230ff31c7e","dtc source hash"
print("Verified locked board and checker inputs")
PY
mkdir -p "$work"
"$board/tools/prepare.sh" "$linux" "$work/linux"
# Its exact source guards check that the previously verified standard-entry
# code and U-Boot composition definition still match; no guard is relaxed.
python3 "$here/../../boot/m33/prepare.py" "$work/linux" "$board" "$checker"
cp -a "$board" "$work/board-shio"
"$work/linux/scripts/config" --file "$work/board-shio/kernel/preview.config" \
  -e RD_LZ4 -e BOOT_CONFIG -e SHIO_YLP_NATIVE_FDT
export YLP_WAYDROID=1 YLP_FILESYSTEMS=1 YLP_USB=peripheral
cd "$work/board-shio"
if [[ -n ${TARGET_CLANG:-} && -n ${RUST_LIB_SRC:-} ]]; then
    "$work/board-shio/tools/build.sh" "$work/linux" "$work/output" full
else
    nix-shell --pure --keep YLP_WAYDROID --keep YLP_FILESYSTEMS --keep YLP_USB \
      --run "$(printf '%q ' "$work/board-shio/tools/build.sh" "$work/linux" "$work/output" full)"
fi
"$here/check-droidloom.sh" "$work/output/.config"
for symbol in RD_LZ4 BOOT_CONFIG SHIO_YLP_NATIVE_FDT; do grep -qx "CONFIG_$symbol=y" "$work/output/.config"; done
sha256sum "$work/output/arch/arm64/boot/Image" "$work/output/arch/arm64/boot/dts/qcom/kaanapali-honor-ylp-w00.dtb"
echo 'ShioOS board kernel component only; on-device boot and composed new DT remain unverified.'
