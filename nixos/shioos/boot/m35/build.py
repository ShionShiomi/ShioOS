#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""M35 assembly: checked M28 root + deterministic M35 /init + generic AOSP v4 ramdisk container. Local files only."""
import argparse, hashlib, json, os, runpy, stat, subprocess, sys, tempfile
from pathlib import Path
HERE=Path(__file__).resolve().parent
ROOT=runpy.run_path(str(HERE/"verify_root.py"))
BBSHA="7d93682be37cf6ed46699f6fff546b80bf133cf8ec342c2d04bc23387f78bc34"
INIT_SHA="cd89f24ddea560c557874adfa2af4004bd234a78e8d265a2c7b11f98bc4f8d8e"
PYTOOLS={"m27/build.py":"48b9ed6336ac80bdfae167277c15e604fc3fb33008a53eed8167fb45a0c2cfef",
         "m22/tools/build_samples.py":"3b489d733022d3f6f2c7beff9da134e2f2579c9222a28af02a85b5471d22e099",
         "m22/tools/verify_v4.py":"8d46ef387854a219d7a4197811d25aa92b0ec41dc205007222636e2740f34b16"}
RAM="ShioOS-M35-M28-stage1.cpio.lz4"; IMG="ShioOS-M35-init_boot-v4-component-NOT-FOR-FLASH.img"
def need(x,m):
    if not x: raise ValueError(m)
def sha(b):return hashlib.sha256(b).hexdigest()
def regular(path,limit):
    s=path.lstat();need(stat.S_ISREG(s.st_mode) and 0<s.st_size<=limit,"expected bounded regular input")
    with os.fdopen(os.open(path,os.O_RDONLY|os.O_NONBLOCK|os.O_NOFOLLOW),"rb") as f:
        now=os.fstat(f.fileno());need((s.st_dev,s.st_ino)==(now.st_dev,now.st_ino),"source changed");data=f.read(limit+1)
    need(len(data)==s.st_size,"source length changed"); return data
def cpio_check(raw,rows):
    """Independent sequential newc reader. Validate exact metadata, names and bytes."""
    off=0; names=[] 
    for i,(name,mode,major,minor,data) in enumerate(rows+[("TRAILER!!!",0,0,0,b"")],1):
        need(off+110<=len(raw) and raw[off:off+6]==b"070701","newc header")
        vals=[int(raw[off+6+8*j:off+14+8*j],16) for j in range(13)];off+=110
        expect=[i,mode,0,0,1,0,len(data),0,0,major,minor,len(name.encode())+1,0]
        need(vals==expect,"newc metadata")
        sz=vals[11];need(raw[off:off+sz]==name.encode()+b"\0","newc name")
        off+=sz;end=(off+3)&~3;need(not any(raw[off:end]),"name pad");off=end
        need(raw[off:off+len(data)]==data,"member contents");off+=len(data)
        end=(off+3)&~3;need(not any(raw[off:end]),"file pad");off=end;names.append(name)
    need(not any(raw[off:]) and len(raw)==(off+511)&~511,"newc EOF")
    return names[:-1]
def main():
    p=argparse.ArgumentParser(description=__doc__)
    for n in ("root","project","aosp","busybox","out"):p.add_argument("--"+n,required=True,type=Path)
    p.add_argument("--lz4",default="lz4");p.add_argument("--debugfs",default="debugfs"); a=p.parse_args()
    root=ROOT["check"](a.root,a.debugfs)
    init=regular(HERE/"init",32768);bb=regular(a.busybox,4<<20)
    need(sha(init)==INIT_SHA and sha(bb)==BBSHA and bb[0:6]==b"\x7fELF\x02\x01" and bb[18:20]==b"\xb7\x00","fixed init/ARM64 BusyBox")
    for marker in [root["raw_sha256"],root["uuid"].replace("-",""),*root["files"].values(),str(root["raw_bytes"]),ROOT["TOP"],ROOT["PKG"]]:
        need(marker.encode() in init,"missing checked root contract")
    base=a.project/"nixos/shioos/boot";tools={}
    for rel,h in PYTOOLS.items():
        f=base/rel;need(sha(regular(f,65536))==h,"source tool differs: "+rel);tools[rel]=runpy.run_path(str(f))
    off=tools["m22/tools/build_samples.py"];layout=tools["m22/tools/verify_v4.py"]["inspect"]
    need(not a.out.exists() and not a.out.is_symlink() and a.out.parent.is_dir(),"new output directory required")
    rows=[(n,stat.S_IFDIR|0o755,0,0,b"") for n in ("bin","dev","proc","sys","run","newroot")]
    rows+=[("dev/console",stat.S_IFCHR|0o600,5,1,b""),("dev/null",stat.S_IFCHR|0o666,1,3,b""),("bin/busybox",stat.S_IFREG|0o755,0,0,bb),("init",stat.S_IFREG|0o755,0,0,init)]
    raw=tools["m27/build.py"]["pack"](rows);cpio_check(raw,rows)
    lzver=subprocess.run([a.lz4,"--version"],check=True,capture_output=True,text=True)
    need("v1.10.0" in lzver.stdout+lzver.stderr,"use lz4 v1.10.0")
    def codec(args,src):return subprocess.run([a.lz4,*args],input=src,check=True,capture_output=True,timeout=45).stdout
    with tempfile.TemporaryDirectory() as tmp:
        t=Path(tmp);official=t/"official";official.mkdir()
        for rel,(g,h) in off["FILES"].items():
            blob=regular(a.aosp/rel,1<<20)
            need(sha(blob)==h and hashlib.sha1(b"blob "+str(len(blob)).encode()+b"\0"+blob).hexdigest()==g,"not locked AOSP file")
            f=official/rel;f.parent.mkdir(exist_ok=True,parents=True);f.write_bytes(blob)
        rd=codec(["-q","-l","-9","-c"],raw)
        need(rd[:4]==b"\x02\x21\x4c\x18" and codec(["-q","-d","-c"],rd)==raw,"legacy LZ4 readback")
        ram=t/"stage1";ram.write_bytes(rd);image=t/"container"
        off["invoke"](official/"mkbootimg.py","--header_version","4","--ramdisk",ram,"--output",image)
        encoded=regular(image,8<<20); header=layout(encoded,b"",rd,"split-ramdisk")
        unpack=t/"unpacked";unpack.mkdir()
        off["invoke"](official/"unpack_bootimg.py","--boot_img",image,"--out",unpack)
        need({q.name for q in unpack.iterdir()}=={"kernel","ramdisk"} and (unpack/"kernel").stat().st_size==0,"wrong v4 role")
        actual=regular(unpack/"ramdisk",8<<20);need(actual==rd,"actual extracted ramdisk differs")
        actual_cpio=codec(["-q","-d","-c"],actual);members=cpio_check(actual_cpio,rows)
    a.out.mkdir(mode=0o700)
    (a.out/RAM).write_bytes(rd);(a.out/IMG).write_bytes(encoded)
    hashes={RAM:sha(rd),IMG:sha(encoded)}
    result={"role":"generic-init_boot-only","aosp_commit":off["COMMIT"],"aosp_files_sha256":{k:v[1] for k,v in off["FILES"].items()},
            "root":root,"header":header,"members":members,"codec":"LZ4 legacy","cpio_bytes":len(raw),"cpio_sha256":sha(raw),
            "init_sha256":sha(init),"busybox_sha256":sha(bb),"files":hashes,"official_extracted_payloads_match":True,
            "boot_executed":False,"physical_root_mapping_known":False,"vendor_firmware_included":False,"not_a_flashable_system":True}
    (a.out/"PROVENANCE.json").write_text(json.dumps(result,indent=2,sort_keys=True)+"\n")
    (a.out/"SHA256SUMS").write_text("".join(f"{h}  {n}\n" for n,h in hashes.items()))
    print(json.dumps(hashes,sort_keys=True))
if __name__=="__main__":main()
