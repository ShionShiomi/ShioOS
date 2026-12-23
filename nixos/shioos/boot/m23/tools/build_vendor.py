#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Offline AOSP v4 fixed public format companion only. No real device operation."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import stat
import struct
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
DTB_LEN=118518
DTB_HASH="2a83629b064d91b282bcf8fc582b8143200bc7a28969ab255146a4a94a2ff138"
IMAGE_LEN=24343040
IMAGE_HASH="908c7685cd500997293eb199104ae9091a9ec19c3a0a2523ff7f82b7da638bcc"
INIT_LEN=2048
INIT_HASH="9abe0a61055e7619a8fa267adb1cba5379ab53f2e6b78d462f43cebbbaa8df87"
M22={
"combined.v4.fixture":(24354816,"d5367d977c0a79940ff71991c4609831927cb2baf8e4bd18922ddace5e23d326",IMAGE_LEN,INIT_LEN),
"split-kernel.v4.fixture":(24350720,"5f6ad8bfb0de6ea1fec067418ead1c849030ad8cbedb48c9461f845ecdc6e8ca",IMAGE_LEN,0),
"split-ramdisk.v4.fixture":(8192,"05a52f2319bc29eeb814aafa74f7527757984802559cb4b145e4980fa5635810",0,INIT_LEN),
}
MARKER_NAME="shio-vendor-specimen.txt"
MARKER_TEXT=b"ShioOS public offline format specimen\n"
FRAGMENT_NAME="shio-specimen"
FRAGMENT_LEN=512
FRAGMENT_HASH="b6bf4ae0ee8df022035c417009a9352ccd5cf979d1578edf0ad8e415bbee72a1"
VENDOR_LEN=131072
VENDOR_HASH="f1a74913be59b00c7ab0963978f5a1d3a81c77906211c1fc7e399694199d720b"

def need(v,msg="not the pinned public format fixture/input"):
    if not v:raise ValueError(msg)
def digest(b):return hashlib.sha256(b).hexdigest()
def read_local(p,n=None,limit=256*1024):
    st=p.lstat();bound=limit if n is None else n
    need(stat.S_ISREG(st.st_mode) and (st.st_size<=bound if n is None else st.st_size==n))
    fd=os.open(p,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK|os.O_CLOEXEC)
    with os.fdopen(fd,"rb") as f:
        now=os.fstat(f.fileno())
        need((now.st_dev,now.st_ino,now.st_size)==(st.st_dev,st.st_ino,st.st_size))
        b=f.read(bound+1)
    need(len(b)==st.st_size)
    return b
def pad(n,p=4096):return (n+p-1)//p*p
def zeros(b):return not any(b)
def cell(b,off):return struct.unpack_from("<I",b,off)[0]
def record(name,ino,mode,data=b""):
    n=name.encode("ascii")+b"\0"
    f=(ino,mode,0,0,1,0,len(data),0,0,0,0,len(n),0)
    x=b"070701"+b"".join(f"{v:08x}".encode("ascii") for v in f)+n
    return x+b"\0"*(-len(x)%4)+data+b"\0"*(-len(data)%4)
def fragment_bytes():
    b=record(MARKER_NAME,1,0o100444,MARKER_TEXT)+record("TRAILER!!!",0,0)
    b+=b"\0"*(-len(b)%512)
    need(len(b)==FRAGMENT_LEN and digest(b)==FRAGMENT_HASH)
    return b
def inspect_fragment(b):
    # Parse both exact regular-file metadata and trailer; no arbitrary
    # extraction and no execution. Unknown additional entries are rejected.
    need(len(b)==FRAGMENT_LEN and len(b)%512==0)
    i=0;records=[]
    for expected,mode,body,ino in ((MARKER_NAME,0o100444,MARKER_TEXT,1),("TRAILER!!!",0,b"",0)):
        need(i+110<=len(b) and b[i:i+6]==b"070701","fragment magic")
        f=[int(b[i+6+8*k:i+14+8*k],16) for k in range(13)];i+=110
        ns=f[11];size=f[6]
        need(f==[ino,mode,0,0,1,0,len(body),0,0,0,0,len(expected)+1,0],"fragment metadata")
        need(b[i:i+ns]==expected.encode("ascii")+b"\0","fragment pathname")
        start=i+ns;i=pad(start,4);need(zeros(b[start:i]),"fragment name padding")
        need(b[i:i+size]==body,"fragment body")
        end=i+size;i=pad(end,4);need(zeros(b[end:i]),"fragment body padding")
        records.append({"name":expected,"mode":oct(mode),"bytes":size})
    need(zeros(b[i:]),"extra fragment data")
    return records
def inspect_vendor(b,dtb,fragment):
    need(len(dtb)==DTB_LEN and digest(dtb)==DTB_HASH,"not exact public DTB")
    need(len(dtb)>=8 and struct.unpack_from(">II",dtb)==(0xd00dfeed,DTB_LEN),"public FDT header")
    records=inspect_fragment(fragment)
    need(len(b)>=4096 and b[:8]==b"VNDRBOOT","vendor magic/header")
    need([cell(b,p) for p in (8,12,16,20,24)]==[4,4096,0,0,FRAGMENT_LEN],"vendor version/page/placeholder/ramdisk")
    need(zeros(b[28:2076]) and cell(b,2076)==0 and zeros(b[2080:2096]),"vendor command or metadata")
    need(cell(b,2096)==2128 and cell(b,2100)==DTB_LEN and struct.unpack_from("<Q",b,2104)[0]==0,"vendor header/base DT")
    need([cell(b,p) for p in (2112,2116,2120,2124)]==[108,1,108,0],"vendor table/bootconfig")
    r=4096;d=r+pad(FRAGMENT_LEN);t=d+pad(DTB_LEN);end=t+pad(108)
    need(len(b)==end==VENDOR_LEN,"unexpected padding or tail")
    need(zeros(b[2128:r]) and b[r:r+FRAGMENT_LEN]==fragment and zeros(b[r+FRAGMENT_LEN:d]),"fragment/pad")
    need(b[d:d+DTB_LEN]==dtb and zeros(b[d+DTB_LEN:t]),"DTB/pad")
    need([cell(b,t+i) for i in (0,4,8)]==[FRAGMENT_LEN,0,1],"fragment size, relative offset or type")
    n=FRAGMENT_NAME.encode("ascii")
    need(b[t+12:t+44]==n+b"\0"*(32-len(n)) and zeros(b[t+44:t+108]),"fragment name or board id")
    need(zeros(b[t+108:end]),"table padding")
    return {"magic":"VNDRBOOT","header_version":4,"header_bytes":2128,"page_bytes":4096,
            "bytes":len(b),"sha256":digest(b),"vendor_ramdisk":{"offset":r,"bytes":FRAGMENT_LEN,"sha256":digest(fragment),"entries":records},
            "dtb":{"offset":d,"bytes":DTB_LEN,"sha256":digest(dtb)},
            "table":{"offset":t,"bytes":108,"entry_bytes":108,"entries":1,"ramdisk_relative_offset":0,"type":"PLATFORM","name":FRAGMENT_NAME,"board_id_all_zero":True},
            "load_address_metadata":"zero placeholders; not a physical address claim","vendor_cmdline_empty":True,
            "product_name_empty":True,"bootconfig_bytes":0,"bootconfig_offset":None,"padding_zero":True,"trailing_bytes":0}
def inspect_m22(b,k,r):
    need(len(b)>=4096 and b[:8]==b"ANDROID!" and [cell(b,p) for p in (8,12,16,20,40)]==[k,r,0,1584,4])
    need(zeros(b[24:40]) and zeros(b[44:4096]))
    ro=4096+pad(k);end=ro+pad(r);need(len(b)==end)
    if k:need(digest(b[4096:4096+k])==IMAGE_HASH)
    if r:need(digest(b[ro:ro+r])==INIT_HASH)
    need(zeros(b[4096+k:ro]) and zeros(b[ro+r:end]))
    return {"kernel_bytes":k,"generic_ramdisk_bytes":r,"generic_ramdisk_has_minimal_init_when_present":bool(r),
            "role_layout_verified":True}
def invoke(script,*args):
    r=subprocess.run([sys.executable,"-sEB",str(script),*map(str,args)],capture_output=True,timeout=15,
                     env={"PATH":"/usr/bin:/bin","LANG":"C","LC_ALL":"C"},check=True)
    return r.stdout.decode("utf-8")
def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    for arg in ("official","base-dtb","m22-directory","out"):
        p.add_argument("--"+arg,required=True,type=Path)
    a=p.parse_args(argv)
    try:
        source=a.official.resolve(strict=True)
        head=subprocess.check_output(["git","-C",str(source),"rev-parse","HEAD"],text=True,timeout=3).strip()
        need(head==COMMIT)
        verified={}
        for f,(gh,sh) in FILES.items():
            b=read_local(source/f)
            need(digest(b)==sh and hashlib.sha1(b"blob "+str(len(b)).encode()+b"\0"+b).hexdigest()==gh)
            verified[f]=b
        dtb=read_local(a.base_dtb,DTB_LEN);need(digest(dtb)==DTB_HASH)
        previous={}
        for name,(n,h,k,r) in M22.items():
            b=read_local(a.m22_directory/name,n);need(digest(b)==h)
            previous[name]={"sha256":h,**inspect_m22(b,k,r)}
        frag=fragment_bytes();records=inspect_fragment(frag)
        a.out.mkdir(mode=0o700);out=a.out.resolve(strict=True)
        first=out/"vendor-companion.v4.fixture";fout=out/"vendor-fragment.cpio";fout.write_bytes(frag)
        with tempfile.TemporaryDirectory(prefix="aosp-package-",dir=out) as temp:
            t=Path(temp);official=t/"tool";official.mkdir()
            for f,b in verified.items():
                if f.endswith(".py"):
                    dst=official/f;dst.parent.mkdir(parents=True,exist_ok=True);dst.write_bytes(b)
            base=t/"public-base.dtb";base.write_bytes(dtb);fragment=t/"inert-fragment.cpio";fragment.write_bytes(frag)
            # Every load-address field is a format-only zero placeholder.
            # No bootconfig, board ID, product, vendor command, signature or OEM data.
            opts=["--header_version","4","--pagesize","4096","--base","0","--kernel_offset","0","--ramdisk_offset","0","--tags_offset","0","--dtb_offset","0",
                  "--dtb",base,"--ramdisk_type","PLATFORM","--ramdisk_name",FRAGMENT_NAME,"--vendor_ramdisk_fragment",fragment]
            second=t/"second.fixture";unpack=t/"unpacked";unpack.mkdir()
            invoke(official/"mkbootimg.py",*opts,"--vendor_boot",first)
            invoke(official/"mkbootimg.py",*opts,"--vendor_boot",second)
            b=read_local(first,VENDOR_LEN);need(b==read_local(second,VENDOR_LEN) and digest(b)==VENDOR_HASH)
            layout=inspect_vendor(b,dtb,frag)
            raw=invoke(official/"unpack_bootimg.py","--boot_img",first,"--out",unpack)
            need(read_local(unpack/"dtb",DTB_LEN)==dtb and read_local(unpack/"vendor_ramdisk00",FRAGMENT_LEN)==frag and read_local(unpack/"bootconfig",0)==b"")
            need(set(p.name for p in unpack.iterdir())=={"dtb","vendor_ramdisk00","bootconfig","vendor-ramdisk-by-name"})
            links=unpack/"vendor-ramdisk-by-name";need(links.is_dir() and not links.is_symlink())
            link_name="ramdisk_"+FRAGMENT_NAME;link=links/link_name;need(set(i.name for i in links.iterdir())=={link_name} and link.is_symlink() and os.readlink(link)=="../vendor_ramdisk00")
            (out/"aosp-vendor.txt").write_text(raw)
        report={"schema":"shioos.vendor-companion-format.v1","official":{"repository":REPO,"tag":TAG,"tag_object":TAG_OBJECT,"commit":COMMIT,
                "files":{f:{"git_blob":v[0],"sha256":v[1]} for f,v in FILES.items()}},
                "vendor":layout,"official_roundtrip_equal":True,"repeated_build_equal":True,"m22_exact_fixture_roles":previous,
                "profiles":{"combined":"generic kernel + generic CPIO remain together; companion has marker only",
                            "split":"generic kernel-only plus distinct generic ramdisk-only; companion has marker only"},
                "scope":{"offline_format_only":True,"no_device":True,"no_emulation":True,"not_signed":True,"no_oem_data":True,
                         "physical_compatibility_verified":False,"stock_partition_layout_verified":False,"boot_tested":False}}
        (out/"official-vendor-roundtrip.json").write_text(json.dumps(report,indent=2)+"\n")
        print(json.dumps(report,indent=2));return 0
    except (ValueError,OSError,UnicodeError,struct.error,subprocess.SubprocessError):
        print("Rejected input/source/output or failed offline vendor format proof",file=sys.stderr)
        return 2
if __name__=="__main__":raise SystemExit(main())
