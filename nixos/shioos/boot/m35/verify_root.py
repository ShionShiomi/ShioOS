#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Offline validation of the *exact* private M28 raw file. No block devices/mounts."""
import argparse, hashlib, json, os, re, stat, struct, subprocess, uuid
from pathlib import Path

SIZE=2677014528
ROOT_SHA="069413d0b681960bd24c0693eba78163970fe95f4ebc898fe52a6ebdfb631f17"
ZIP_SHA="907ee0a699ebba0173b98cab4a9d54f18185d8ba0048c508fc38e4afb3e35616"
UUID="44444444-4444-4444-8888-888888888888"
TOP="/nix/store/03g549wxqi07rd96r4xv4gy2qd2m342j-nixos-system-ylp-w00-27.05pre-git"
PKG="/nix/store/68g78bby5y2m9agwc2rvi3j5phmqkma1-shioctl-actions-0.2.0"
FILES={TOP+"/init":"fef51411cbafd8256be6cc0cd4e759c90755627653bd7a324bad4c09167d3366",
       "/opt/shioos/workspace-example.json":"c4ff68063483d1943426eeb6bfb3b24d6f3d88ed1c7d3263dda06ff7d59d7c3e",
       PKG+"/libexec/shio-actions/processes.py":"03c9b3899a445d4a3b500b57a552c0fa59d9cab3a8e23dae6ab2b5f106f39f2c"}
LINKS={"/opt/shioos/bin/shioctl-actions":PKG+"/bin/shioctl-actions",
       "/nix/var/nix/gcroots/shioctl-actions":PKG,
       PKG+"/bin/shioctl-actions":"../libexec/shio-actions/shioctl-actions"}
def need(cond,msg):
    if not cond:raise ValueError(msg)
def check(root,debugfs):
    s=root.lstat()
    need(stat.S_ISREG(s.st_mode) and s.st_size==SIZE,"expected regular full-sized M28 file")
    with os.fdopen(os.open(root,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK),"rb") as fp:
        now=os.fstat(fp.fileno()); need((s.st_dev,s.st_ino)==(now.st_dev,now.st_ino),"file changed")
        need(hashlib.file_digest(fp,"sha256").hexdigest()==ROOT_SHA,"wrong full root digest")
        fp.seek(1024);sb=fp.read(1024)
        need(sb[56:58]==b"\x53\xef" and str(uuid.UUID(bytes=sb[104:120]))==UUID and sb[120:136].rstrip(b"\0")==b"YLP-ROOTFS","ext4 identity")
        # Operate on the same already-open ordinary file, not a new pathname lookup.
        def read(op):
            p=subprocess.run([debugfs,"-R",op,"/proc/self/fd/"+str(fp.fileno())],pass_fds=(fp.fileno(),),capture_output=True,timeout=10,check=True)
            need(len(p.stderr.splitlines())<=1,"debugfs failed")
            return p.stdout
        for path,digest in FILES.items():
            need(b"Type: regular" in read("stat "+path) and hashlib.sha256(read("cat "+path)).hexdigest()==digest,"installed marker differs")
        for path,dest in LINKS.items():
            info=read("stat "+path);need(b"Type: symlink" in info,"expected link")
            fast=re.search(rb'Fast link dest: "([^"\n]+)"',info)
            target=fast.group(1) if fast else read("cat "+path)
            need(target==dest.encode(),"unexpected link target")
        rows=[l.split() for l in read("cat /nix/store/5zgfb4xbbj6b9frl9ih6l60530qb7lyh-etc-fstab").decode().splitlines() if l.strip() and not l.startswith("#")]
        need(rows==[["/dev/disk/by-label/YLP-ROOTFS","/","ext4","x-initrd.mount","0","1"]],"unexpected generated fstab")
    return {"raw_sha256":ROOT_SHA,"raw_bytes":SIZE,"uuid":UUID,"label":"YLP-ROOTFS","files":FILES,"links":LINKS,"fstab_root_records":1}
if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("root",type=Path);p.add_argument("--debugfs",default="debugfs");a=p.parse_args()
    print(json.dumps(check(a.root,a.debugfs),indent=2,sort_keys=True))
