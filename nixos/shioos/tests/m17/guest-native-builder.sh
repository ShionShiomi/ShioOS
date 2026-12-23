#!/bin/sh
# Official generic NixOS ARM64 live builder, not the final M17 boot test.
# The two host store channels are strictly read-only; results go solely to
# the newly created writable ext4 transport file for this builder.
set -eu
PATH=/run/current-system/sw/bin:/bin
LC_ALL=C
export PATH LC_ALL
R=/run/m17-native-builder
CFG=/mnt/shio-build
stage=guards
o=
trap 'r=$?; printf "M17_NATIVE_BUILD_STAGE=%s\nM17_NATIVE_BUILD_RETURN=%s\n" "$stage" "$r";
      if [ -n "$o" ]; then cp "$R/local.log" "$o/build-detail.log" 2>/dev/null || :; sync; fi' EXIT
test "$(id -u)" = 0 && test "$(uname -m)" = aarch64 && test "$(uname -r)" = 6.18.68
test "$(systemd-detect-virt --vm)" = qemu && test "$(cat /proc/1/comm)" = systemd
test "$(ls /sys/class/net)" = lo && test ! -e /etc/initrd-release
test "$(findmnt -nr -o LABEL,FSTYPE --target "$CFG")" = "SHIO-M17-BUILD ext4"
case ",$(findmnt -nr -o OPTIONS --target "$CFG")," in *,ro,*) ;; *) exit 65;; esac
(cd "$CFG"; sha256sum -c --quiet SHA256SUMS)
jobs=$(cat "$CFG/build-jobs")
case "$jobs" in 2|3|4|5|6) ;; *) exit 64;; esac
drv=$(cat "$CFG/system.drv-path")
printf '%s\n' "$drv" | grep -Eq '^/nix/store/[a-z0-9]{32}-nixos-system-ylp-w00-[a-zA-Z0-9._+-]+\.drv$'
# Never mount an arbitrary drive, physical hardware, or the actual B root.
install -d -m0755 "$R"
for i in live frozen warm upper work joined output; do install -d -m0755 "$R/$i"; done
mount -t ext4 -o rw,nodev,nosuid,noexec LABEL=M17-NAR-OUT "$R/output"
test "$(findmnt -nr -o LABEL,FSTYPE --target "$R/output")" = "M17-NAR-OUT ext4"
test "$(findmnt -nr -o MAJ:MIN --target "$R/output")" = "$(cat /sys/class/block/vdc/dev)"
o="$R/output"
: >"$R/local.log"
stage=read-only-store-transport
modprobe 9pnet_virtio
modprobe 9p
# Linux v9fs cache=loose is appropriate only for these quiescent,
# single-reader immutable host trees; never used for a writable share.
mount -t 9p -o trans=virtio,version=9p2000.L,cache=loose,ro,nodev,nosuid frozen "$R/frozen"
mount -t 9p -o trans=virtio,version=9p2000.L,cache=loose,ro,nodev,nosuid warmed "$R/warm"
for tag in frozen warm; do
 case ",$(findmnt -nr -o OPTIONS --target "$R/$tag")," in *,ro,*) ;; *) exit 65;; esac
done
printf 'M17_NATIVE_TRANSPORT=both-inputs-readonly\n'
stage=overlay
mount --bind /nix/store "$R/live"
mount -t overlay overlay -o "lowerdir=$R/warm:$R/frozen:$R/live,upperdir=$R/upper,workdir=$R/work,index=off" "$R/joined"
mount --bind "$R/joined" /nix/store
test -r "$drv"
printf 'M17_NATIVE_TRANSPORT=locally-overlaid-store\n'
export NIX_REMOTE=local
stage=database
# SQLite's supported backup of the identical quiesced private Nix registry.
# NIX_STATE_DIR is scoped to this throwaway generic builder only.
if [ -f "$CFG/db.sqlite" ] && [ -r "$CFG/schema" ]; then
    export NIX_STATE_DIR="$R/private-nix-state"
    install -d -m0700 "$NIX_STATE_DIR/db"
    install -m0600 "$CFG/db.sqlite" "$NIX_STATE_DIR/db/db.sqlite"
    install -m0600 "$CFG/schema" "$NIX_STATE_DIR/db/schema"
    nix-store --check-validity "$drv" >>"$R/local.log" 2>&1
    nix-store --verify-path "$drv" >>"$R/local.log" 2>&1
    printf 'M17_NATIVE_DATABASE=checked-private-backup\n'
else
    nix-store --load-db <"$CFG/host-registration" >>"$R/local.log" 2>&1
fi
stage=arm64-nix-build
printf 'M17_NATIVE_NIX_STARTED=1\n'
mkfifo "$R/builder-stderr"
tee -a "$R/local.log" <"$R/builder-stderr" >&2 &
record=$!
rc=0
nix-store --realise "$drv" --keep-going --option sandbox false --option substituters "" \
    --option trusted-substituters "" --option build-users-group "" --option max-jobs "$jobs" --option cores 1 \
    >"$R/generation" 2>"$R/builder-stderr" || rc=$?
wait "$record"
test "$rc" = 0
printf 'M17_NATIVE_NIX_REALIZED=1\n'
top=$(cat "$R/generation")
printf '%s\n' "$top" | grep -Eq '^/nix/store/[a-z0-9]{32}-nixos-system-ylp-w00-[a-zA-Z0-9._+-]+$'
test -x "$top/init"
stage=export
printf '%s\n' "$top" >"$o/generation"
nix-store --query --requisites "$top" >"$R/closure"
test "$(wc -l <"$R/closure")" -le 4000
: >"$R/new"
if grep -Eqv '^/nix/store/[a-z0-9]{32}-[a-zA-Z0-9._+-]+$' "$R/closure"; then exit 65; fi
while IFS= read -r item; do
    name=${item##*/}
    if [ ! -e "$R/frozen/$name" ] && [ ! -L "$R/frozen/$name" ] &&
       [ ! -e "$R/warm/$name" ] && [ ! -L "$R/warm/$name" ]; then
        printf '%s\n' "$item" >>"$R/new"
    fi
done <"$R/closure"
grep -Fxq "$top" "$R/new"
xargs nix-store --export <"$R/new" >"$o/generated-store.export"
test -s "$o/generated-store.export"
cp "$R/new" "$o/generated-paths"
(cd "$o"; sha256sum generation generated-store.export generated-paths >READY.SHA256)
printf 'M17_NATIVE_OUTPUT_READY=%s\n' "$(wc -l <"$R/new")"
stage=complete
