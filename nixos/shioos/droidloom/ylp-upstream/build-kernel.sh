#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Independent build entry for the pinned public board profile.
# Does not alter M41, existing Linux checkouts, or any Android partition.
set -euo pipefail
[[ $# == 3 ]] || { echo "usage: $0 BOARD_CHECKOUT LINUX_GIT NEW_WORKDIR" >&2; exit 2; }
here=$(cd "$(dirname "$0")" && pwd)
board=$(realpath "$1")
linux=$(realpath "$2")
work=$(realpath -m "$3")
[[ ! -e "$work" ]] || { echo "new workdir required" >&2; exit 2; }
python3 - "$here/lock.json" "$board" "$linux" "$work" <<'PY'
import hashlib,json,subprocess,sys
from pathlib import Path
lock=json.loads(Path(sys.argv[1]).read_text()); b,l,w=map(Path,sys.argv[2:])
def git(p,*args):return subprocess.check_output(["git","-C",str(p),*args],text=True).strip()
assert git(b,"rev-parse","HEAD")==lock["commit"],"wrong board revision"
assert not git(b,"status","--porcelain"),"board checkout modified"
assert git(l,"cat-file","-t",lock["linux_base"])=="commit","missing pinned Linux commit"
assert not w.exists() and all(not w.is_relative_to(p) for p in (b,l)),"output must be new and outside inputs"
for f,digest in lock["source_files_sha256"].items():
    assert hashlib.sha256((b/f).read_bytes()).hexdigest()==digest,f
print("Verified board and profile inputs")
PY
# Upstream's pinned Nix shell supplies matching LLVM, Rust, bindgen, rust-src.
# Source preparation verifies all 471 patched-file hashes before compilation.
mkdir -p "$work"
export YLP_WAYDROID=1 YLP_FILESYSTEMS=1
"$board/tools/prepare.sh" "$linux" "$work/linux"
cd "$board"
nix-shell --pure --keep YLP_WAYDROID --keep YLP_FILESYSTEMS --run "$(printf '%q ' "$board/tools/build.sh" "$work/linux" "$work/output" full)"
"$here/check-droidloom.sh" "$work/output/.config"
sha256sum "$work/output/arch/arm64/boot/Image"
echo 'Standalone upstream board kernel; no ShioOS M33 firmware FDT adapter or flash packaging has been added.'
