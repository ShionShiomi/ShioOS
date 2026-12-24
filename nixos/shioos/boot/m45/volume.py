#!/usr/bin/env python3
"""Build a standalone FILE for the published YLP reader; never opens a device."""
# SPDX-License-Identifier: MIT
import argparse, gzip, hashlib, io, json, os, struct, subprocess, tempfile, uuid, zipfile
from pathlib import Path
COMPONENT_SHA=None
NAMES=("Image","board.dtb","initramfs.cpio.gz","cmdline")
PINS=[
    "baec186bb7cbb79abcfedc0579895796822ae040ca905b20517dd00d4d897a88",
    "2a83629b064d91b282bcf8fc582b8143200bc7a28969ab255146a4a94a2ff138",
    "af60aefa98039ba8a152dfb2149013cf751588b1c905f52f36afdf770538d31e",
    None,
]
EPOCH=1735689600
RAW="ShioOS-M45-M41-boot-volume.ext4"
sha=lambda b:hashlib.sha256(b).hexdigest()
def need(ok, why):
    if not ok: raise ValueError(why)
def run(cmd,cwd):
    e=os.environ.copy();e.update({"LC_ALL":"C","TZ":"UTC","SOURCE_DATE_EPOCH":str(EPOCH),"E2FSPROGS_FAKE_TIME":str(EPOCH),"MKE2FS_CONFIG":str(cwd/"mke2fs.conf")})
    return subprocess.run(cmd,cwd=cwd,env=e,check=True,stdout=subprocess.PIPE,stderr=subprocess.STDOUT).stdout
def main(archive,out,components=False):
    need(archive.is_dir() and not archive.is_symlink(),"source directory")
    data=tuple((archive/n).read_bytes() for n in NAMES)
    need(all(PINS[i] is None or sha(b)==PINS[i] for i,b in enumerate(data)), "pinned data")
    kernel,dt,rd,cmd=data
    need(cmd==b"shio.install=ylp-single-v1 fstab=no systemd.gpt_auto=0 console=tty0 loglevel=7\n","unexpected cmdline")
    off,extent,flags=struct.unpack_from("<QQQ",kernel,8)
    need(kernel[56:60]==b"ARM\x64" and off==0 and len(kernel)<=extent<=32*1024*1024 and flags==10,"invalid native reader image")
    need(dt[:4]==b"\xd0\x0d\xfe\xed" and struct.unpack_from(">I",dt,4)[0]==len(dt)<=256*1024,"invalid board DTB")
    need(rd[:2]==b"\x1f\x8b" and gzip.decompress(rd).startswith(b"070701"),"initramfs format")
    records={n:{"bytes":len(b),"sha256":sha(b)} for n,b in zip(NAMES,data)}
    ident=uuid.uuid5(uuid.NAMESPACE_URL,"https://github.com/ShionShiomi/ShioOS/volume/offline/"+sha(json.dumps(records,sort_keys=True).encode()))
    out=out.resolve();out.mkdir(exist_ok=False)
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        wd=Path(tmp)
        (wd/"mke2fs.conf").write_text("[defaults]\nbase_features = filetype,extent,sparse_super,large_file\n")
        for n,b in zip(NAMES,data):
            (wd/n).write_bytes(b);os.chmod(wd/n,0o644);os.utime(wd/n,(EPOCH,EPOCH))
        vol=wd/"volume";vol.touch(mode=0o600)
        with vol.open("r+b") as f:f.truncate(4096*16384)
        run(["mke2fs","-q","-F","-t","ext4","-b","4096","-I","256","-N","256","-m","0","-U",str(ident),"-O","none,filetype,extent,sparse_super,large_file","-E","lazy_itable_init=0,root_owner=0:0,hash_seed="+str(ident),"volume","16384"],wd)
        cmds=[]
        for n in NAMES: cmds.append("write "+n+" /"+n)
        for n in ["/","/lost+found"]+["/"+n for n in NAMES]:
            for field in ["atime","ctime","mtime","crtime"]:cmds.append(f"set_inode_field {n} {field} @{EPOCH}")
            for field in ["uid","gid"]:cmds.append(f"set_inode_field {n} {field} 0")
        (wd/"commands").write_text("\n".join(cmds)+"\n")
        run(["debugfs","-w","-f","commands","volume"],wd)
        fsck=run(["e2fsck","-fn","volume"],wd)
        for n,b in zip(NAMES,data):
            run(["debugfs","-R",f"dump /{n} out-{n}","volume"],wd)
            need((wd/("out-"+n)).read_bytes()==b,"ext4 roundtrip mismatch "+n)
        raw=vol.read_bytes();s=raw[1024:2048];u16=lambda o:struct.unpack_from("<H",s,o)[0];u32=lambda o:struct.unpack_from("<I",s,o)[0]
        need((len(raw),u16(56),u16(58),u32(4),u32(24),u16(88),u32(92),u32(96),u32(100),s[104:120])==
             (67108864,0xef53,1,16384,2,256,0,0x42,3,ident.bytes),"strict native reader ext4 superblock mismatch")
        os.rename(vol,out/RAW)
        (out/"fsck.txt").write_bytes(fsck)
    manifest={"schema":"shioos-ylp-native-content-v1","purpose":"M32/M41 matched Linux content volume, requires actual recovery_a GPT selection and matching loader; do not flash independently","fs_uuid":str(ident),"raw":{"file":RAW,"bytes":len(raw),"sha256":sha(raw)},"files":records,"kernel_header":{"file_bytes":len(kernel),"memory_extent_bytes":extent,"flags":flags},"source_archive_sha256":None if components else COMPONENT_SHA}
    (out/"manifest.json").write_text(json.dumps(manifest,indent=2,sort_keys=True)+"\n")
    print(manifest["raw"]["sha256"],RAW)
if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--components",action="store_true",help="input is a directory with the three digest-locked files and kernel.config instead of the exact original ZIP");p.add_argument("input",type=Path);p.add_argument("new_output_directory",type=Path)
    a=p.parse_args();main(a.input,a.new_output_directory,a.components)
