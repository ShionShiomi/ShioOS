#!/bin/sh
# Ordinary active PAM session. Probes its own graphics context, then starts the
# exact installed release entry without preloading code or changing fence logic.
set -eu
R=/run/shio-m15
B=/mnt/shio-m15
PATH=/run/current-system/sw/bin:/run/wrappers/bin:/bin
export PATH
test "$(id -u)" = 15008
test "$(id -G)" = 15008
test "${XDG_RUNTIME_DIR:-}" = /run/user/15008
test -n "${XDG_SESSION_ID:-}"
umask 077
unset LIBSEAT_BACKEND SEATD_SOCK WAYLAND_DISPLAY DISPLAY
export DENIAL_DISPLAY_WAIT=75 DENIAL_NO_VULKAN=1 DENIAL_RUST_LOG=warn,deniald=info,smithay=warn
export DENIAL_RENDER_AUDIT=1 DENIAL_OUTPUT_FRAME_TRACE=1 EGL_LOG_LEVEL=debug
"$B/guest-probe-session.sh" desktop --broker --node /dev/dri/card0 >"$R/capture/egl"
cat "$R/capture/egl"
py="$(cat "$R/python-path")/bin/python3"
if ! "$py" -IB "$B/desktop_check.py" --gate-egl 2>"$R/capture/gate-private.stderr"; then
  printf 'M15_DESKTOP_PHASE=prelaunch-gate-failed\n'
  tail -n 5 "$R/capture/gate-private.stderr" >&2
  exit 67
fi
printf 'M15_DESKTOP_PHASE=real-native-fence-gate-passed\n'
launcher=$(cat "$R/launcher")
"$launcher" --check >"$R/capture/denial-check-private.log" 2>&1 || {
  printf 'M15_DESKTOP_PHASE=installed-launcher-check-failed\n'
  tail -n 10 "$R/capture/denial-check-private.log" >&2
  exit 65
}
printf 'M15_DESKTOP_PHASE=original-launcher-executed\n'
"$launcher" --software-rendering >"$R/capture/denial-private.log" 2>&1 &
pid=$!
trap 'kill -TERM "$pid" 2>/dev/null || :; wait "$pid" 2>/dev/null || :' EXIT
"$py" -IB "$B/desktop_check.py"
