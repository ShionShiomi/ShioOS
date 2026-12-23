#!/bin/sh
# Offline build harness for the pinned generic NixOS ARM64 VM. Never run it
# against an existing Linux installation, an Android device or a board disk.
set -eu
PATH=/run/current-system/sw/bin:/bin
LC_ALL=C
export PATH LC_ALL
R=/run/shio-m19-build
CFG=/mnt/shio-m19-config
P="$R/persistent"
active=0
phase=guard
ticker=
mark() {
    phase=$1
    printf 'M19_PHASE=%s\n' "$phase"
    if [ "$active" = 1 ]; then
        printf '%s\n' "$phase" >"$P/progress.new"
        mv -f "$P/progress.new" "$P/progress"
        sync -f "$P"
    fi
}
finish() {
    r=$?
    trap - EXIT
    if [ -n "$ticker" ]; then kill "$ticker" 2>/dev/null || :; wait "$ticker" 2>/dev/null || :; fi
    if [ "$active" = 1 ]; then
        printf '%s:%s\n' "$phase" "$r" >"$P/exit.new"
        mv -f "$P/exit.new" "$P/exit"
        sync -f "$P"
    fi
    printf 'M19_RETURN=%s\n' "$r"
    exit "$r"
}
trap finish EXIT

test "$(id -u)" = 0 && test "$(uname -m)" = aarch64 && test "$(uname -r)" = 6.18.68
test "$(systemd-detect-virt --vm)" = qemu && test "$(cat /proc/1/comm)" = systemd
test ! -e /etc/initrd-release && test "$(ls /sys/class/net)" = lo
test "$(findmnt -nr -o MAJ:MIN,FSTYPE,LABEL --target "$CFG")" = "$(cat /sys/class/block/vdb/dev) ext4 SHIO-M19-CONFIG"
case ",$(findmnt -nr -o OPTIONS --target "$CFG")," in *,ro,*) ;; *) exit 65;; esac
(cd "$CFG"; sha256sum -c --quiet SHA256SUMS)
drv=$(cat "$CFG/system.drv-path")
top_expected=$(cat "$CFG/system.out-path")
jobs=$(cat "$CFG/build-jobs")
case "$jobs" in 2|3|4|5|6|7) ;; *) exit 64;; esac
printf '%s\n' "$drv" | grep -Eq '^/nix/store/[a-z0-9]{32}-nixos-system-ylp-w00-[a-zA-Z0-9._+-]+\.drv$'
printf '%s\n' "$top_expected" | grep -Eq '^/nix/store/[a-z0-9]{32}-nixos-system-ylp-w00-[a-zA-Z0-9._+-]+$'
test "$(cat /sys/class/block/vdb/ro)" = 1
test "$(cat /sys/class/block/vdc/ro)" = 0
test "$(cat /sys/class/block/vdd/ro)" = 1
test "$(cat /sys/class/block/vde/ro)" = 1
mkdir -m 0755 "$R"
for n in persistent frozen warm live joined; do mkdir -m 0755 "$R/$n"; done

mark verified-stock-runtime
# These fixed virtual drives are never taken from arbitrary device arguments.
# The writable drive is only the new, dedicated build volume supplied by the
# runner. Stock Linux/EFI inputs and both Nix lower layers are immutable.
mount -t ext4 -o rw,nosuid,nodev LABEL=SHIO-M19-PERSIST "$P"
test "$(findmnt -nr -o MAJ:MIN,FSTYPE,LABEL --target "$P")" = "$(cat /sys/class/block/vdc/dev) ext4 SHIO-M19-PERSIST"
case ",$(findmnt -nr -o OPTIONS --target "$P")," in *,rw,*) ;; *) exit 65;; esac
if [ -e "$P/input-lock.json" ]; then
    test -f "$P/input-lock.json" && test ! -L "$P/input-lock.json"
    cmp "$P/input-lock.json" "$CFG/input-lock.json"
    test -f "$P/nix-state/db/db.sqlite" && test -f "$P/nix-state/db/schema"
    test -d "$P/upper" && test -d "$P/work"
    printf 'M19_STATE=matching-persistent-resume\n'
else
    # A fresh disk is permitted only if it contains no outside files.
    test "$(ls -A "$P")" = lost+found
    install -d -m 0700 "$P/upper" "$P/work" "$P/nix-state" "$P/nix-state/db"
    install -d -m 0755 "$P/result"
    install -m 0600 "$CFG/db.sqlite" "$P/nix-state/db/db.sqlite"
    install -m 0600 "$CFG/schema" "$P/nix-state/db/schema"
    install -m 0444 "$CFG/input-lock.json" "$P/input-lock.new"
    mv "$P/input-lock.new" "$P/input-lock.json"
    sync -f "$P"
    printf 'M19_STATE=initialized-private-ext4\n'
fi
active=1
mark durable-data-volume-matched

modprobe squashfs
mount -t squashfs -o ro,nosuid,nodev /dev/vdd "$R/frozen"
mount -t squashfs -o ro,nosuid,nodev /dev/vde "$R/warm"
for n in frozen warm; do
    test "$(findmnt -nr -o FSTYPE --target "$R/$n")" = squashfs
    case ",$(findmnt -nr -o OPTIONS --target "$R/$n")," in *,ro,*) ;; *) exit 65;; esac
done
printf 'M19_LOWER=readonly-squashfs-block\n'
mount --bind /nix/store "$R/live"
mount -t overlay overlay -o "lowerdir=$R/warm:$R/frozen:$R/live,upperdir=$P/upper,workdir=$P/work,index=off" "$R/joined"
mount --bind "$R/joined" /nix/store
test -r "$drv"
test "$(sha256sum "$drv" | cut -d' ' -f1)" = "$(cat "$CFG/system.drv-sha256")"
export NIX_REMOTE=local
NIX_STATE_DIR="$P/nix-state"; export NIX_STATE_DIR
mark checking-persistent-registry
nix-store --check-validity "$drv"
nix-store --verify-path "$drv"
printf 'M19_REGISTRY=checked-exact-native-derivation\n'
# Always give the journal a chance to retain fully registered Nix outputs,
# even if the host harness later reaches its explicit timeout.
while sleep 35; do sync -f "$P"; done &
ticker=$!
mark native-realisation
mkfifo "$R/native-stderr"
tee -a "$P/native-build.log" <"$R/native-stderr" >&2 &
rec=$!
nr=0
nix-store --realise "$drv" --keep-going --option sandbox false --option substituters "" \
  --option trusted-substituters "" --option build-users-group "" --option max-jobs "$jobs" --option cores 1 \
  >"$R/generation" 2>"$R/native-stderr" || nr=$?
wait "$rec"
test "$nr" = 0
top=$(cat "$R/generation")
test "$top" = "$top_expected" && test -x "$top/init" && test -r "$top/etc/os-release"
nix-store --verify-path "$top"
printf '%s\n' "$top" >"$P/native-generation.new"
mv "$P/native-generation.new" "$P/native-generation"
mark native-generation-verified

nix-store --query --requisites "$top" >"$R/closure"
test "$(wc -l <"$R/closure")" -le 4000
if grep -Eqv '^/nix/store/[a-z0-9]{32}-[a-zA-Z0-9._+-]+$' "$R/closure"; then exit 65; fi
: >"$R/new"
while IFS= read -r p; do
    n=${p##*/}
    if [ ! -e "$R/warm/$n" ] && [ ! -L "$R/warm/$n" ] &&
       [ ! -e "$R/frozen/$n" ] && [ ! -L "$R/frozen/$n" ]; then
        printf '%s\n' "$p" >>"$R/new"
    fi
done <"$R/closure"
grep -Fxq "$top" "$R/new"
mark durable-result-export
D="$P/result"
# A persisted completed result is never overwritten. The host should use its
# checksummed result instead of booting with the same completed volume again.
test ! -e "$D/READY.SHA256"
: >"$R/exported"
xargs -r nix-store --export <"$R/new" >"$D/generated-store.export.new"
test -s "$D/generated-store.export.new"
mv -f "$D/generated-store.export.new" "$D/generated-store.export"
cp "$R/new" "$D/generated-paths"
cp "$R/generation" "$D/generation"
(cd "$D"; sha256sum generation generated-store.export generated-paths >READY.new; mv READY.new READY.SHA256)
printf 'M19_RESULT_PATHS=%s\n' "$(wc -l <"$R/new")"
mark complete
