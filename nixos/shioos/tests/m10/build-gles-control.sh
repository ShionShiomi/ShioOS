#!/bin/sh
# Use target (ARM64 when used in QEMU) EGL/GLES/GBM and standard Khronos headers.
set -eu
[ "$#" = 2 ] || { echo "usage: build-gles-control.sh INCLUDE OUTPUT" >&2; exit 2; }
: "${EGL_LIB:?}" "${GLES_LIB:?}" "${GBM_LIB:?}"
d=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
test ! -e "$2" && test ! -L "$2"
t=$(mktemp -d)
trap 'rm -r -- "$t"' EXIT
# Nix native compilers supply their own interpreter; define GL_INTERP only
# when cross-building against the target Nix userspace with a foreign toolchain.
runtime_egl=${GL_RUNTIME_EGL_DIR:-$(dirname -- "$EGL_LIB")}
runtime_gbm=${GL_RUNTIME_GBM_DIR:-$(dirname -- "$GBM_LIB")}
case "$runtime_egl:$runtime_gbm" in /*:/*) ;; *) exit 2 ;; esac
include=$1; output=$2
set -- -Wl,--as-needed
if [ -n "${GL_INTERP:-}" ]; then set -- "-Wl,--dynamic-linker=$GL_INTERP"; fi
"${CC:-cc}" -O2 -std=gnu11 -Wall -Wextra -Werror -I"$include" "$d/gles-control.c" \
  -Wl,--allow-shlib-undefined -Wl,-rpath,"$runtime_egl:$runtime_gbm" \
  "$@" -o "$t/gles-control" "$EGL_LIB" "$GLES_LIB" "$GBM_LIB"
python3 -IB - "$t/gles-control" "$output" <<'PY'
import os,shutil,sys
with open(sys.argv[1],"rb") as src,open(sys.argv[2],"xb") as dst:
    shutil.copyfileobj(src,dst)
    os.fchmod(dst.fileno(),0o555)
PY
