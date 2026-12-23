#!/bin/sh
# Wholly disposable QEMU fixture. Do not run on a physical machine.
set -eu
export PATH=/run/current-system/sw/bin:/bin
export LC_ALL=C SYSTEMD_COLORS=0
B=/mnt/shio-m6
[ "$(id -u)" = 0 ] && [ "$(uname -m)" = aarch64 ] && [ "$(uname -r)" = 6.18.68 ]
[ "$(systemd-detect-virt --vm)" = qemu ] && [ "$(cat /proc/1/comm)" = systemd ] && [ ! -e /etc/initrd-release ]
[ "$(findmnt -nr -o MAJ:MIN,FSTYPE --target "$B")" = "$(cat /sys/class/block/vdb/dev) ext4" ]
case ",$(findmnt -nr -o OPTIONS --target "$B")," in *,ro,*) ;; *) exit 2;; esac
(cd "$B" && sha256sum -c --quiet SHA256SUMS)
[ "$(findmnt -nr -o MAJ:MIN,FSTYPE --target /)" = "$(cat /sys/class/block/vda/dev) ext4" ]
[ "$(readlink -f /dev/disk/by-label/YLP-ROOTFS)" = /dev/vda ]
top=$(cat "$B/expected-toplevel")
[ "$(readlink -f /run/booted-system)" = "$top" ] && [ "$(readlink -f /run/current-system)" = "$top" ]
[ "$(ls /sys/class/net)" = lo ] && [ "$(cat "$B/render-route")" = software-m11 ]
printf 'M14_STAGE2=%s root=YLP-ROOTFS kernel=6.18.68 isolation=lo\n' "$top"
if [ -d /sys/firmware/efi ]; then
    interp=$(sed -n '1s/^#!\([^ ]*\) -IB$/\1/p' "$(readlink -f /run/current-system/sw/bin/shioctl)")
    printf '%s\n' "$interp" | grep -Eq '^/nix/store/[a-z0-9]{32}-python3-[0-9.]+/bin/python3$'
    "$interp" -IB "$B/m14-efi-entry.py" --efi-entry
    printf 'M14_BOOT_MODE=uefi\n'
else
    printf 'M14_BOOT_MODE=direct-initrd\n'
fi
# The existing M11 launcher includes the exact stock Denial entry, its ordinary
# PAM session, independently gated KMS output, three MCP calls and 36 read-only
# board data checks. The M14 path doesn't install or execute board modules.
"$B/guest-bootstrap.sh"
systemctl is-active --quiet multi-user.target
printf 'M14_COMPLETE=multi-user-active\n'
