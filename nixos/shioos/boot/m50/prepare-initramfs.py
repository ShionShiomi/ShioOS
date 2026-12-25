#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Rebuild stage one for exact kernel/module/root provenance, no private firmware."""
import argparse,gzip,hashlib,io,json,stat,struct
from pathlib import Path
def sha(b):return hashlib.sha256(b).hexdigest()
def pack(rows):
    out=bytearray()
    def pad():out.extend(b'\0'*(-len(out)%4))
    for i,(name,mode,major,minor,data) in enumerate(rows+[("TRAILER!!!",0,0,0,b"")],1):
        n=name.encode()+b"\0";fields=(i,mode,0,0,1,0,len(data),0,0,major,minor,len(n),0)
        out.extend(b"070701"+b"".join(b"%08x"%x for x in fields));out.extend(n);pad();out.extend(data);pad()
    out.extend(b'\0'*(-len(out)%512));return bytes(out)
def readback(raw):
    rows=[];o=0
    while o+110<=len(raw):
        assert raw[o:o+6]==b"070701"
        f=[int(raw[o+6+8*j:o+14+8*j],16) for j in range(13)];o+=110
        n=raw[o:o+f[11]-1].decode();o=(o+f[11]+3)&~3
        data=raw[o:o+f[6]];o=(o+f[6]+3)&~3
        if n=="TRAILER!!!":break
        rows.append((n,f[1],f[9],f[10],data))
    assert not any(raw[o:]);return rows
def main():
    p=argparse.ArgumentParser()
    for n in ("template","busybox","modules","manifest","output"):p.add_argument("--"+n,type=Path,required=True)
    a=p.parse_args();bb=a.busybox.read_bytes();assert sha(bb)=="7d93682be37cf6ed46699f6fff546b80bf133cf8ec342c2d04bc23387f78bc34"
    manifest=a.manifest.read_bytes();m=json.loads(manifest);release=m["kernel_release"]
    assert release and all(c.isalnum() or c in ".-_" for c in release)
    txt=a.template.read_text()
    marker='need "$B" mount -t devtmpfs -o nosuid devtmpfs /dev'
    assert txt.count(marker)==1
    txt=txt.replace(marker,marker+'\necho SHIO_STAGE1=M50\n[ "$("$B" uname -r)" = "'+release+'" ] || stop kernel-release')
    marker='[ "$magic" = 53ef ] || stop wrong-fs-magic'
    assert txt.count(marker)==1
    txt=txt.replace(marker,marker+'\nlabel=$("$B" dd if="$src" bs=1 skip=1144 count=16 2>/dev/null | "$B" od -An -v -tx1 | "$B" tr -d \' \\n\')\n[ "$label" = 594c502d524f4f544653000000000000 ] || stop wrong-fs-label')
    marker='check "/newroot$TOP/init" fef51411cbafd8256be6cc0cd4e759c90755627653bd7a324bad4c09167d3366'
    assert txt.count(marker)==2
    txt=txt.replace(marker,marker+'\ncheck "/newroot/opt/shio-board/kernel-manifest.json" '+sha(manifest))
    dirs={"bin","dev","proc","sys","run","newroot","etc","lib","lib/modules"}
    files={"bin/busybox":(0o755,bb),"init":(0o755,txt.encode()),"etc/shio-kernel-manifest.json":(0o644,manifest)}
    for n,record in m["modules"].items():
        b=(a.modules/n).read_bytes();assert sha(b)==record["sha256"] and len(b)==record["bytes"]
        files[n]=(0o644,b)
        for d in Path(n).parents:
            if d.as_posix()!=".":dirs.add(d.as_posix())
    rows=[(n,stat.S_IFDIR|0o755,0,0,b"") for n in sorted(dirs,key=lambda n:(n.count("/"),n))]
    rows.extend([("dev/console",stat.S_IFCHR|0o600,5,1,b""),("dev/null",stat.S_IFCHR|0o666,1,3,b"")])
    rows.extend((n,stat.S_IFREG|mode,0,0,b) for n,(mode,b) in sorted(files.items()))
    raw=pack(rows);data=gzip.compress(raw,compresslevel=9,mtime=0)
    assert len(data)<=32<<20 and readback(gzip.decompress(data))==rows
    with a.output.open("xb") as f:f.write(data)
    print("initramfs",len(data),sha(data),"members",len(rows),"release",release)
if __name__=="__main__":main()
