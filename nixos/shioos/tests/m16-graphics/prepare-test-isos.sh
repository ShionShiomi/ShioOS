#!/bin/sh
# Generate only disposable QEMU fixture inputs, not a tablet image.
set -eu
[ "$#" = 5 ] || {
  printf '%s\n' "usage: prepare-test-isos.sh probe|desktop OUT XORRISO /nix/store/denial /nix/store/shioctl" >&2
  exit 2
}
mode=$1; out=$2; xorriso=$3; denial=$4; mcp=$5
case "$mode" in probe|desktop) ;; *) exit 2 ;; esac
case "$out" in /*) ;; *) exit 2;; esac
B=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
umask 077
mkdir -m700 "$out"
mkdir -m755 "$out/qa"
for entry in egl_probe.py guest-matrix.sh guest-probe-session.sh; do
  case "$entry" in *.sh) perm=0555;; *) perm=0444;; esac
  install -m"$perm" "$B/$entry" "$out/qa/"
done
if [ "$mode" = desktop ]; then
  for entry in desktop-bootstrap.sh desktop-session.sh desktop_check.py fixed_wayland.py fixed_render_stats.py; do
    case "$entry" in *.sh) perm=0555;; *) perm=0444;; esac
    install -m"$perm" "$B/$entry" "$out/qa/"
  done
  printf '%s\n%s\n' "$denial" "$mcp" | grep -Ex '/nix/store/[a-z0-9]{32}-shio-(denial|mcp).*|/nix/store/[a-z0-9]{32}-shioctl-0\.2\.0' >/dev/null
  test -x "$denial/bin/denial-session" && test -x "$mcp/bin/shioctl"
  printf '%s  %s\n' f188a9d98a28c6cca012b568c8266c123ca1d5e986053edd8583d030439c683e "$denial/bin/deniald" \
    5722e4938124ba57e65f71122d6ac9f4469c5616dcc0ecc9b649f4177435e559 "$denial/lib/denial/flutter/lib/libflutter_engine.so" | sha256sum -c --quiet -
  mkdir "$out/release"
  printf '%s\n' "$denial" >"$out/release/desktop-package"
  printf '%s\n' "$mcp" >"$out/release/mcp-package"
  # These are input paths for the already isolated ordinary test, not a
  # private user file. The top-level scratch directory stays 0700.
  chmod 0444 "$out/release/desktop-package" "$out/release/mcp-package"
  (cd "$out/release"; sha256sum desktop-package mcp-package > SHA256SUMS)
  chmod 0444 "$out/release/SHA256SUMS"
  "$xorriso" -as mkisofs -quiet -V SHIO-M15-RELEASE -R -J -graft-points -o "$out/release.iso" \
    "desktop-package=$out/release/desktop-package" \
    "mcp-package=$out/release/mcp-package" \
    "SHA256SUMS=$out/release/SHA256SUMS" \
    "/store/${denial##*/}=$denial" \
    "/store/${mcp##*/}=$mcp"
  chmod 0444 "$out/release.iso"
fi
(cd "$out/qa"; sha256sum * > SHA256SUMS)
chmod 0444 "$out/qa/SHA256SUMS"
"$xorriso" -as mkisofs -quiet -V SHIO-M15-QA -R -J -o "$out/qa.iso" "$out/qa"
chmod 0444 "$out/qa.iso"
"$xorriso" -indev "$out/qa.iso" -lsdl / /guest-probe-session.sh 2>/dev/null | grep -q '^drwxr-xr-x'
printf 'Prepared %s QA sidecar: %s\n' "$mode" "$out/qa.iso"
