#!/bin/sh
# Invoked only from guest-matrix's already-verified disposable generic VM.
set -eu
R=/run/shio-m15
B=/mnt/shio-m15
X=/mnt/shio-m15-release
U=shio-m15
install -d -m0755 /etc/shio
test "$(findmnt -nr -o LABEL,FSTYPE --target "$X")" = "SHIO-M15-RELEASE iso9660"
D=$(cat "$X/desktop-package")
mcp=$(cat "$X/mcp-package")
printf '%s\n' "$D" | grep -Eq '^/nix/store/[a-z0-9]{32}-shio-denial-0\.7\.6-aarch64-linux$'
printf '%s\n' "$mcp" | grep -Eq '^/nix/store/[a-z0-9]{32}-shioctl-0\.2\.0$'
printf '%s  %s\n' f188a9d98a28c6cca012b568c8266c123ca1d5e986053edd8583d030439c683e "$D/bin/deniald" \
  5722e4938124ba57e65f71122d6ac9f4469c5616dcc0ecc9b649f4177435e559 "$D/lib/denial/flutter/lib/libflutter_engine.so" | sha256sum -c --quiet -
grep -Fxq "Exec=$D/bin/denial-session" "$D/share/wayland-sessions/denial.desktop"
printf '%s\n' "$D/bin/denial-session" >"$R/launcher"
install -d -m0755 /run/systemd/user
for f in "$D"/lib/systemd/user/*; do
    [ ! -f "$f" ] || install -m0644 "$f" "/run/systemd/user/${f##*/}"
done
printf '{"mcpServers":{"shio":{"args":["mcp"],"command":"%s/bin/shioctl"}}}\n' "$mcp" >/etc/shio/mcp.json

# Existing supported private device broker used in M3 / M12. No permission
# changes to /dev/udmabuf, no kvm/video/render groups and no leaked privileges.
DSEAT=$(cat "$R/seatd-path")
test -x "$DSEAT/bin/seatd"
systemd-run --quiet --no-block --unit=shio-m15-seatd -p Type=simple \
  "$DSEAT/bin/seatd" -u root -g "$U" -l error
for i in $(seq 1 20); do [ ! -S /run/seatd.sock ] || break; sleep 1; done
test -S /run/seatd.sock
case "$(stat -c %u:%g:%a /run/seatd.sock)" in 0:15008:660|0:15008:770) ;; *) exit 66 ;; esac
# Matched negative: remove only the probe's visibility of udmabuf in its own
# private service namespace. This does not affect the real desktop service.
log0=$R/hidden-device.proof
r0=0
systemd-run --quiet --wait --collect --unit=shio-m15-hidden-device --uid="$U" --gid="$U" \
  --property=PAMName=login --property=TTYPath=/dev/tty1 --property=StandardInput=tty \
  --property=InaccessiblePaths=/dev/udmabuf --property=NoNewPrivileges=yes \
  --property=CapabilityBoundingSet= --property=AmbientCapabilities= \
  --property=RuntimeMaxSec=65s --property=StandardOutput=append:"$log0" --property=StandardError=journal \
  --setenv=XDG_SESSION_TYPE=wayland --setenv=XDG_SEAT=seat0 --setenv=XDG_VTNR=1 \
  "$B/guest-probe-session.sh" device-hidden-control --broker --node /dev/dri/card0 || r0=$?
[ ! -f "$log0" ] || cat "$log0"
printf 'M15_PROBE_END=device-hidden-control:%s\n' "$r0"
if [ "$r0" != 0 ]; then
  journalctl -b -u shio-m15-hidden-device.service --output cat --no-pager -n 12 || :
fi
install -d -m0700 -o 15008 -g 15008 "$R/capture"
log=$R/exact-desktop.out
systemd-run --quiet --no-block --unit=shio-m15-desktop --uid="$U" --gid="$U" \
  --property=PAMName=login --property=TTYPath=/dev/tty1 --property=StandardInput=tty \
  --property=NoNewPrivileges=yes --property=CapabilityBoundingSet= --property=AmbientCapabilities= \
  --property=WorkingDirectory="$R/home" --property=RuntimeMaxSec=475s \
  --property=StandardOutput=append:"$log" --property=StandardError=journal \
  --setenv=XDG_SESSION_TYPE=wayland --setenv=XDG_SEAT=seat0 --setenv=XDG_VTNR=1 \
  --setenv=XDG_CURRENT_DESKTOP=Denial --setenv=DESKTOP_SESSION=denial \
  "$B/desktop-session.sh"
seen=0
start=0
for i in $(seq 1 224); do
  case "$(systemctl is-active shio-m15-desktop.service || :)" in
    active|activating) seen=1 ;;
    *) [ "$seen" = 0 ] && [ "$i" -lt 10 ] || break ;;
  esac
  if [ "$start" = 0 ] && [ -f "$R/capture/start" ] && [ ! -L "$R/capture/start" ] &&
     [ "$(stat -c '%u:%s' "$R/capture/start")" = 15008:5 ] &&
     [ "$(cat "$R/capture/start")" = good ]; then
      start=1
      printf 'M15_CAPTURE_START=real-fenced-guest-KMS\n'
  fi
  sleep 2
done
if [ -f "$log" ]; then cat "$log"; fi
systemctl show shio-m15-desktop.service -p Result -p ExecMainStatus | sed 's/^/M15_DESKTOP_UNIT_/'
if ! test -f "$R/capture/finish"; then
  journalctl -b -u shio-m15-desktop.service --output cat --no-pager -n 12 || :
  exit 66
fi
test ! -L "$R/capture/finish"
test "$(stat -c '%u:%s' "$R/capture/finish")" = 15008:5
test "$(cat "$R/capture/finish")" = good
test "$start" = 1
test "$(systemctl show shio-m15-desktop.service -p Result --value)" = success
test "$(systemctl show shio-m15-desktop.service -p ExecMainStatus --value)" = 0
printf 'M15_CAPTURE_END=stable-same-session\n'
