#!/bin/sh
set -eu
export PATH=/run/current-system/sw/bin:/bin LC_ALL=C
echo SHIO_M40_GUEST_BEGIN
uname -m
uname -r
cat /proc/1/comm
systemd-detect-virt --vm || true
readlink -f /run/current-system
test "$(uname -m)" = aarch64
test "$(cat /proc/1/comm)" = systemd
test "$(systemd-detect-virt --vm)" = qemu
test "$(cat /sys/class/block/vdb/ro)" = 1
test "$(ls /sys/class/net)" = lo
mkdir -p /boot
cp /mnt/m40/kernel.config "/boot/config-$(uname -r)"
g=/nix/store/kv7zvami754wva4ddszyy5p5dnzxa9jd-glibc-2.44-57/lib
c=/nix/store/fm9w5f5y98hsly0m0mvc621mly66a3bp-gcc-16.2.0-libgcc/lib
# Use unaltered upstream ARM64 programs and the actual M28 guest's glibc.
"$g/ld-linux-aarch64.so.1" --library-path "$g:$c" /mnt/m40/droidloomctl --version
echo SHIO_M40_DOCTOR_START
set +e
"$g/ld-linux-aarch64.so.1" --library-path "$g:$c" /mnt/m40/droidloom-doctor --format json
doctor=$?
set -e
echo "SHIO_M40_DOCTOR_EXIT=$doctor"
echo SHIO_M40_GPU_START
"$g/ld-linux-aarch64.so.1" --library-path "$g:$c" /mnt/m40/droidloom-package-helper gpu || true
echo SHIO_M40_GPU_END
echo SHIO_M40_BINDER_START
/nix/store/01kb7mraj8vbb2cyi8vg0l58swpxsk8m-python3-3.14.10/bin/python3 - <<'BINDER'
import os,fcntl,struct
for n in ("binder","hwbinder","vndbinder"):
    try:
        fd=os.open("/dev/"+n,os.O_RDWR|os.O_CLOEXEC)
        b=bytearray(4)
        fcntl.ioctl(fd,0xc0046209,b,True)
        print("BINDER_VERSION",n,struct.unpack("i",b)[0],flush=True)
        os.close(fd)
    except OSError as e:
        print("BINDER_ERROR",n,e.errno,flush=True)
BINDER
echo SHIO_M40_BINDER_END
echo SHIO_M40_ANDROID_IMAGES_START
if test -b /dev/vdc && test -b /dev/vdd; then
  test "$(cat /sys/class/block/vdc/ro)" = 1
  test "$(cat /sys/class/block/vdd/ro)" = 1
  mkdir -p /mnt/androidtest/system /mnt/androidtest/vendor
  # The official system image is read-only and unmodified. Try filesystem recognition.
  if mount -o ro,nosuid,nodev -t erofs /dev/vdc /mnt/androidtest/system || mount -o ro,noload,nosuid,nodev -t ext4 /dev/vdc /mnt/androidtest/system; then
    ls -l /mnt/androidtest/system/bin/toybox /mnt/androidtest/system/system/bin/toybox 2>/dev/null || true
    if mount -o ro,noload,nosuid,nodev -t ext4 /dev/vdd /mnt/androidtest/vendor || mount -o ro,nosuid,nodev -t erofs /dev/vdd /mnt/androidtest/vendor; then
      echo "ANDROID_PARTITIONS_MOUNTED_RO"
      # Android image layouts may either contain system/ at root or be a /system partition.
      # Do not start Android init or modify images; merely confirm layout.
      ls /mnt/androidtest/system | head -20
      ls /mnt/androidtest/vendor | head -20
      # The system EROFS contains Android's root. A tiny read-only chroot
      # executes only toybox, no init, zygote, app, network, or writable data.
      a=/mnt/androidtest/system
      mkdir -p /mnt/m40-runtime
      mount -t tmpfs -o size=256M,nosuid,nodev tmpfs /mnt/m40-runtime
      echo SHIO_M40_TOYBOX_START
      /nix/store/01kb7mraj8vbb2cyi8vg0l58swpxsk8m-python3-3.14.10/bin/python3 - "$a" <<'APEX' || true
from pathlib import Path
import sys,zipfile,io
p=Path(sys.argv[1])/"system/apex"
candidates=sorted(p.glob("com.android.runtime*.apex"))+sorted(p.glob("com.android.runtime*.capex"))
print("ANDROID_RUNTIME_APEX", [x.name for x in candidates],flush=True)
if len(candidates)!=1:sys.exit(1)
with zipfile.ZipFile(candidates[0]) as z:
    if "apex_payload.img" in z.namelist(): data=z.read("apex_payload.img")
    elif "original_apex" in z.namelist():
        with zipfile.ZipFile(io.BytesIO(z.read("original_apex"))) as y:data=y.read("apex_payload.img")
    else:sys.exit(2)
    if len(data)>150*1024*1024:sys.exit(3)
    Path("/mnt/m40-runtime/runtime.img").write_bytes(data)
APEX
      if test -s /mnt/m40-runtime/runtime.img; then
        mount -t tmpfs -o size=1M,nosuid,nodev tmpfs "$a/apex"
        mkdir -p "$a/apex/com.android.runtime"
        if mount -t ext4 -o loop,ro,noload,nosuid,nodev /mnt/m40-runtime/runtime.img "$a/apex/com.android.runtime"; then
          set +e
          LD_LIBRARY_PATH=/apex/com.android.runtime/lib64/bionic:/system/lib64 chroot --userspec 1000:1000 "$a" /system/bin/toybox --version
          toy=$?
          set -e
          echo "SHIO_M40_TOYBOX_EXIT=$toy"
          umount "$a/apex/com.android.runtime"
        fi
        umount "$a/apex"
      fi
      echo SHIO_M40_TOYBOX_END
      umount /mnt/m40-runtime
      umount /mnt/androidtest/vendor
    fi
    umount /mnt/androidtest/system
  fi
fi
echo SHIO_M40_ANDROID_IMAGES_END
echo SHIO_M40_GUEST_COMPLETE
