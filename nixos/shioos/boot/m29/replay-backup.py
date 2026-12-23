#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Offline private reproduction; stock bytes never leave a temporary directory."""
import argparse, pathlib, subprocess, struct, tempfile, zipfile
from collections import Counter
def run(argv):
    return subprocess.run(list(map(str,argv)),capture_output=True,text=True)
def roots(v,d):
    if v[:8]!=b'VNDRBOOT' or struct.unpack_from('<I',v,8)[0]!=4:raise ValueError('not vendor boot v4')
    le=lambda o:struct.unpack_from('<I',v,o)[0];pg=le(12)
    if not 512<=pg<=65536 or pg&(pg-1):raise ValueError('page size')
    a=lambda n:(n+pg-1)//pg*pg
    p=a(le(2096))+a(le(24));end=p+le(2100)
    if end>len(v):raise ValueError('DTB area bounds')
    out=[]
    while p<end:
        magic,n=struct.unpack_from('>II',v,p)
        if magic!=0xd00dfeed or not 40<=n<=end-p:raise ValueError('DTB bounds or padding')
        f=d/('base%d.dtb'%len(out));f.write_bytes(v[p:p+n]);out.append(f);p+=n
    return out
def overlay(v,d,idx):
    magic,total,hdr,ent,count,off,pg,version=struct.unpack_from('>8I',v)
    if magic!=0xd7b7ab1e or not 32<=hdr<=off or not 32<=ent or idx>=count or off+ent*count>total or total>len(v): raise ValueError('bad dt_table')
    n,p=struct.unpack_from('>II',v,off+idx*ent)
    if n<40 or p+n>total or struct.unpack_from('>II',v,p)!=(0xd00dfeed,n):raise ValueError('overlay bounds')
    out=d/'product.dtbo';out.write_bytes(v[p:p+n])
    model=run(['fdtget',out,'/','model'])
    if model.returncode or 'YLP base on Canoe QRD' not in model.stdout:raise ValueError('unexpected product overlay')
    return out
if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('backup',type=pathlib.Path);ap.add_argument('control',type=pathlib.Path);ap.add_argument('verifier',type=pathlib.Path);a=ap.parse_args()
    check=a.verifier.resolve();control=a.control.resolve()
    if not a.backup.is_file() or not control.is_file():raise ValueError('regular input file required')
    with tempfile.TemporaryDirectory() as tmp, zipfile.ZipFile(a.backup,'r') as z:
        def read(name):
            i=z.getinfo('backup/'+name)
            if i.file_size>128*1024*1024:raise ValueError('image size')
            return z.read(i)
        d=pathlib.Path(tmp);bs=roots(read('vendor_boot_a.img'),d);ov=overlay(read('dtbo_a.img'),d,2)
        counts=Counter()
        for i,b in enumerate(bs):
            plain=run([check,b,control])
            if plain.returncode!=1:raise ValueError('unmodified resource gate must reject bare base')
            counts['bare_reject']+=1
            comp=d/'pair.dtb';app=run(['fdtoverlay','-i',b,'-o',comp,ov])
            if app.returncode:
                if 'FDT_ERR_NOTFOUND' not in app.stderr:raise RuntimeError(app.stderr)
                counts['unresolved_overlay']+=1;print(i,'overlay does not resolve');continue
            r=run([check,comp,control]);print(i,r.stdout.strip() or r.stderr.strip())
            if r.returncode:raise RuntimeError('resource mismatch')
            counts['composed_accept']+=1
        print(dict(counts))
        if dict(counts)!={'bare_reject':8,'composed_accept':6,'unresolved_overlay':2}:raise SystemExit('unexpected backup matrix')
