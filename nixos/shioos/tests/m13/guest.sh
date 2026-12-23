#!/bin/sh
# Disposable generic QEMU only. This runs AFTER official NixOS stage 1.
set -eu
export PATH=/run/current-system/sw/bin:/bin
export LC_ALL=C SYSTEMD_COLORS=0
B=/mnt/shio-m13
R=/run/shio-m13
stage=guard
finish() { rc=$?; printf 'M13_GUEST_RETURN=%s phase=%s\n' "$rc" "$stage"; }
trap finish EXIT
[ "$(id -u)" = 0 ] && [ "$(uname -m)" = aarch64 ] && [ "$(uname -r)" = 6.18.68 ]
[ "$(systemd-detect-virt --vm)" = qemu ]
[ "$(cat /proc/1/comm)" = systemd ] && [ ! -e /etc/initrd-release ]
case ",$(findmnt -nr -o OPTIONS --target "$B")," in *,ro,*) ;; *) exit 2;; esac
[ "$(findmnt -nr -o MAJ:MIN,FSTYPE --target "$B")" = "$(cat /sys/class/block/vdb/dev) ext4" ]
(cd "$B" && sha256sum -c --quiet SHA256SUMS)
[ "$(findmnt -nr -o MAJ:MIN,FSTYPE --target /)" = "$(cat /sys/class/block/vda/dev) ext4" ]
[ "$(readlink -f /dev/disk/by-label/YLP-ROOTFS)" = /dev/vda ]
test "$(cat "$B/generation")" = "$(readlink -f /run/booted-system)"
test "$(cat "$B/generation")" = "$(readlink -f /run/current-system)"
test "$(ls /sys/class/net)" = lo
test "$(cat /etc/shio/desktop)" = denial
test -s /etc/shio/mcp.json
test "$(systemctl show --property=LoadState --value sshd.service)" = not-found
test "$(systemctl show --property=LoadState --value display-manager.service)" = not-found
awk -F: '$1=="root"{ r++ } $2 !~ /^[!*]/{ bad=1 } END{exit(r!=1 || bad)}' /etc/shadow
[ ! -e /etc/shio/board-modules ] && [ ! -L /etc/shio/board-modules ]
[ ! -e /run/current-system/kernel-modules ] && [ ! -L /run/current-system/kernel-modules ]
printf 'M13_STAGE2=%s root=YLP-ROOTFS kernel=6.18.68 isolation=lo\n' "$(readlink -f /run/booted-system)"
interp=$(sed -n '1s/^#!\([^ ]*\) -IB$/\1/p' "$(readlink -f /run/current-system/sw/bin/shioctl)")
printf '%s\n' "$interp"|grep -Eq '^/nix/store/[a-z0-9]{32}-python3-[0-9.]+/bin/python3$'
if [ -d /sys/firmware/efi ]; then
    printf 'M13_EFI=observed\n'
    "$interp" -IB "$B/guest_probe.py" --efi-entry
else
    printf 'M13_EFI=not-observed\n'
fi

stage=systemd
systemctl start --no-block multi-user.target
for i in $(seq 1 35); do
    systemctl is-active --quiet multi-user.target && break
    sleep 1
done
systemctl is-active --quiet multi-user.target
printf 'M13_SYSTEMD=multi-user-active\n'

stage=mcp
getent passwd shio-m13 >/dev/null && exit 3
install -d -m0755 "$R"
cat >"$R/users.conf" <<'CONF'
g shio-m13 15008 -
u shio-m13 15008:15008 "Disposable early boot verification" /run/shio-m13/user /bin/sh
CONF
systemd-sysusers "$R/users.conf"
awk -F: '$1=="shio-m13" && $2 ~ /^[!*]/ { ok=1 } END {exit(!ok)}' /etc/shadow
install -d -m0700 -o 15008 -g 15008 "$R/user"
systemd-run --quiet --wait --pipe --uid=shio-m13 --gid=shio-m13 \
    --property=NoNewPrivileges=yes --property=CapabilityBoundingSet= --property=AmbientCapabilities= \
    --property=RuntimeMaxSec=55s --property=WorkingDirectory="$R/user" "$interp" -IB "$B/guest_probe.py"
stage=complete
