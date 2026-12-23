#!/usr/bin/env python3
"""Build a standalone FILE for the published YLP reader; never opens a device."""
# SPDX-License-Identifier: MIT
import argparse, gzip, hashlib, io, json, os, struct, subprocess, tempfile, uuid, zipfile
from pathlib import Path
COMPONENT_SHA="92e29086d56559eff0d2c27537bec7fe6ff7710f1959870e9212eeb35238fbc6"
PARTS=[
    ("components/Image",24343040,"908c7685cd500997293eb199104ae9091a9ec19c3a0a2523ff7f82b7da638bcc"),
    ("components/kaanapali-honor-ylp-w00.dtb",118518,"2a83629b064d91b282bcf8fc582b8143200bc7a28969ab255146a4a94a2ff138"),
    ("components/firstlight-initramfs.cpio",2048,"9abe0a61055e7619a8fa267adb1cba5379ab53f2e6b78d462f43cebbbaa8df87")]
NAMES=("Image","board.dtb","initramfs.cpio.gz","cmdline")
EPOCH=1735689600
RAW="ShioOS-YLP-W00-VB-native-reader-content-NOT-FOR-FLASH.ext4"
sha=lambda b:hashlib.sha256(b).hexdigest()
def need(ok, why):
    if not ok: raise ValueError(why)
def run(cmd,cwd):
    e=os.environ.copy();e.update({"LC_ALL":"C","TZ":"UTC","SOURCE_DATE_EPOCH":str(EPOCH),"E2FSPROGS_FAKE_TIME":str(EPOCH),"MKE2FS_CONFIG":str(cwd/"mke2fs.conf")})
    return subprocess.run(cmd,cwd=cwd,env=e,check=True,stdout=subprocess.PIPE,stderr=subprocess.STDOUT).stdout
def main(archive,out,components=False):
    vals=[]
    if components:
        need(archive.is_dir() and not archive.is_symlink(),"expected a component directory")
        for name,size,digest in PARTS:
            f=archive/Path(name).name
            need(f.is_file() and not f.is_symlink() and f.stat().st_size==size,"incorrect "+f.name)
            data=f.read_bytes();need(sha(data)==digest,"component digest mismatch: "+f.name);vals.append(data)
        cfg=archive/"kernel.config"
        need(cfg.is_file() and not cfg.is_symlink() and cfg.stat().st_size<=2048*1024,"invalid kernel.config")
        conf=cfg.read_bytes().splitlines()
    else:
        need(archive.is_file() and not archive.is_symlink() and archive.stat().st_size==7258071, "wrong component input")
        blob=archive.read_bytes();need(sha(blob)==COMPONENT_SHA,"incorrect component ZIP SHA-256")
        with zipfile.ZipFile(io.BytesIO(blob)) as z:
            for path,size,digest in PARTS:
                need(z.namelist().count(path)==1 and z.getinfo(path).file_size==size,"bad source entry")
                data=z.read(path);need(sha(data)==digest, "bad component digest");vals.append(data)
            conf=z.read("source/kernel.config").splitlines()
    need(all(x in conf for x in [b"CONFIG_RD_GZIP=y",b"CONFIG_BLK_DEV_INITRD=y",b"CONFIG_BINFMT_ELF=y"]),"missing initrd support")
    kernel,dt,rd=vals
    off,extent,flags=struct.unpack_from("<QQQ",kernel,8)
    need(kernel[56:60]==b"ARM\x64" and off==0 and len(kernel)<=extent<=32*1024*1024 and flags==10,"not within native reader Image ABI")
    need(dt[:4]==b"\xd0\x0d\xfe\xed" and struct.unpack_from(">I",dt,4)[0]==len(dt)<=256*1024,"board DTB extent mismatch")
    mem=io.BytesIO()
    with gzip.GzipFile(filename="",fileobj=mem,mode="wb",mtime=0,compresslevel=9) as gz: gz.write(rd)
    data=(kernel,dt,mem.getvalue(),b"rdinit=/init ro loglevel=7\n")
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
    manifest={"schema":"shioos-ylp-native-content-v1","purpose":"offline reader content only; no GPT, control DT, authorized selection or device packaging","fs_uuid":str(ident),"raw":{"file":RAW,"bytes":len(raw),"sha256":sha(raw)},"files":records,"kernel_header":{"file_bytes":len(kernel),"memory_extent_bytes":extent,"flags":flags},"source_archive_sha256":None if components else COMPONENT_SHA}
    (out/"manifest.json").write_text(json.dumps(manifest,indent=2,sort_keys=True)+"\n")
    print(manifest["raw"]["sha256"],RAW)
if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--components",action="store_true",help="input is a directory with the three digest-locked files and kernel.config instead of the exact original ZIP");p.add_argument("input",type=Path);p.add_argument("new_output_directory",type=Path)
    a=p.parse_args();main(a.input,a.new_output_directory,a.components)
