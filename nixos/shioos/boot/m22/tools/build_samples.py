#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Offline fixed public-component interchange tests. No device or deployment action."""
import argparse
import hashlib
import json
from pathlib import Path
import stat
import subprocess
import sys
import tempfile

REPO="https://android.googlesource.com/platform/system/tools/mkbootimg"
TAG="android-16.0.0_r4"
TAG_OBJECT="01248ead4ae814bea0e2d0747c0f2ff7de06bb29"
COMMIT="954bc3ead5e679005fddf3484d247f2557b3c2c9"
FILES={
"mkbootimg.py":("ec2958179691a434df917cd1b6f196edaa80e31d","37d84b3d162e0bc62e36c1f4e1c63c85ea0caa9f29be023eb2f8efe006ad948c"),
"unpack_bootimg.py":("2578fce3db7dc278a52ff81de5b8cb40f1e4f74c","06b54dd9a07c5281778e29e234e76f6e3faee8bf0c904a5ef88fdee30eeed12e"),
"gki/generate_gki_certificate.py":("739c61b04a9dbd95cafa5196533e3a472c31f2d9","1bb1feec68a13da18d581aa2c631798f86f6bc10b55d587b2dd31446a0f8a203"),
"include/bootimg/bootimg.h":("67ae349583e66424e5af0a3b7a386b42b6c958e0","9adba595989e15b3343969cdc508df666e0c05d3b8a38aa362bd9945302c814e"),
}
INPUTS={
"Image":(24343040,"908c7685cd500997293eb199104ae9091a9ec19c3a0a2523ff7f82b7da638bcc"),
"firstlight-initramfs.cpio":(2048,"9abe0a61055e7619a8fa267adb1cba5379ab53f2e6b78d462f43cebbbaa8df87"),
"base-dtb-separate":(118518,"2a83629b064d91b282bcf8fc582b8143200bc7a28969ab255146a4a94a2ff138"),
}
PROFILES={
"combined.v4.fixture":(True,True,24354816,"d5367d977c0a79940ff71991c4609831927cb2baf8e4bd18922ddace5e23d326"),
"split-kernel.v4.fixture":(True,False,24350720,"5f6ad8bfb0de6ea1fec067418ead1c849030ad8cbedb48c9461f845ecdc6e8ca"),
"split-ramdisk.v4.fixture":(False,True,8192,"05a52f2319bc29eeb814aafa74f7527757984802559cb4b145e4980fa5635810"),
}
def need(v):
    if not v:raise ValueError("not the pinned public format fixture/input")
def digest(b):return hashlib.sha256(b).hexdigest()
def read_local(p,n=None,limit=32768):
    import os
    st=p.lstat();bound=limit if n is None else n
    need(stat.S_ISREG(st.st_mode) and (st.st_size<=bound if n is None else st.st_size==n))
    fd=os.open(p,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK|os.O_CLOEXEC)
    with os.fdopen(fd,"rb") as f:
        now=os.fstat(f.fileno());need((now.st_dev,now.st_ino,now.st_size)==(st.st_dev,st.st_ino,st.st_size))
        b=f.read(bound+1)
    need(len(b)==st.st_size)
    return b
def invoke(script,*args):
    # Keep only its own verified script directory on the import path; no
    # user-site/PYTHONPATH. Only the three selected official files are copied.
    r=subprocess.run([sys.executable,"-sEB",str(script),*map(str,args)],capture_output=True,
                     timeout=15,env={"PATH":"/usr/bin:/bin","LANG":"C","LC_ALL":"C"},check=True)
    return r.stdout.decode("utf-8")
def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    for arg in ("official","image","initramfs","base-dtb","out"):
        p.add_argument("--"+arg,required=True,type=Path)
    a=p.parse_args(argv)
    try:
        src=a.official.resolve(strict=True)
        head=subprocess.check_output(["git","-C",str(src),"rev-parse","HEAD"],text=True,timeout=3).strip()
        need(head==COMMIT)
        verified={}
        for f,(gh,sh) in FILES.items():
            raw=read_local(src/f,limit=256*1024)
            need(digest(raw)==sh and hashlib.sha1(b"blob "+str(len(raw)).encode()+b"\0"+raw).hexdigest()==gh)
            verified[f]=raw
        image=read_local(a.image,INPUTS["Image"][0]);ramdisk=read_local(a.initramfs,INPUTS["firstlight-initramfs.cpio"][0])
        dtb=read_local(a.base_dtb,INPUTS["base-dtb-separate"][0])
        need((digest(image),digest(ramdisk),digest(dtb))==(INPUTS["Image"][1],INPUTS["firstlight-initramfs.cpio"][1],INPUTS["base-dtb-separate"][1]))
        a.out.mkdir(mode=0o700);out=a.out.resolve(strict=True)
        with tempfile.TemporaryDirectory(prefix="offline-aosp-",dir=out) as t:
            t=Path(t);official=t/"tool";official.mkdir()
            for f,b in verified.items():
                if f.endswith(".py"):
                    dest=official/f;dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(b)
            # No vendor, property, signing, identity, device or command line data.
            inputs=t/"input";inputs.mkdir();k=inputs/"Image";r=inputs/"firstlight-initramfs.cpio"
            k.write_bytes(image);r.write_bytes(ramdisk)
            meta=[]
            for name,(takek,taker,n,h) in PROFILES.items():
                first=out/name; second=t/name; extract=t/(name+".extract");extract.mkdir()
                opts=["--header_version","4"]
                if takek:opts+=["--kernel",k]
                if taker:opts+=["--ramdisk",r]
                invoke(official/"mkbootimg.py",*opts,"--output",first)
                invoke(official/"mkbootimg.py",*opts,"--output",second)
                x=read_local(first,n);y=read_local(second,n);need(x==y and digest(x)==h)
                raw=invoke(official/"unpack_bootimg.py","--boot_img",first,"--out",extract)
                wantk=image if takek else b"";wantr=ramdisk if taker else b""
                need(read_local(extract/"kernel",len(wantk))==wantk and read_local(extract/"ramdisk",len(wantr))==wantr)
                need(set(i.name for i in extract.iterdir())=={"kernel","ramdisk"})
                (out/(name+".aosp.txt")).write_text(raw)
                alignedk=(len(wantk)+4095)//4096*4096
                meta.append({"fixture":name,"bytes":n,"sha256":h,"kernel_bytes":len(wantk),"kernel_offset":4096 if takek else None,
                   "kernel_sha256":digest(wantk),"ramdisk_bytes":len(wantr),"ramdisk_offset":4096+alignedk if taker else None,"ramdisk_sha256":digest(wantr),
                   "official_roundtrip_equal":True,"repeated_build_equal":True})
        report={"schema":"shioos.public-interchange-v4.v1","official":{"repository":REPO,"tag":TAG,"tag_object":TAG_OBJECT,"commit":COMMIT,
             "files":{f:{"git_blob":v[0],"sha256":v[1]} for f,v in FILES.items()}},
             "inputs":{f:{"bytes":v[0],"sha256":v[1]} for f,v in INPUTS.items()},"fixture_profiles":meta,
             "scope":{"offline_format_only":True,"unsigned":True,"no_device":True,"no_vendor_boot":True,"base_dtb_separate":True,
                 "physical_device_compatibility_verified":False,"stock_partition_layout_verified":False,"boot_tested":False}}
        (out/"official-roundtrip.json").write_text(json.dumps(report,indent=2)+"\n")
        print(json.dumps(report,indent=2))
        return 0
    except (ValueError,OSError,UnicodeError,subprocess.SubprocessError):
        print("Rejected input/source/output or failed official offline validation",file=sys.stderr)
        return 2
if __name__=="__main__":raise SystemExit(main())
