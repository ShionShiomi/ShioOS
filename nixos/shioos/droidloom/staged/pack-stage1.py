#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Package the matched M42 Image and bound stage-1 as non-flash components."""
import argparse, hashlib, json, runpy, stat, struct
from pathlib import Path
HERE=Path(__file__).resolve().parent
BOOT=HERE.parents[1]/'boot'
KERNEL_SHA='54b6a336650c3b2638dca55dff90e866825144c6e1a5b4d7cd047889543e096e'
CMD=b'shio.install=ylp-droidloom-v2 fstab=no systemd.gpt_auto=0'
PAGE=4096
def sha(data): return hashlib.sha256(data).hexdigest()
def need(c,msg):
    if not c:raise ValueError(msg)
def main():
    p=argparse.ArgumentParser(description=__doc__)
    for n in ('kernel','busybox','init','output'):p.add_argument('--'+n,type=Path,required=True)
    p.add_argument('--busybox-sha256',required=True);a=p.parse_args()
    need(not a.output.exists() and not a.output.is_symlink(),'new output only')
    for f in (a.kernel,a.busybox,a.init):need(f.is_file() and not f.is_symlink(),'regular inputs only')
    k=a.kernel.read_bytes();bb=a.busybox.read_bytes();init=a.init.read_bytes()
    need(sha(k)==KERNEL_SHA,'wrong M42 Image');need(sha(bb)==a.busybox_sha256=='e6ffae483ab4821ddc780ed4a4704878c34e2039ba16e63c7de2edb5d04fbde5','wrong pinned BusyBox')
    need(bb[:6]==b'\x7fELF\x02\x01' and struct.unpack_from('<H',bb,18)[0]==183,'BusyBox must be ARM64')
    need(b'ylp-droidloom-v2' in init and b'wrong-running-kernel-config' in init and b'44444444444444448888888888888843' in init,'not the bound stage1')
    m41=runpy.run_path(str(BOOT/'m41/build.py'));pack=runpy.run_path(str(BOOT/'m27/build.py'))['pack']; check=runpy.run_path(str(BOOT/'m35/build.py'))['cpio_check']
    rows=[(n,stat.S_IFDIR|0o755,0,0,b'') for n in ('bin','dev','proc','sys','run','newroot')]
    rows += [('dev/console',stat.S_IFCHR|0o600,5,1,b''),('dev/null',stat.S_IFCHR|0o666,1,3,b''),('bin/busybox',stat.S_IFREG|0o755,0,0,bb),('init',stat.S_IFREG|0o755,0,0,init)]
    cpio=pack(rows); members=check(cpio,rows); rd=m41['lz4_legacy'](cpio); boot=m41['v4'](k,b'',CMD); init_boot=m41['v4'](b'',rd)
    need(len(boot)<100663296 and len(init_boot)<8388608,'partition size limits');need(boot[44:1580].rstrip(b'\0')==CMD and boot[PAGE:PAGE+len(k)]==k,'boot readback');need(init_boot[PAGE:PAGE+len(rd)]==rd,'init_boot readback')
    a.output.mkdir(); rowsout={}
    for name,data in [('M43-boot-v4-NOT-FOR-FLASH.bin',boot),('M43-init-boot-v4-NOT-FOR-FLASH.bin',init_boot)]:
        (a.output/name).write_bytes(data);rowsout[name]={'bytes':len(data),'sha256':sha(data)}
    report={'components':rowsout,'cmdline':CMD.decode(),'busybox_sha256':sha(bb),'bound_stage1_sha256':sha(init),'members':members,'physical_boot_verified':False,'flash_verified':False,'device_written':False}
    (a.output/'boot-components.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(report,indent=2))
if __name__=='__main__':main()
