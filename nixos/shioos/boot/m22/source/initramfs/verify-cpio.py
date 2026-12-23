#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Independent narrow newc inspection; reads regular build products only."""
import hashlib
import json
from pathlib import Path
import struct
import sys

def require(x):
    if not x: raise ValueError("invalid independent archive")

def verify(elf,archive):
    require(elf.is_file() and not elf.is_symlink() and archive.is_file() and not archive.is_symlink())
    require(elf.stat().st_size <= 256*1024 and archive.stat().st_size<=260*1024)
    eb=elf.read_bytes();ab=archive.read_bytes()
    require(len(eb)>=64 and eb[:7]==b"\x7fELF\x02\x01\x01")
    et,machine=struct.unpack_from("<HH",eb,16)
    require((et,machine)==(2,183))
    phoff=struct.unpack_from("<Q",eb,32)[0]
    phentsize,phnum=struct.unpack_from("<HH",eb,54)
    require(phentsize==56 and 0<phnum<=16 and phoff+phentsize*phnum<=len(eb))
    pts=[struct.unpack_from("<I",eb,phoff+i*phentsize)[0] for i in range(phnum)]
    require(1 in pts and 2 not in pts and 3 not in pts)
    expected=[("init",0o100755,1,len(eb),0,0),("dev",0o040755,2,0,0,0),
              ("dev/console",0o020600,1,0,5,1),("TRAILER!!!",0,1,0,0,0)]
    i=0;rows=[]
    for want in expected:
        require(i+110<=len(ab) and ab[i:i+6]==b"070701")
        f=[int(ab[i+6+8*k:i+14+8*k],16) for k in range(13)]
        ino,mode,uid,gid,nlink,mtime,size,devma,devmi,rma,rmi,ns,crc=f;i+=110
        require(ns>=2 and i+ns<=len(ab));name=ab[i:i+ns]
        require(name.endswith(b"\0") and b"\0" not in name[:-1]);name=name[:-1].decode("ascii")
        i+=ns;pad=-i%4;require(ab[i:i+pad]==b"\0"*pad);i+=pad
        require(i+size<=len(ab));data=ab[i:i+size];i+=size
        pad=-i%4;require(ab[i:i+pad]==b"\0"*pad);i+=pad
        require((name,mode,nlink,size,rma,rmi)==want and (uid,gid,mtime,devma,devmi,crc)==(0,0,0,0,0,0))
        if name=="init":require(data==eb)
        rows.append({"name":name,"mode":oct(mode),"bytes":size,"rdev_major":rma,"rdev_minor":rmi})
    require(len(ab)%512==0 and len(ab)-i<512 and all(t==0 for t in ab[i:]))
    return {"static_elf":{"machine":"AArch64","type":"ET_EXEC","bytes":len(eb),"sha256":hashlib.sha256(eb).hexdigest(),"no_interpreter_or_dynamic_segment":True},
        "uncompressed_newc":{"bytes":len(ab),"sha256":hashlib.sha256(ab).hexdigest(),"exact_entries":rows},
        "limits":"Archive metadata only. No VM, device, mount, host mknod or boot packaging. Not an independently boot-verified component."}

if __name__=="__main__":
    if len(sys.argv)!=3:raise SystemExit("usage: verify-cpio.py INIT_ELF CPIO")
    try:print(json.dumps(verify(Path(sys.argv[1]),Path(sys.argv[2])),indent=2))
    except (OSError,ValueError,struct.error):raise SystemExit("rejected invalid independent archive")
