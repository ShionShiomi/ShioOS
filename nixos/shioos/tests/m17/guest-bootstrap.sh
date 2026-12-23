#!/bin/sh
# This entire script is a disposable generic-QEMU fixture, never a target installer.
set -eu
PATH=/run/current-system/sw/bin:/run/wrappers/bin:/bin
LC_ALL=C
SYSTEMD_COLORS=0
export PATH LC_ALL SYSTEMD_COLORS
B=/mnt/shio-m17
R=/run/shio-m17
U=shio-m17
step=early
trap 'rc=$?; printf "M17_BOOTSTRAP_PHASE=%s\nM17_RETURN=%s\n" "$step" "$rc"' EXIT
test "$(id -u)" = 0 && test "$(uname -m)" = aarch64 && test "$(uname -r)" = 6.18.68
test "$(systemd-detect-virt --vm)" = qemu && test "$(cat /proc/1/comm)" = systemd
test ! -e /etc/initrd-release && test "$(ls /sys/class/net)" = lo
test "$(findmnt -nr -o MAJ:MIN,FSTYPE --target "$B")" = "$(cat /sys/class/block/vdb/dev) ext4"
case ",$(findmnt -nr -o OPTIONS --target "$B")," in *,ro,*) ;; *) exit 64;; esac
test "$(stat -c %a "$B")" = 755
(cd "$B"; sha256sum -c --quiet SHA256SUMS)
test "$(findmnt -nr -o MAJ:MIN,FSTYPE --target /)" = "$(cat /sys/class/block/vda/dev) ext4"
test "$(readlink -f /dev/disk/by-label/YLP-ROOTFS)" = /dev/vda
top=$(cat "$B/expected-toplevel")
test "$(readlink -f /run/booted-system)" = "$top"
test "$(readlink -f /run/current-system)" = "$top"
test "$(cat /etc/shio/desktop)" = denial
test -s /etc/shio/mcp.json
for unit in sshd.service display-manager.service greetd.service; do
    test "$(systemctl show --property LoadState --value "$unit")" = not-found
done
awk -F: '$1=="root"{ r++ } $2 !~ /^[!*]/{ unsealed=1 } END{exit(r!=1 || unsealed)}' /etc/shadow
test -L /etc/shio/board-modules
test ! -e /run/current-system/kernel-modules && test ! -L /run/current-system/kernel-modules
printf 'M17_STAGE2=%s root=YLP-ROOTFS kernel=6.18.68 isolation=lo\n' "$top"
printf 'M17_SHIPPED_ACCOUNTS_LOCKED=1\n'
py=$(sed -n '1s/^#!\([^ ]*\) -IB$/\1/p' "$(readlink -f /run/current-system/sw/bin/shioctl)")
printf '%s\n' "$py" | grep -Eq '^/nix/store/[a-z0-9]{32}-python3-[0-9.]+/bin/python3$'
if [ -d /sys/firmware/efi ]; then
    "$py" -IB "$B/m13-efi-readback.py" --efi-entry
    printf 'M17_BOOT_MODE=uefi\n'
else
    printf 'M17_BOOT_MODE=direct-initrd\n'
fi

step=generic-graphics
# Only the frozen generic 6.18 virtio closure is eligible for modprobe; 7.4
# data stay in the inactive Nix store, never on the active module search path.
modprobe -d "$B/kmods" virtio_gpu
ready=0
for _ in $(seq 1 30); do
  for f in /sys/class/drm/card[0-9]*-Virtual-*/status; do
    if [ -r "$f" ] && [ "$(cat "$f")" = connected ] && [ -c /dev/dri/card0 ] &&
        [ -c /dev/dri/renderD128 ]; then ready=1; break; fi
  done
  [ "$ready" = 0 ] || break
  sleep 1
done
test "$ready" = 1
test -d /sys/module/virtio_gpu && test -c /dev/tty1
test -L /run/opengl-driver && test -r /run/opengl-driver/lib/gbm/dri_gbm.so &&
    test -r /run/opengl-driver/lib/dri/kms_swrast_dri.so
udevadm settle --timeout=22 || :
gid=$(getent group shio-denial-seat | awk -F: 'NF==4 && $4=="" {print $3}')
test -n "$gid"
if awk -F: -v g="$gid" '$4==g { found=1 } END { exit(!found) }' /etc/passwd; then exit 65; fi
systemctl start --no-block multi-user.target
timeout 28s systemctl start seatd.service systemd-user-sessions.service systemd-logind.service
for i in $(seq 1 25); do [ ! -S /run/seatd.sock ] || break; sleep 1; done
test -S /run/seatd.sock
case "$(stat -c '%u:%g:%a' /run/seatd.sock)" in "0:$gid:660"|"0:$gid:770") ;; *) exit 65;; esac
printf 'M17_GRAPHICS=standard-virtio-existing-seatd\n'

step=ordinary-session
launcher=$(readlink -f /run/current-system/sw/bin/denial-session)
printf '%s\n' "$launcher" | grep -Eq '^/nix/store/[a-z0-9]{32}-shio-denial-0\.7\.6-aarch64-linux/bin/denial-session$'
D=${launcher%/bin/denial-session}
grep -Fxq "Exec=$launcher" "$D/share/wayland-sessions/denial.desktop"
printf '%s  %s\n' f188a9d98a28c6cca012b568c8266c123ca1d5e986053edd8583d030439c683e "$D/bin/deniald" \
 5722e4938124ba57e65f71122d6ac9f4469c5616dcc0ecc9b649f4177435e559 "$D/lib/denial/flutter/lib/libflutter_engine.so" | sha256sum -c --quiet -
printf 'M17_ORIGINAL_RELEASE_BYTES=verified\n'
if getent passwd "$U" >/dev/null; then exit 65; fi
install -d -m0755 "$R"
cat >"$R/temporary-uid.conf" <<'USER'
g shio-m17 15008 -
u shio-m17 15008:15008 "Disposable stage-2 verification" /run/shio-m17/home /bin/sh
m shio-m17 shio-denial-seat
USER
systemd-sysusers "$R/temporary-uid.conf"
test "$(id -u "$U")" = 15008
test "$(id -g "$U")" = 15008
case "$(id -Gn "$U")" in "shio-m17 shio-denial-seat"|"shio-denial-seat shio-m17") ;; *) exit 65;; esac
awk -F: '$1=="shio-m17" && $2 ~ /^[!*]/ {found=1} END{exit !found}' /etc/shadow
install -d -m0700 -o 15008 -g 15008 "$R/home" "$R/capture"
printf '%s\n' "$py" >"$R/python"
printf '%s\n' "$launcher" >"$R/launcher"
printf '%s\n' "$gid" >"$R/seat-gid"
chmod 0444 "$R/python" "$R/launcher" "$R/seat-gid"
chvt 1
log="$R/ordinary-output"
systemd-run --no-block --quiet --unit=shio-m17-desktop --uid="$U" --gid="$U" \
 --property=PAMName=login --property=TTYPath=/dev/tty1 --property=StandardInput=tty \
 --property=NoNewPrivileges=yes --property=CapabilityBoundingSet= --property=AmbientCapabilities= \
 --property=WorkingDirectory="$R/home" --property=RuntimeMaxSec=540s \
 --property=StandardOutput=append:"$log" --property=StandardError=journal \
 --setenv=XDG_SESSION_TYPE=wayland --setenv=XDG_SEAT=seat0 --setenv=XDG_VTNR=1 \
 --setenv=XDG_CURRENT_DESKTOP=Denial --setenv=DESKTOP_SESSION=denial "$B/guest-session.sh"
step=live-capture
seen=0
start=0
# Forward actual readback records as they appear, not synthetic state.
sent_pre=0
sent_egl=0
sent_entry=0
for i in $(seq 1 268); do
  state=$(systemctl is-active shio-m17-desktop.service || :)
  if [ "$state" = active ] || [ "$state" = activating ]; then seen=1
  elif [ "$seen" = 1 ] || [ "$i" -gt 10 ]; then break; fi
  if [ "$sent_pre" = 0 ] && [ -f "$log" ] && grep -aq '^M17_BOARD=.*"phase":"pre"' "$log"; then
      grep -a '^M17_BOARD=.*"phase":"pre"' "$log" | head -1
      sent_pre=1
  fi
  if [ "$sent_egl" = 0 ] && [ -f "$log" ] && grep -aq '^M15_EGL=' "$log"; then
      grep -a '^M15_EGL=' "$log" | head -1
      sent_egl=1
  fi
  if [ "$sent_entry" = 0 ] && [ -f "$log" ] && grep -aFxq 'M17_DESKTOP_PHASE=original-launcher-executed' "$log"; then
      grep -a '^M17_DESKTOP_PHASE=' "$log" | head -2
      sent_entry=1
  fi
  if [ "$start" = 0 ] && [ -f "$R/capture/start" ] && [ ! -L "$R/capture/start" ] &&
     [ "$(stat -c '%u:%s' "$R/capture/start")" = 15008:5 ] &&
     [ "$(cat "$R/capture/start")" = good ]; then
      test "$sent_pre" = 1
      test "$sent_egl" = 1
      test "$sent_entry" = 1
      printf 'M15_CAPTURE_START=real-fenced-guest-KMS\n'
      start=1
  fi
  sleep 2
done
if [ -f "$log" ]; then
   awk -v pre="$sent_pre" -v egl="$sent_egl" -v phases="$sent_entry" '
     { if (pre==1 && $0 ~ /^M17_BOARD=.*"phase":"pre"/) next;
       if (egl==1 && $0 ~ /^M15_EGL=/) next;
       if (phases==1 && $0 ~ /^M17_DESKTOP_PHASE=(real-native-fence-gate-passed|original-launcher-executed)$/) next;
       print; }' "$log"
fi
systemctl show shio-m17-desktop.service -p Result -p ExecMainStatus | sed 's/^/M17_DESKTOP_UNIT_/'
if [ "$start" != 1 ] || [ ! -f "$R/capture/finish" ]; then
    journalctl -b -u shio-m17-desktop.service --output cat --no-pager -n 16 || :
    exit 67
fi
test ! -L "$R/capture/finish"
test "$(stat -c '%u:%s' "$R/capture/finish")" = 15008:5
test "$(cat "$R/capture/finish")" = good
test "$(systemctl show shio-m17-desktop.service -p Result --value)" = success
test "$(systemctl show shio-m17-desktop.service -p ExecMainStatus --value)" = 0
systemctl is-active --quiet multi-user.target
printf 'M15_CAPTURE_END=stable-same-session\nM17_COMPLETE=multi-user-active\n'
