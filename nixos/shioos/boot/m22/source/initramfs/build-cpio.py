#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Generate one bounded deterministic uncompressed newc archive, never mknod."""
import os
from pathlib import Path
import struct
import sys
import stat
MAX_ELF=256*1024

def check(ok):
    if not ok: raise ValueError("unexpected independent init ELF or archive input")

def executable(p):
    before=p.lstat()
    check(stat.S_ISREG(before.st_mode) and 0<before.st_size<=MAX_ELF and before.st_nlink==1)
    fd=os.open(p, os.O_RDONLY|os.O_CLOEXEC|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,"rb") as f:
        st=os.fstat(f.fileno())
        check((st.st_dev,st.st_ino,st.st_size)==(before.st_dev,before.st_ino,before.st_size))
        b=f.read(MAX_ELF+1)
    check(len(b)==st.st_size and len(b)>=64)
    h=struct.unpack_from("<16sHHIQQQIHHHHHH",b)
    ident,et,machine,ver,entry,phoff,_,_,ehsize,phentsize,phnum,*_=h
    check(ident[:7]==b"\x7fELF\x02\x01\x01" and et==2 and machine==183 and ver==1
          and ehsize==64 and phentsize==56 and 0<phnum<=16 and 64<=phoff<=len(b)-phentsize*phnum)
    seen_entry=False
    for i in range(phnum):
        typ,flags,off,va,_,fs,ms,align=struct.unpack_from("<IIQQQQQQ",b,phoff+i*phentsize)
        check(typ not in (2,3)) # no PT_DYNAMIC or PT_INTERP
        if typ==1:
            check(off<=len(b) and fs<=len(b)-off and fs<=ms and flags&3 !=3)
            if flags&1 and va<=entry<va+fs:seen_entry=True
    check(seen_entry)
    return b

def record(name,ino,mode,nlink,data=b"",major=0,minor=0):
    n=name.encode("ascii")+b"\0"
    fields=(ino,mode,0,0,nlink,0,len(data),0,0,major,minor,len(n),0)
    check(all(0<=x<=0xffffffff for x in fields))
    out=b"070701"+b"".join(f"{x:08x}".encode("ascii") for x in fields)+n
    out+=b"\0"*(-len(out)%4)
    out+=data+b"\0"*(-len(data)%4)
    return out

def create(elf,out):
    b=executable(elf)
    # Actual host creates no character device. Only archive entry metadata.
    archive=b"".join((
        record("init",1,0o100755,1,b),
        record("dev",2,0o040755,2),
        record("dev/console",3,0o020600,1,major=5,minor=1),
        record("TRAILER!!!",0,0,1),
    ))
    archive+=b"\0"*(-len(archive)%512)
    with out.open("xb") as f:f.write(archive)
    return len(archive)

if __name__=="__main__":
    if len(sys.argv)!=3:raise SystemExit("usage: build-cpio.py INIT_ELF NEW_OUTPUT_CPIO")
    try:
        n=create(Path(sys.argv[1]),Path(sys.argv[2]))
        print(f"deterministic uncompressed newc: {n} bytes")
    except (ValueError,OSError,struct.error):
        raise SystemExit("rejected invalid ELF or output")
