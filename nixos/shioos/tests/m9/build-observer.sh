#!/bin/sh
# Builds only the disposable M9 observer, not Denial, Flutter, or an image.
set -eu
[ "$#" = 3 ] || { echo "usage: build-observer.sh PINNED_HEADER INSTALLED_ENGINE OUTPUT" >&2; exit 2; }
for cmd in "${CC:-cc}" "${READELF:-readelf}" "${PATCHELF:-patchelf}"; do
  command -v "$cmd" >/dev/null || exit 2
done
header=$1; real=$2; out=$3
case "$real" in /nix/store/*/lib/denial/flutter/lib/libflutter_engine.so) ;; *) exit 2 ;; esac
case "$out" in /*) ;; *) exit 2 ;; esac
test "$(basename -- "$header")" = embedder.h
test -r "$header" && test -r "$real"
test ! -e "$out" && test ! -L "$out"
printf '%s  %s\n' d0e3ba3aa5ec4028eb8a82ca34ed07449ad20031a088fa03363daa12506adf6d "$header" | sha256sum -c -
"${READELF:-readelf}" -h "$real" | grep -E 'Machine:[[:space:]]+AArch64'
"${READELF:-readelf}" -n "$real" | grep -F 'Build ID: 7553de950aebc43300ac64bbf61ec1e54c0b2dc5'
d=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
t=$(mktemp -d)
trap 'rm -r -- "$t"' EXIT
"${CC:-cc}" -O2 -std=gnu11 -fPIC -fvisibility=hidden -Wall -Wextra -Werror \
  -I"$(dirname -- "$header")" -shared -Wl,-soname,libshio_m9_probe.so \
  -o "$t/observer.so" "$d/engine-observer.c" -Wl,--no-as-needed "$real" -Wl,--as-needed -ldl
"${PATCHELF:-patchelf}" --replace-needed libflutter_engine.so "$real" "$t/observer.so"
"${READELF:-readelf}" -d "$t/observer.so" | grep -F "$real"
python3 -IB - "$t/observer.so" "$out" <<'PY'
import os, shutil, sys
with open(sys.argv[1], "rb") as src, open(sys.argv[2], "xb") as dst:
    shutil.copyfileobj(src,dst)
    os.fchmod(dst.fileno(),0o444)
PY
sha256sum "$out"
