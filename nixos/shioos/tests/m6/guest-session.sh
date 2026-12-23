#!/bin/sh
# Executed by systemd/PAM as the dedicated unprivileged QEMU-only user.
set -eu
phase=login
v=
sampler=
live=
cleanup() {
    rc=$?
    printf 'M6_SESSION_END phase=%s rc=%s\n' "$phase" "$rc"
    if [ -n "$live" ] && [ "$rc" != 0 ]; then
        log="$XDG_RUNTIME_DIR/shio-m6-denial.log"
        "$py" -IB "$B/render_stats.py" "$log" || :
        "$py" -IB "$B/m10_live.py" --exit-flags "$log" || :
    fi
    if [ -n "$live" ]; then
        kill -TERM "$live" 2>/dev/null || :
        wait "$live" 2>/dev/null || :
    fi
    if [ -n "$sampler" ]; then
        kill -TERM "$sampler" 2>/dev/null || :
        wait "$sampler" 2>/dev/null || :
    fi
    if [ -n "$v" ]; then
        kill -TERM "$v" 2>/dev/null || :
        wait "$v" 2>/dev/null || :
    fi
}
trap cleanup EXIT
trap 'printf "M6_SESSION_SIGNAL=HUP\n"; exit 60' HUP
printf 'M6_SESSION_STAGE=started\n'
R=/run/shio-m6
B=/mnt/shio-m6
launcher=$(cat "$R/launcher")
py=$(cat "$R/python")
export PATH="/run/current-system/sw/bin:${launcher%/*}"
export DENIAL_DISPLAY_WAIT=70 DENIAL_NO_VULKAN=1 DENIAL_RUST_LOG=warn,deniald=info,smithay=warn
export DENIAL_RENDER_AUDIT=1 DENIAL_OUTPUT_FRAME_TRACE=1
test "$(id -u)" = 15008
test "$(id -g)" = 15008
test "${XDG_RUNTIME_DIR:-}" = /run/user/15008
test -n "${XDG_SESSION_ID:-}"
# Verify the production launcher chooses the seat; no inherited test defaults.
unset LIBSEAT_BACKEND SEATD_SOCK WAYLAND_DISPLAY DISPLAY
phase=user-manager
for _ in $(seq 1 12); do
    [ ! -S "$XDG_RUNTIME_DIR/bus" ] || break
    sleep 1
done
[ -S "$XDG_RUNTIME_DIR/bus" ] || { printf 'No user session bus\n' >&2; exit 33; }
phase=preflight
printf 'M6_SESSION_STAGE=preflight\n'
"$launcher" --check >"$XDG_RUNTIME_DIR/shio-m6-check.log" 2>&1 || {
    touch "$XDG_RUNTIME_DIR/shio-m6-failed"
    tail -20 "$XDG_RUNTIME_DIR/shio-m6-check.log"
    exit 34
}
route=$(cat "$B/render-route")
case "$route" in
    software-default) set -- --software-rendering ;;
    software-trace) export SHIO_M8_TRACE=1; set -- --software-rendering ;;
    software-m9|software-m10|software-m10-softpipe|software-m11)
        # The documented bundle override points to a private disposable
        # directory. Application and assets, and the engine dependency,
        # are the unchanged installed release artifacts.
        original=${launcher%/bin/denial-session}/lib/denial/flutter
        bundle="$XDG_RUNTIME_DIR/shio-m9-bundle"
        mkdir -m0700 "$bundle" "$bundle/lib"
        ln -s "$original/data" "$bundle/data"
        ln -s "$original/lib/libapp.so" "$bundle/lib/libapp.so"
        ln -s "$original/.denial-ui-source.json" "$bundle/.denial-ui-source.json"
        ln -s "$B/engine-observer.so" "$bundle/lib/libflutter_engine.so"
        export DENIAL_FLUTTER_BUNDLE="$bundle"
        export SHIO_M9_REAL_ENGINE="$original/lib/libflutter_engine.so" SHIO_M9_GL_HOOKS=1
        if [ "$route" != software-m9 ]; then
            export SHIO_M10=1
            if grep -Fqw shio_m10_profile=1 /proc/cmdline; then export SHIO_M10_PROFILE=1; fi
        fi
        if [ "$route" = software-m10-softpipe ]; then
            # Test-only A/B switch; never made a shipped default.
            export GALLIUM_DRIVER=softpipe SHIO_M10_CONTEXT_CHECK=1
        fi
        set -- --software-rendering ;;
    software-locked) set -- --software-rendering --start-locked ;;
    software-single) export LP_NUM_THREADS=1; set -- --software-rendering ;;
    software-offscreen) set -- --software-rendering --flutter-offscreen-blit ;;
    *) exit 32 ;;
esac
printf 'M6_SESSION_RENDER_ROUTE=%s\n' "$route"
umask 077
touch "$XDG_RUNTIME_DIR/shio-m6-denial.log"
"$launcher" "$@" >"$XDG_RUNTIME_DIR/shio-m6-denial.log" 2>&1 &
v=$!
case "$route" in
    software-m10|software-m10-softpipe|software-m11)
        perf=0; debugger=0
        if command -v perf >/dev/null; then perf=1; fi
        if command -v gdb >/dev/null; then debugger=1; fi
        printf 'M10_DEBUG_TOOLS=perf:%s,gdb:%s\n' "$perf" "$debugger"
        optional=
        if [ "${SHIO_M10_PROFILE:-}" = 1 ]; then optional=profile; fi
        "$py" -IB "$B/m10_live.py" "$XDG_RUNTIME_DIR/shio-m6-denial.log" "$v" "${launcher%/denial-session}/deniald" "$optional" &
        live=$! ;;
esac
case "$route" in
  software-m9|software-m10|software-m10-softpipe|software-m11)
    # Keep bounded observations from the same unprivileged session even
    # when the later desktop/MCP or shutdown gate cannot finish.
    (
        samples=7
        if [ "$route" != software-m9 ]; then samples=11; fi
        for sample in $(seq 1 "$samples"); do
            sleep 20
            kill -0 "$v" 2>/dev/null || exit 0
            "$py" -IB "$B/render_stats.py" "$XDG_RUNTIME_DIR/shio-m6-denial.log" || :
        done
    ) &
    sampler=$! ;;
esac
phase=denial-mcp
printf 'M6_SESSION_STAGE=denial-mcp\n'
"$py" -IB "$B/guest-probe.py" >"$XDG_RUNTIME_DIR/shio-m6-probe.log" 2>&1 || {
    touch "$XDG_RUNTIME_DIR/shio-m6-failed"
    tail -14 "$XDG_RUNTIME_DIR/shio-m6-probe.log"
    exit 35
}
phase=running
wait "$v"
