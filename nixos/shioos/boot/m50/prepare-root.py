#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Assemble a new offline raw ext4 from the verified ShioOS root and matching kernel modules."""
import argparse, hashlib, json, os, pathlib, shutil, stat, subprocess, tempfile
from pathlib import Path
UPSTREAM="d66189d61f3025127b9cd5477b6e8d60dcfbd093"
ROOT_SHA="069413d0b681960bd24c0693eba78163970fe95f4ebc898fe52a6ebdfb631f17"
def sha(p):
    with p.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()
def check(x,m):
    if not x:raise ValueError(m)
def fs(p):
    with p.open("rb") as f:f.seek(1024);return f.read(1024)
def run(*args,**kw):
    return subprocess.run(args,check=True,text=True,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,**kw).stdout
def main():
    ap=argparse.ArgumentParser()
    for name in ("root","modules","image","dtb","raw","manifest"):ap.add_argument("--"+name,type=Path,required=True)
    a=ap.parse_args()
    check(sha(a.root)==ROOT_SHA,"wrong base root")
    check(not a.raw.exists() and not a.manifest.exists(),"outputs must be new")
    rels=[d for d in (a.modules/"lib/modules").iterdir() if d.is_dir()]
    check(len(rels)==1,"expected one built kernel release")
    rel=rels[0];release=rel.name
    check(release.startswith("7.4") and release.endswith("-ylp-preview"),"wrong release")
    check((rel/"modules.dep").is_file() and (rel/"modules.alias").is_file(),"missing module dependency metadata")
    members={}
    for p in sorted(rel.rglob("*")):
        if p.is_symlink():
            check(p.name in ("build","source"),"unexpected module symlink")
        elif p.is_file():
            q=p.relative_to(a.modules).as_posix()
            check(" " not in q and not p.name.startswith("."),"unexpected module path")
            members[q]={"bytes":p.stat().st_size,"sha256":sha(p)}
    check(sum(n.endswith(".ko") for n in members)>0,"no kernel modules")
    manifest={"schema":"shioos-m50-kernel-root","public_upstream":UPSTREAM,"kernel_release":release,
              "image_sha256":sha(a.image),"dtb_sha256":sha(a.dtb),
              "base_root_sha256":ROOT_SHA,"modules":members,"private_firmware_included":False}
    data=json.dumps(manifest,sort_keys=True,indent=2)+"\n"
    a.manifest.write_text(data)
    subprocess.run(["cp","--sparse=always","--reflink=auto",a.root,a.raw],check=True)
    sb=fs(a.raw);check(sb[56:58]==b"\x53\xef" and sb[120:136].rstrip(b"\0")==b"YLP-ROOTFS" and sb[104:120].hex()=="44444444444444448888888888888888","wrong ext4 identity")
    env=os.environ.copy();env["E2FSPROGS_FAKE_TIME"]="1798202796";env["LC_ALL"]="C"
    # No device access: all debugfs operations address the newly copied regular file.
    check(a.raw.is_file() and not a.raw.is_symlink(),"not a regular image")
    dirs={"/lib","/lib/modules","/opt/shio-board"}
    for n in members:
        for p in Path("/"+n).parents:
            if p.as_posix()!="/":dirs.add(p.as_posix())
    with tempfile.TemporaryDirectory(prefix="m50-root-check-") as tmp:
        d=Path(tmp);cmds=d/"commands";out=d/"out";out.mkdir()
        writes=[]
        for name in sorted(dirs,key=lambda n:(n.count("/"),n)):writes.append("mkdir "+name)
        pairs=[(a.modules/n,"/"+n) for n in members]+[(a.manifest,"/opt/shio-board/kernel-manifest.json")]
        for source,dest in pairs:writes.append(f"write {source.resolve()} {dest}")
        cmds.write_text("\n".join(writes)+"\n")
        print(run("debugfs","-w","-f",str(cmds),str(a.raw),env=env))
        checks=[]
        for i,(_,dest) in enumerate(pairs):checks.append(f"dump {dest} {out/i.__str__()}")
        cmds.write_text("\n".join(checks)+"\n")
        run("debugfs","-f",str(cmds),str(a.raw),env=env)
        for i,(source,dest) in enumerate(pairs):check(sha(out/str(i))==sha(source),"root readback: "+dest)
    print(run("e2fsck","-fn",str(a.raw),env=env))
    check(fs(a.raw)[104:136]==sb[104:136],"root identity changed")
    print("root raw bytes",a.raw.stat().st_size,"sha256",sha(a.raw),"release",release,"modules",sum(n.endswith(".ko") for n in members))
if __name__=="__main__":main()
