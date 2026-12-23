#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Reproducible one-file ARM64 stage 1; does not open devices or mount anything."""
import argparse,gzip,hashlib,io,os,stat,struct
from pathlib import Path
BASE=Path(__file__).resolve().parent
BBSHA="7d93682be37cf6ed46699f6fff546b80bf133cf8ec342c2d04bc23387f78bc34"
def check(cond,why):
    if not cond:raise ValueError(why)
def pack(rows):
    out=bytearray()
    def pad():out.extend(b'\0'*(-len(out)%4))
    for n,(name,mode,major,minor,data) in enumerate(rows+[("TRAILER!!!",0,0,0,b"")],1):
        name=name.encode()+b'\0'
        fields=(n,mode,0,0,1,0,len(data),0,0,major,minor,len(name),0)
        out.extend(b"070701"+b"".join(b"%08x"%x for x in fields));out.extend(name);pad();out.extend(data);pad()
    out.extend(b'\0'*(-len(out)%512));return bytes(out)
def gz(data):
    o=io.BytesIO()
    with gzip.GzipFile(filename="",fileobj=o,mode="wb",mtime=0,compresslevel=9) as f:f.write(data)
    return o.getvalue()
def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("busybox",type=Path);p.add_argument("new_output",type=Path);a=p.parse_args()
    check(a.busybox.is_file() and not a.busybox.is_symlink(),"expected a regular ARM64 busybox")
    b=a.busybox.read_bytes();check(hashlib.sha256(b).hexdigest()==BBSHA,"expected verified static ARM64 Debian BusyBox 1:1.37.0-6+b9")
    init=(BASE/"init").read_bytes()
    rows=[(x,stat.S_IFDIR|0o755,0,0,b"") for x in ("bin","dev","proc","sys","run","newroot")]
    rows += [("dev/console",stat.S_IFCHR|0o600,5,1,b""),("dev/null",stat.S_IFCHR|0o666,1,3,b""),("bin/busybox",stat.S_IFREG|0o755,0,0,b),("init",stat.S_IFREG|0o755,0,0,init)]
    data=gz(pack(rows));check(len(data)<32*1024*1024,"exceeds native reader size")
    with a.new_output.open("xb") as f:f.write(data)
    print(len(data),hashlib.sha256(data).hexdigest())
if __name__=="__main__":main()
