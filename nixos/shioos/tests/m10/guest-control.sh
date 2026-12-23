#!/bin/sh
# A separate ordinary user test. No compositor or primary KMS node.
set -eu
export PATH=/run/current-system/sw/bin:/bin
test "$(id -u)" = 15008
test "$(id -g)" = 15008
awk -F: '
  /^Cap(Eff|Prm|Bnd):/ {seen++; if ($2+0!=0 || $2 ~ /[^ 0\t]/) bad=1}
  /^NoNewPrivs:/ { nnp=$2+0 }
  END {exit(seen!=3 || bad || nnp!=1)}' /proc/self/status
B=/mnt/shio-m6
test -r /run/opengl-driver/share/glvnd/egl_vendor.d/50_mesa.json
export __EGL_VENDOR_LIBRARY_FILENAMES=/run/opengl-driver/share/glvnd/egl_vendor.d/50_mesa.json
export LIBGL_DRIVERS_PATH=/run/opengl-driver/lib/dri
export GBM_BACKENDS_PATH=/run/opengl-driver/lib/gbm
export LIBGL_ALWAYS_SOFTWARE=true
unset GALLIUM_DRIVER
printf 'M10_CONTROL_POLICY=uid15008-no-caps-measured\n'
read -r w h count mode type flags < "$B/control-profile"
for n in "$w" "$h" "$count" "$mode" "$type" "$flags"; do
    case "$n" in ""|*[!0-9]*) exit 2 ;; esac
done
gbm=0
# Match Denial's KMS software override only on the GBM control. Renderer and
# actual GL API are read back, not inferred from that environment variable.
MESA_LOADER_DRIVER_OVERRIDE=kms_swrast timeout 32s "$B/gles-control" gbm "$w" "$h" "$count" "$mode" "$type" "$flags" || gbm=$?
printf 'M10_CONTROL_EXIT=gbm:%s\n' "$gbm"
unset MESA_LOADER_DRIVER_OVERRIDE
surface=0
timeout 32s "$B/gles-control" surfaceless "$w" "$h" "$count" "$mode" "$type" "$flags" || surface=$?
printf 'M10_CONTROL_EXIT=surfaceless:%s\n' "$surface"
[ "$gbm" = 0 ] || [ "$surface" = 0 ]
