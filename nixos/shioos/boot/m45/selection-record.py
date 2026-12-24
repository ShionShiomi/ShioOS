#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Construct an upstream current-release selection from a genuine recovery_a PARTUUID.
No default GUID and no device access; validate four payload bytes against actual volume manifest.
"""
import argparse,hashlib,json,pathlib,struct,uuid
NAMES=('Image','board.dtb','initramfs.cpio.gz','cmdline')
def main():
    p=argparse.ArgumentParser();p.add_argument('--recovery-a-partuuid',required=True);p.add_argument('manifest',type=pathlib.Path);p.add_argument('files',type=pathlib.Path);p.add_argument('output',type=pathlib.Path);a=p.parse_args()
    g=uuid.UUID(a.recovery_a_partuuid)
    if g.int==0:raise ValueError('actual nonzero GPT unique partition GUID required')
    m=json.loads(a.manifest.read_text());fs=uuid.UUID(m['fs_uuid'])
    sizes=[];digests=[]
    for i,n in enumerate(NAMES):
        b=(a.files/n).read_bytes();h=hashlib.sha256(b).hexdigest()
        if m['files'][n]!={'bytes':len(b),'sha256':h}:raise ValueError('manifest mismatch '+n)
        if not 0<len(b)<=(32<<20,256<<10,32<<20,1536)[i]:raise ValueError('size limit')
        sizes.append(len(b));digests.append(bytes.fromhex(h))
    if fs.int==0 or m['raw']['bytes']!=67108864:raise ValueError('bad volume')
    data=b'YLP181CG'+struct.pack('<I',0)+g.bytes_le+struct.pack('<4I',*sizes)+b''.join(digests)+fs.bytes
    if len(data)!=188:raise ValueError('selection length')
    with a.output.open('xb') as f:f.write(data)
    print('selection built from explicitly provided recovery_a PARTUUID; no deployment performed')
if __name__=='__main__':main()
