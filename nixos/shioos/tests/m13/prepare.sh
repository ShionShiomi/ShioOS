#!/bin/sh
set -eu
[ "$#" = 2 ]
p=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
case "$2" in /*) ;; *) exit 2;; esac
test ! -e "$2" && test ! -L "$2"
printf '%s\n' "$1"|grep -Eq '^/nix/store/[a-z0-9]{32}-nixos-system-ylp-w00-[A-Za-z0-9._+-]+$'
temp=$(mktemp -d)
trap 'rm -r -- "$temp"' EXIT
mkdir -m0755 "$temp/files"
install -m0555 "$p/guest.sh" "$temp/files/"
install -m0444 "$p/guest_probe.py" "$temp/files/"
lock="$p/../../board-integration/build-lock.json"
printf '%s  %s\n' 705665eb21ab76af993c12c31c7b3afbc66975cf1a962286700dcea753f0c90f "$lock"|sha256sum -c --quiet -
install -m0444 "$lock" "$temp/files/board-lock.json"
printf '%s\n' "$1" > "$temp/files/generation"
chmod 0444 "$temp/files/generation"
(cd "$temp/files"; sha256sum board-lock.json guest.sh guest_probe.py generation >SHA256SUMS)
chmod 0444 "$temp/files/SHA256SUMS"
truncate -s 16M "$temp/vm-accessory.ext4"
mkfs.ext4 -q -t ext4 -L SHIO-M13-FIXTURE -d "$temp/files" "$temp/vm-accessory.ext4"
python3 -IB - "$temp/vm-accessory.ext4" "$2" <<'PY'
import os,shutil,sys
with open(sys.argv[1],"rb") as src,open(sys.argv[2],"xb") as dst:
    shutil.copyfileobj(src,dst)
    os.fchmod(dst.fileno(),0o444)
PY
