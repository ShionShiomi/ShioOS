#!/bin/sh
# Standard unprivileged unit; no access rules, account groups, or driver state changes.
set -eu
R=/run/shio-m15
B=/mnt/shio-m15
PATH=/run/current-system/sw/bin:/bin
export PATH
test "$(id -u)" = 15008
test "$(id -g)" = 15008
test "$(id -G)" = 15008
phase=$1
case "$phase" in
  no-local-seat|m14-pam|device-hidden-control) ;;
  normal-seat|softpipe-control|desktop)
    test -n "${XDG_SESSION_ID:-}"
    # Let the stock active-VT/udev ACL policy converge, never set any ACL.
    for i in $(seq 1 43); do
      active=$(loginctl show-session "$XDG_SESSION_ID" -p Active --value)
      if [ "$active" = yes ] && [ -r /dev/udmabuf ] && [ -w /dev/udmabuf ]; then break; fi
      sleep 1
    done ;;
  *) exit 64 ;;
esac
shift
exec "$(cat "$R/python-path")/bin/python3" -IB "$B/egl_probe.py" --phase "$phase" "$@" \
  --mesa "$(cat "$R/mesa-path")" \
  --glvnd /nix/store/4zhp3vbzmc9bynxcyw3hmrz1mwcrl66y-libglvnd-1.7.0 \
  --gbm /nix/store/lcwpl06yv31ikiwlvmbhshawn0qcqyrr-mesa-libgbm-26.1.3 \
  --drm /nix/store/nprp3hljs3avnvlk0x8zwvcaqkkwfylz-libdrm-2.4.134
