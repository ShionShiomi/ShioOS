#!/usr/bin/env bash
set -euo pipefail
base=$(cd "$(dirname "$0")/.." && pwd); work="$base/m50-work"
tool="$base/m44-uboot/toolchain/root"; e2="$base/m40-work/extra/root"
export PATH="$tool/usr/bin:$e2/usr/sbin:$PATH" LD_LIBRARY_PATH="$tool/usr/lib/x86_64-linux-gnu:$e2/usr/lib/x86_64-linux-gnu"
export LC_ALL=C TZ=UTC
cd "$work"
out=/tmp/m50-output; modules=/tmp/m50-modules
release=$(cat "$out/include/config/kernel.release")
test -s "$out/arch/arm64/boot/Image"
test -s "$out/arch/arm64/boot/dts/qcom/kaanapali-honor-ylp-w00.dtb"
test -d "$modules/lib/modules/$release"
"$e2/usr/sbin/depmod" -b "$modules" "$release"
mkdir -p volume-inputs
cp "$out/arch/arm64/boot/Image" volume-inputs/Image
cp "$out/arch/arm64/boot/dts/qcom/kaanapali-honor-ylp-w00.dtb" volume-inputs/board.dtb
cp "$out/.config" release/kernel.config
cp /tmp/m50-upstream/kernel/files.sha256 release/upstream-kernel-files.sha256
# Validate the exact compiled ARM64 image against the reader's image-size contract before packaging.
python - <<'PY'
import hashlib,pathlib,struct,gzip
b=pathlib.Path('volume-inputs/Image').read_bytes();off,size,flags=struct.unpack_from('<QQQ',b,8)
assert b[56:60]==b'ARMd' and off==0 and len(b)<=size<=32<<20 and flags==10,(len(b),size,flags)
st=b.index(b'IKCFG_ST')+8;en=b.index(b'IKCFG_ED',st);cfg=gzip.decompress(b[st:en])
assert b'CONFIG_SHIO_YLP_NATIVE_FDT=y' not in cfg
for s in ('SCSI_UFSHCD','SCSI_UFS_QCOM','PHY_QCOM_QMP_UFS','BLK_DEV_SD','EXT4_FS','EFI_PARTITION','DEVTMPFS','RD_GZIP','DRM_MSM_YLP_DAILYUSE','DRM_MSM_YLP_FIRST_SCANOUT','VIDEO_QCOM_IRIS','DRM_SIMPLEDRM'):
 assert ('CONFIG_'+s+'=y\n').encode() in cfg,s
print('latest kernel validated',len(b),size,hashlib.sha256(b).hexdigest())
PY
# These are disposable downloaded/build directories. Preserve the compiled inputs above
# and installed modules, then free scratch RAM for the new ext4 and sparse transport files.
rm -rf /tmp/m50-output /tmp/m50-linux
python src/prepare-root.py --root "$base/m40-work/shio-inputs/m28.ext4" --modules "$modules" --image volume-inputs/Image --dtb volume-inputs/board.dtb --raw /tmp/m50-root.ext4 --manifest release/kernel-manifest.json
python src/prepare-initramfs.py --template src/init-template --busybox inputs/busybox --modules "$modules" --manifest release/kernel-manifest.json --output volume-inputs/initramfs.cpio.gz
printf '%s\n' 'shio.install=ylp-single-v1 fstab=no systemd.gpt_auto=0 console=tty0 loglevel=7' >volume-inputs/cmdline
python src/volume.py --components volume-inputs volume-out
mv volume-out/recovery_a.img release/recovery_a.img
cp volume-out/manifest.json release/recovery-manifest.json
# Reuse the verified owner-specific recovery_a identifier from the existing private selection.
owner_guid=$(python - <<'PY'
from pathlib import Path
import uuid
d=Path('../m46-gpt/inputs/selection.bin').read_bytes();assert d[:8]==b'YLP181CG' and len(d)==188
print(uuid.UUID(bytes_le=d[12:28]))
PY
)
python src/selection-record.py --recovery-a-partuuid "$owner_guid" volume-out/manifest.json volume-inputs inputs/selection.bin
aarch64-linux-gnu-gcc -c -o build/entry.o src/entry.S
aarch64-linux-gnu-ld -static --build-id=none -T src/link.ld -o build/m50.elf build/entry.o build/firstlight.o
aarch64-linux-gnu-objcopy -O binary build/m50.elf build/Image
python src/test-gate.py
python src/test-parser.py
python src/pack.py "$base/m44-uboot/owner-input/stock-boot_a.img" build/Image "$base/m44-uboot/toolchain/avbtool.py" release/boot.img
python - <<'PY'
from pathlib import Path
import json,struct,hashlib,uuid
b=Path('release/boot.img').read_bytes();v=json.loads(Path('release/recovery-manifest.json').read_text());i=b[4096:4096+(2<<20)]
s=i[0x100:0x100+188]
assert s==Path('inputs/selection.bin').read_bytes() and i[0x1000:0x1000+Path('inputs/module.fragment').stat().st_size]==Path('inputs/module.fragment').read_bytes()
assert i[0x100000:0x100000+Path('inputs/control.fdt').stat().st_size]==Path('inputs/control.fdt').read_bytes()
for k,n in enumerate(('Image','board.dtb','initramfs.cpio.gz','cmdline')):
 d=(Path('volume-inputs')/n).read_bytes();assert len(d)==struct.unpack_from('<I',s,28+4*k)[0] and hashlib.sha256(d).digest()==s[44+32*k:76+32*k]
assert s[172:188]==uuid.UUID(v['fs_uuid']).bytes
print('boot/recovery exact selection and module/control bindings verified')
PY
python src/sparse.py /tmp/m50-root.ext4 /tmp/m50-userdata.img release/userdata-manifest.json
cp "$base/m41-work/out/BUSYBOX-COPYRIGHT" release/
python src/package.py release /tmp/m50-userdata.img
