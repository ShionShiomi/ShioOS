# M49: complete offline install candidate
Combines the matching M48 boot component, M45 recovery volume, and M41
sparse M28 NixOS root. No device access and no flash script. The public
source checks exact prior artifacts; all owner-bound binary images remain
in the private release. This is not a validated on-device installation.

```
python3 assemble.py --boot /private/M48/boot.img \
  --recovery /private/M45/recovery_a.img --userdata /private/M41/userdata.img \
  --init-script ../m41/init --copyright /private/M41/BUSYBOX-COPYRIGHT \
  --debugfs /usr/sbin/debugfs --e2fsck /usr/sbin/e2fsck \
  --avbtool /path/to/pinned/avbtool.py --out /private/M49.zip
```
Requires Python 3, AOSP avbtool, e2fsprogs. The temporary expanded root
requires up to 2.49 GiB; the archive is read back against the three fixed
hashes. The archive includes the user-facing safety/partition mapping and
checksums. Original component licensing is unchanged; new packaging MIT.
