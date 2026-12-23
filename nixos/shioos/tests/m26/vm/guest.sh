#!/bin/sh
# SPDX-License-Identifier: MIT
# Test sidecar for generic ARM64 QEMU, never installed on the integrated disk.
set -eu
export PATH=/run/current-system/sw/bin:/bin LC_ALL=C
phase=guard
trap 'rc=$?; echo "SHIO_LAYER_RETURN=$rc phase=$phase"' EXIT
test "$(uname -m)" = aarch64 && test "$(uname -r)" = 6.18.68
test "$(systemd-detect-virt --vm)" = qemu && test "$(cat /proc/1/comm)" = systemd
test "$(readlink -f /dev/disk/by-label/YLP-ROOTFS)" = /dev/vda
test "$(findmnt -nro MAJ:MIN,FSTYPE --target /)" = "$(cat /sys/class/block/vda/dev) ext4"
test "$(cat /sys/class/block/vdb/ro)" = 1 && test "$(ls /sys/class/net)" = lo
test "$(readlink -f /run/current-system)" = /nix/store/03g549wxqi07rd96r4xv4gy2qd2m342j-nixos-system-ylp-w00-27.05pre-git
test "$(cat /etc/shio/desktop)" = denial
test -x /nix/store/ah5jfhjdc44f2d990x4mv398mqwkj5wn-shio-denial-0.7.6-aarch64-linux/bin/deniald
test -x /opt/shioos/bin/shioctl-actions
test -s /opt/shioos/workspace-example.json
test "$(readlink /nix/var/nix/gcroots/shioctl-actions)" = /nix/store/g8328fclyk901l32mmgay6nanap02d99-shioctl-actions-0.2.0
phase=multi-user
systemctl start --no-block multi-user.target
for i in $(seq 1 50); do systemctl is-active --quiet multi-user.target && break; sleep 1; done
systemctl is-active --quiet multi-user.target
phase=owner
test ! -e /home/shio-layer-acceptance
install -d -m0755 /home
r=/home/shio-layer-acceptance
mkdir -m0755 "$r"
if ! getent passwd 1000 >/dev/null; then
  printf '%s\n' 'g shio-layer 1000 -' 'u shio-layer 1000:1000 "Temporary VM test" /home/shio-layer-acceptance/home /bin/sh' >"$r/test-user.conf"
  systemd-sysusers "$r/test-user.conf"
fi
install -d -m0700 -o 1000 -g 1000 "$r/home" "$r/home/state" "$r/home/project"
phase=workspace
interp=/nix/store/01kb7mraj8vbb2cyi8vg0l58swpxsk8m-python3-3.14.10/bin/python3
systemd-run --quiet --wait --pipe --uid=1000 --gid=1000 --setenv=HOME="$r/home" --setenv=XDG_STATE_HOME="$r/home/state" --property=NoNewPrivileges=yes --property=CapabilityBoundingSet= --property=AmbientCapabilities= --property=RuntimeMaxSec=100s --property=WorkingDirectory="$r/home" "$interp" -IB /mnt/shio-layer/probe.py
phase=complete
