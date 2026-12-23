#!/system/bin/sh
# SPDX-License-Identifier: MIT
# Paste the whole (...) block into an *existing*, ordinary Android shell.
# No adb client; no file writes, service start, mode change, or device identifier.
(
set +x; set +v
LC_ALL=C; export LC_ALL
command -v printf >/dev/null 2>&1 || { echo 'Missing standard printf.' >&2; exit 2; }
command -v getprop >/dev/null 2>&1 || { printf '%s\n' 'Not an Android property shell.' >&2; exit 2; }
command -v grep >/dev/null 2>&1 || { printf '%s\n' 'Missing standard grep.' >&2; exit 2; }
# Private/unrecognized strings never appear on stdout/stderr. Reject multi-line
# values before using grep (whose ^/$ match individual lines).
one() { case "$1" in *[!A-Za-z0-9.\(\)+_-]*|'') return 1;; esac; [ "${#1}" -le 160 ]; }
filtered() {
    if one "$1" && printf '%s\n' "$1" | grep -Eq "$2"; then printf '%s' "$1"; else printf 'unknown'; fi
}
prop() { getprop "$1" 2>/dev/null || :; }
field() { printf '%s=%s\n' "$1" "$2"; }
api=$(prop ro.build.version.sdk)
api=$(filtered "$api" '^[1-9][0-9]{0,2}$')
[ "$api" != unknown ] || { printf '%s\n' 'No Android API level; no capture.' >&2; exit 2; }
model=$(prop ro.product.model)
case "$model" in YLP-W00) model=YLP-W00;; '') model=unknown;; *) model=other;; esac
maker=$(prop ro.product.manufacturer)
case "$maker" in [Hh][Oo][Nn][Oo][Rr]) maker=HONOR;; '') maker=unknown;; *) maker=other;; esac
android=$(filtered "$(prop ro.build.version.release)" '^[1-9][0-9]?([.][0-9]{1,2}){0,2}$')
build=$(filtered "$(prop ro.build.display.id)" '^[0-9]{1,2}([.][0-9]{1,4}){3}([(]SP[0-9]{1,3}C[0-9]{1,4}E[0-9]{1,4}R[0-9]{1,4}P[0-9]{1,4}H[0-9]{1,4}[)])?$')
patch=$(filtered "$(prop ro.build.version.security_patch)" '^(19|20)[0-9]{2}-(0[1-9]|1[0-2])-(0[1-9]|[12][0-9]|3[01])$')
raw=$(uname -r 2>/dev/null) || raw=
kernel=unknown
if one "$raw"; then
    base=${raw%%[-+]*}
    kernel=$(filtered "$base" '^[0-9]{1,3}[.][0-9]{1,3}[.][0-9]{1,4}$')
    case "$raw" in "$base"-android*)
        rest=${raw#"$base"-}; a=${rest%%[-+]*}; rest=${rest#"$a"-}; b=${rest%%[-+]*}
        ab=$(filtered "$a-$b" '^android[0-9]{1,2}-[0-9]{1,3}$')
        if [ "$kernel" != unknown ] && [ "$ab" != unknown ]; then kernel=$kernel-$ab; fi
    esac
fi
mode=$(prop ro.bootmode)
case "$mode" in normal|recovery|charger) :;; *) mode=unknown;; esac
usb=$(prop sys.usb.state); adb=unknown
[ "${#usb}" -le 128 ] || usb=
case "$usb" in ''|,*|*,|*,,*|none,*|*,none|*,none,*|*[!a-z0-9_,]*) :;; *)
    case ",$usb," in *,adb,*) adb=listed;; *)
       if printf '%s\n' "$usb" | grep -Eq '^(none|mtp|ptp|rndis|midi|ncm|accessory|audio_source|uvc)(,(none|mtp|ptp|rndis|midi|ncm|accessory|audio_source|uvc))*$'; then adb=not-listed; fi;;
    esac;;
esac
field schema shioos.android-public.v1
field model "$model"; field manufacturer "$maker"; field android_release "$android"
field api_level "$api"; field display_build "$build"; field security_patch "$patch"
field kernel_short "$kernel"; field android_mode_hint "$mode"; field usb_adb_function "$adb"
field end ok
)
