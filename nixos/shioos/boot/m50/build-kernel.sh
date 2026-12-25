#!/usr/bin/env bash
set -euo pipefail
base=$(cd "$(dirname "$0")/.." && pwd)
tool="$base/m44-uboot/toolchain/root"
export PATH="$tool/usr/bin:$PATH" LD_LIBRARY_PATH="$tool/usr/lib/x86_64-linux-gnu${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}" BISON_PKGDATADIR="$tool/usr/share/bison" M4="$tool/usr/bin/m4"
export LANG=C.UTF-8 LC_ALL=C.UTF-8 KBUILD_BUILD_USER=shio KBUILD_BUILD_HOST=ylp KBUILD_BUILD_VERSION=1 KBUILD_BUILD_TIMESTAMP='2026-12-25 12:46:36 UTC'
src=/tmp/m50-linux; out=/tmp/m50-output
cp /tmp/m50-upstream/kernel/preview.config "$out/.config"
# Exact public DT composer is in U-Boot, not in the Linux entry.
"$src/scripts/config" --file "$out/.config" -e IKCONFIG -e IKCONFIG_PROC -e RD_GZIP
args=(-C "$src" O="$out" ARCH=arm64 CROSS_COMPILE="$tool/usr/bin/aarch64-linux-gnu-" HOSTCC=gcc LOCALVERSION= -j9)
make "${args[@]}" olddefconfig
for sym in EFI_PARTITION SCSI_UFSHCD SCSI_UFS_QCOM PHY_QCOM_QMP_UFS BLK_DEV_SD EXT4_FS DEVTMPFS RD_GZIP DRM_MSM_YLP_DAILYUSE DRM_MSM_YLP_FIRST_SCANOUT USB_CONFIGFS_NCM VIDEO_QCOM_IRIS; do grep -qx "CONFIG_$sym=y" "$out/.config"; done
make "${args[@]}" Image modules qcom/kaanapali-honor-ylp-w00.dtb
make "${args[@]}" INSTALL_MOD_PATH=/tmp/m50-modules INSTALL_MOD_STRIP=1 modules_install
