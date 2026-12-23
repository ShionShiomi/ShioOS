#!/bin/sh
# This whole real graphics entry runs as the ordinary logged-in test user.
set -eu
B=/mnt/shio-m17
R=/run/shio-m17
PATH=/run/current-system/sw/bin:/run/wrappers/bin:/bin
export PATH
test "$(id -u)" = 15008 && test "$(id -g)" = 15008
test "${XDG_RUNTIME_DIR:-}" = /run/user/15008
test -n "${XDG_SESSION_ID:-}"
unset LIBSEAT_BACKEND SEATD_SOCK WAYLAND_DISPLAY DISPLAY DENIAL_DRM_DEVICE DENIAL_RENDER_DEVICE
umask 077
py=$(cat "$R/python")
"$py" -IB "$B/board_guest.py" pre
# Do not guess from logind Active=yes alone. Wait for installed udev/logind's
# existing device permission to settle, then actually verify native export.
for i in $(seq 1 58); do
    active=$(loginctl show-session "$XDG_SESSION_ID" -p Active --value)
    [ "$active" != yes ] || [ ! -r /dev/udmabuf ] || [ ! -w /dev/udmabuf ] || break
    sleep 1
done
"$py" -IB "$B/egl_probe.py" --phase desktop --broker --node /dev/dri/card0 \
    --mesa /nix/store/ip88n6j721iv6v9hzis49xz1s4307z42-mesa-26.3.1 \
    --glvnd /nix/store/4zhp3vbzmc9bynxcyw3hmrz1mwcrl66y-libglvnd-1.7.0 \
    --gbm /nix/store/lcwpl06yv31ikiwlvmbhshawn0qcqyrr-mesa-libgbm-26.1.3 \
    --drm /nix/store/nprp3hljs3avnvlk0x8zwvcaqkkwfylz-libdrm-2.4.134 >"$R/capture/egl" || {
    cat "$R/capture/egl"
    printf 'M17_DESKTOP_PHASE=ordinary-egl-failed\n'
    exit 67
}
cat "$R/capture/egl"
if ! "$py" -IB "$B/desktop_check.py" --gate-egl; then
    printf 'M17_DESKTOP_PHASE=real-fence-gate-failed\n'
    exit 67
fi
printf 'M17_DESKTOP_PHASE=real-native-fence-gate-passed\n'
launcher=$(cat "$R/launcher")
export DENIAL_DISPLAY_WAIT=75 DENIAL_NO_VULKAN=1 DENIAL_RUST_LOG=warn,deniald=info,smithay=warn
export DENIAL_RENDER_AUDIT=1 DENIAL_OUTPUT_FRAME_TRACE=1 EGL_LOG_LEVEL=debug
"$launcher" --check >"$R/capture/denial-check-private.log" 2>&1 || {
    printf 'M17_DESKTOP_PHASE=installed-launcher-check-failed\n'
    tail -10 "$R/capture/denial-check-private.log" >&2
    exit 67
}
printf 'M17_DESKTOP_PHASE=original-launcher-executed\n'
"$launcher" --software-rendering >"$R/capture/denial-private.log" 2>&1 &
v=$!
trap 'kill -TERM "$v" 2>/dev/null || :; wait "$v" 2>/dev/null || :' EXIT
if ! "$py" -IB "$B/desktop_check.py"; then
    printf 'M17_DESKTOP_PHASE=live-desktop-verification-failed\n'
    "$py" -IB "$B/fixed_render_stats.py" "$R/capture/denial-private.log" || :
    exit 68
fi
kill -0 "$v" || exit 68
"$py" -IB "$B/board_guest.py" post
printf 'M17_DESKTOP_PHASE=modules-still-passive-after-desktop\n'
