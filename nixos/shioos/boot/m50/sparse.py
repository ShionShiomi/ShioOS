#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Produce AOSP sparse transport encoding of a complete ext4 image. No flash operations."""
import argparse,hashlib,struct,json,zlib
from pathlib import Path
PAGE=4096
MAX_DOWNLOAD=805306368
def need(ok,msg):
    if not ok: raise ValueError(msg)
def file_sha(p):
    with p.open("rb") as f: return hashlib.file_digest(f,"sha256").hexdigest()
def sparse(raw,out):
    RAW_SIZE=raw.stat().st_size
    RAW_SHA=file_sha(raw)
    # AOSP sparse v1.0, RAW and explicit zero FILL only (no DONT_CARE).
    # Coalesce blocks, cap raw chunk at 16 MiB. Record full decoded CRC and SHA.
    zero=bytes(PAGE); nchunk=0; blocks=0; crc=0; digest=hashlib.sha256()
    with raw.open("rb") as f, out.open("xb+") as g:
        g.write(bytes(28)); buf=bytearray(); kind=None; count=0
        def flush():
            nonlocal nchunk,buf,kind,count
            if count:
                data=bytes(buf) if kind==0xCAC1 else b"\0"*4
                g.write(struct.pack("<HHII",kind,0,count,12+len(data)));g.write(data)
                nchunk+=1;buf.clear();count=0
        while (batch:=f.read(16<<20)):
            need(len(batch)%PAGE==0,"unaligned source")
            crc=zlib.crc32(batch,crc);digest.update(batch)
            for i in range(0,len(batch),PAGE):
                b=batch[i:i+PAGE];t=0xCAC2 if b==zero else 0xCAC1
                if kind!=t or count==4096: flush();kind=t
                count+=1;blocks+=1
                if kind==0xCAC1: buf.extend(b)
        flush()
        need(blocks*PAGE==RAW_SIZE and digest.hexdigest()==RAW_SHA,"root source identity")
        g.seek(0);g.write(struct.pack("<I4H4I",0xed26ff3a,1,0,28,12,PAGE,blocks,nchunk,crc))
    # Independent streaming decode into SHA/CRC, not a VM or physical boot test.
    h=hashlib.sha256();c=0;total=0
    with out.open("rb") as f:
        magic,maj,minor,hs,cs,bs,tb,tc,expected=struct.unpack("<I4H4I",f.read(28))
        need((magic,maj,minor,hs,cs,bs,tb,tc)==(0xed26ff3a,1,0,28,12,PAGE,blocks,nchunk),"sparse header")
        for _ in range(tc):
            t,res,n,size=struct.unpack("<HHII",f.read(12));need(res==0 and 0<n<=4096,"sparse chunk")
            if t==0xCAC1:
                need(size==12+n*PAGE,"raw length");data=f.read(n*PAGE);need(len(data)==n*PAGE,"truncated raw")
            elif t==0xCAC2:
                need(size==16 and f.read(4)==bytes(4),"zero fill");data=zero*n
            else: raise ValueError("unexpected sparse chunk type")
            total+=len(data);h.update(data);c=zlib.crc32(data,c)
        need(f.read(1)==b"" and total==RAW_SIZE and h.hexdigest()==RAW_SHA and c==expected,"sparse readback mismatch")
    return dict(expanded_bytes=total,expanded_sha256=h.hexdigest(),crc32=f"{c:08x}",chunks=nchunk,sparse_bytes=out.stat().st_size,sha256=file_sha(out),within_single_usb_download=out.stat().st_size<=MAX_DOWNLOAD)

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("raw",type=Path);p.add_argument("output",type=Path);p.add_argument("report",type=Path)
    a=p.parse_args();need(a.raw.is_file() and not a.raw.is_symlink(),"source must be regular ext4 file")
    result=sparse(a.raw,a.output);a.report.write_text(json.dumps(result,indent=2)+"\n");print(json.dumps(result,indent=2))
