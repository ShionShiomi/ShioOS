#!/bin/sh
# Generic offline ARM64 LIVE VM only; the existing ShioOS base artifacts stay unchanged.
set -eu
PATH=/run/current-system/sw/bin:/run/wrappers/bin:/bin
LC_ALL=C
SYSTEMD_COLORS=0
export PATH LC_ALL SYSTEMD_COLORS
B=/mnt/shio-m15
M=/mnt/shio-m3
R=/run/shio-m15
U=shio-m15
step=guest-guards
trap 'rc=$?; printf "M15_SETUP_PHASE=%s\nM15_MATRIX_RETURN=%s\n" "$step" "$rc"' EXIT
test "$(id -u)" = 0 && test "$(uname -m)" = aarch64 && test "$(uname -r)" = 6.18.68
test "$(systemd-detect-virt --vm)" = qemu && test "$(cat /proc/1/comm)" = systemd
test "$(ls /sys/class/net)" = lo && test -r /etc/os-release && test ! -e /etc/initrd-release
test "$(findmnt -nr -o LABEL,FSTYPE --target "$B")" = "SHIO-M15-QA iso9660"
case ",$(findmnt -nr -o OPTIONS --target "$B")," in *,ro,*) ;; *) exit 65;; esac
(cd "$B"; sha256sum -c --quiet SHA256SUMS)
install -d -m0755 "$M" "$R" "$R/live-store" "$R/layered-store"
mount -t iso9660 -o ro,nodev,nosuid LABEL=SHIOM3 "$M"
test "$(findmnt -nr -o LABEL,FSTYPE --target "$M")" = "SHIOM3 iso9660"
(cd "$M"; sha256sum -c --quiet SHA256SUMS)
# Only the already delivered M3 package closure; no additional kernel/firmware.
step=store-overlay
mount --bind /nix/store "$R/live-store"
layers="$R/live-store:$M/store"
if grep -Fqw shio_m15_desktop=1 /proc/cmdline; then
    X=/mnt/shio-m15-release
    install -d -m0755 "$X"
    mount -t iso9660 -o ro,nodev,nosuid LABEL=SHIO-M15-RELEASE "$X"
    test "$(findmnt -nr -o LABEL,FSTYPE --target "$X")" = "SHIO-M15-RELEASE iso9660"
    (cd "$X"; sha256sum -c --quiet SHA256SUMS)
    layers="$R/live-store:$X/store:$M/store"
fi
# Put both immutable add-ons in one overlay. Nesting a third layer on
# top of NixOS Live's existing store overlay exceeds Linux's stack depth.
mount -t overlay overlay -o "ro,lowerdir=$layers" "$R/layered-store"
mount --bind "$R/layered-store" /nix/store
for f in python-path mesa-path denial-path seatd-path; do install -m0644 "$M/$f" "$R/$f"; done
test "$(cat "$R/mesa-path")" = /nix/store/ip88n6j721iv6v9hzis49xz1s4307z42-mesa-26.3.1
test -x "$(cat "$R/python-path")/bin/python3"
test -r "$(cat "$R/mesa-path")/lib/gbm/dri_gbm.so"
test -r "$(cat "$R/mesa-path")/lib/dri/kms_swrast_dri.so"
if [ ! -e /run/opengl-driver ] && [ ! -L /run/opengl-driver ]; then
  ln -s "$(cat "$R/mesa-path")" /run/opengl-driver
fi
test "$(readlink -f /run/opengl-driver/lib/dri/kms_swrast_dri.so)" = "$(readlink -f "$(cat "$R/mesa-path")/lib/dri/kms_swrast_dri.so")"
step=virtual-device
if ! test -c /dev/dri/renderD128; then modprobe virtio_gpu; fi
for i in $(seq 1 25); do
  [ ! -c /dev/dri/renderD128 ] || break
  sleep 1
done
test -c /dev/dri/renderD128
test -c /dev/dri/card0
step=ordinary-seat-services
systemctl start --no-block multi-user.target
timeout 45s systemctl start systemd-user-sessions.service systemd-logind.service
udevadm settle --timeout=20 || :
step=fixture-user
# Stock NixOS is free to expose its upstream rule under /etc/udev/rules.d.
install -d -m0700 -o 15008 -g 15008 "$R/home"
cat >"$R/user.conf" <<'USER'
g shio-m15 15008 -
u shio-m15 15008:15008 "Disposable ARM64 fixture" /run/shio-m15/home /bin/sh
USER
if getent passwd "$U" >/dev/null; then exit 65; fi
systemd-sysusers "$R/user.conf"
test "$(id -u "$U")" = 15008
test "$(id -G "$U")" = 15008
awk -F: '$1=="shio-m15" && $2 ~ /^[!*]/ {secure=1} END {exit !secure}' /etc/shadow
test -c /dev/tty1 && chvt 1
printf 'M15_MATRIX=ready\n'
test "$(stat -c %a "$B")" = 755 || { echo M15_FIXTURE_CANNOT_TRAVERSE; exit 66; }
test "$(stat -c %a "$B/guest-probe-session.sh")" = 555
if [ -c /dev/udmabuf ]; then
  printf 'M15_UDMABUF_NODE_META=%s\n' "$(stat -c '%u:%g:%a' /dev/udmabuf)"
else
  printf 'M15_UDMABUF_NODE_META=missing\n'
fi
printf 'M15_UDMABUF_RULES=%s\n' "$(udevadm info -q property -n /dev/udmabuf 2>/dev/null | grep -E '^(TAGS|CURRENT_TAGS)=' | grep -o uaccess | head -n1 || :)"
run_probe() {
  phase=$1; shift
  log=$R/$phase.proof
  unit=shio-m15-$phase
  status=0
  systemd-run --quiet --wait --collect --unit "$unit" \
    --uid="$U" --gid="$U" --property=NoNewPrivileges=yes \
    --property=CapabilityBoundingSet= --property=AmbientCapabilities= \
    --property=WorkingDirectory="$R/home" --property=RuntimeMaxSec=65s \
    --property=StandardOutput=append:"$log" --property=StandardError=journal \
    "$@" "$B/guest-probe-session.sh" "$phase" || status=$?
  if [ -f "$log" ]; then cat "$log"; fi
  printf 'M15_PROBE_END=%s:%s\n' "$phase" "$status"
  if [ "$status" != 0 ]; then
    journalctl -b -u "$unit.service" --output cat --no-pager -n 8 || :
  fi
  return "$status"
}
run_local() {
  phase=$1; std=$2
  run_probe "$phase" --property=PAMName=login --property=TTYPath=/dev/tty1 \
    --property=StandardInput="$std" --setenv=XDG_SESSION_TYPE=wayland \
    --setenv=XDG_SEAT=seat0 --setenv=XDG_VTNR=1
}
step=render-probes
if grep -Fqw shio_m15_desktop=1 /proc/cmdline; then
  test -x "$B/desktop-bootstrap.sh"
  "$B/desktop-bootstrap.sh"
  exit 0
fi
ret=0
run_probe no-local-seat || ret=66
run_local m14-pam null || ret=66
# Keep the same UID/GID, driver, platform, device and binaries. The
# standard local VT connection is the only intended unit-setup difference.
run_local normal-seat tty || ret=66
run_local softpipe-control tty || ret=66
exit "$ret"
