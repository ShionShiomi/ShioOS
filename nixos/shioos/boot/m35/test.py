#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Exercise actual parser text, offline format negatives, and disk-file rejection. No device access."""
import argparse,json,runpy,subprocess,tempfile
from pathlib import Path
H=Path(__file__).resolve().parent
m=runpy.run_path(str(H/'build.py')); need=m['need']
p=argparse.ArgumentParser();p.add_argument('--project',type=Path,required=True);p.add_argument('output',type=Path);args=p.parse_args()
init=(H/'init').read_text(); script=init.split('mode=0;',1)[1].split('n=0; while [ ! -b',1)[0]
# Replace proc/cmdline input only; execute the unchanged parameter parser.
read="IFS=' ' read -r line </proc/cmdline || stop cmdline"
need(script.count(read)==1,'parser boundary')
code='set -f; stop() { exit 77; }; mode=0;'+script.replace(read,'line=$1')+'\n'
gate='shio.test=ro-m28 fstab=no systemd.gpt_auto=0'
dev='shio.rootdev=/dev/synthetic' # data-only parser token, not opened
cases=[(gate+' '+dev,0),('',77),(gate,77),(gate+' '+dev+' '+dev,77),
       (gate+' '+dev+' root=LABEL=YLP-ROOTFS',77),(gate+' '+dev+' fstab=no',77),
       (gate.replace('ro-m28','ro-m26')+' '+dev,77),(gate+' shio.rootdev=/dev/disk/by-label/test',77),
       (gate+' shio.rootdev=/dev/../fake',77),(gate+' shio.rootdev=/dev/',77),
       (gate+' '+dev+' shio.unrecognized=yes',77),(gate+' '+dev+' systemd.gpt_auto=1',77)]
for line,want in cases:need(subprocess.run(['/bin/sh','-c',code,'check',line],timeout=3).returncode==want,'cmdline case')
rd=(args.output/m['RAM']).read_bytes();img=(args.output/m['IMG']).read_bytes()
verify=runpy.run_path(str(args.project/'nixos/shioos/boot/m22/tools/verify_v4.py'))['inspect']
def refused(call):
    try:call()
    except (ValueError,OSError):return
    raise ValueError('wrongly accepted malformed input')
for bad in [b'x'+img[1:],img[:-1],img+b'\x00',img[:8]+b'\x01'+img[9:],img[:1580]+b'\x01'+img[1581:],img[:4096]+b'x'+img[4097:]]:
    refused(lambda:verify(bad,b'',rd,'split-ramdisk'))
with tempfile.TemporaryDirectory() as d:
    q=Path(d);(q/'tiny').write_bytes(b'not an ext4');(q/'link').symlink_to('tiny')
    for f in [q,q/'tiny',q/'link']:refused(lambda:m['ROOT']['check'](f,'debugfs'))
print(json.dumps({'parser_accept':1,'parser_reject':11,'corrupt_v4_reject':6,'bad_root_file_reject':3,'scope':'host data-only tests, not stage1 execution'}))
