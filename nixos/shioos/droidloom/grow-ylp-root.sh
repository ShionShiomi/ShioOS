# SPDX-License-Identifier: MIT
# Called only by the explicitly enabled dedicated YLP installation profile.
# Never creates a filesystem or changes partition boundaries.
set -eu
stop() { printf 'ShioOS Droidloom storage: %s\n' "$*" >&2; exit 1; }
grep -Eq '(^| )shio\.install=ylp-single-v1( |$)' /proc/cmdline || stop "not the single-system YLP boot"
[ "$(findmnt -n -o FSTYPE --target /)" = ext4 ] || stop "root is not ext4"
source=$(findmnt -n -o SOURCE --target /)
case "$source" in /dev/*) ;; *) stop "root is not a block device";; esac
dev=$(readlink -f -- "$source") || stop "cannot resolve root device"
[ -b "$dev" ] || stop "resolved root is not a block device"
base=${dev##*/}
case "$base" in ""|*[!a-zA-Z0-9_-]*) stop "bad root device name";; esac
[ -r "/sys/class/block/$base/partition" ] || stop "root is not a GPT partition"
grep -qx 'PARTNAME=userdata' "/sys/class/block/$base/uevent" || stop "root is not userdata"
count=0
for ue in /sys/class/block/*/uevent; do
    if grep -qx 'PARTNAME=userdata' "$ue"; then count=$((count+1)); fi
done
[ "$count" = 1 ] || stop "userdata is ambiguous"
[ "$(blockdev --getsize64 "$dev")" = 484997857280 ] || stop "unexpected physical partition size"
[ "$(blockdev --getro "$dev")" = 0 ] || stop "root block device is read only"
[ "$(blkid -p -s UUID -o value "$dev")" = 44444444-4444-4444-8888-888888888888 ] || stop "not the ShioOS filesystem"
# Grow the pre-existing ext4 filesystem, not the GPT partition. resize2fs
# online is idempotent; no data format/erase and no operation on other disks.
resize2fs "$dev"
available=$(df -B1 --output=avail / | tail -n 1 | tr -d ' ')
case "$available" in ""|*[!0-9]*) stop "cannot read available space";; esac
[ "$available" -ge 21474836480 ] || stop "Droidloom needs at least 20 GiB free"
printf 'ShioOS Droidloom storage ready: %s bytes available\n' "$available"
