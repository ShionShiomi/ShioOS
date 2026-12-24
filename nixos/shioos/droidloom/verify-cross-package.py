#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Offline check of the ARM64 Nix repack, not framework boot or APK execution."""
import argparse, hashlib, json, os, re, stat, struct, subprocess
from pathlib import Path, PurePosixPath
p=argparse.ArgumentParser();p.add_argument("physical_store",type=Path);p.add_argument("logical_output");a=p.parse_args()
root=a.physical_store.resolve()
def need(x,m):
    if not x: raise ValueError(m)
def mapped(logical):
    q=PurePosixPath(logical);need(q.is_absolute() and q.parts[:3]==("/", "nix","store"),"not Nix store path")
    physical=root.joinpath(*q.parts[3:])
    for _ in range(32):
        if not physical.is_symlink():
            need(physical.is_relative_to(root),"escaped physical store");return physical
        t=os.readlink(physical)
        if t.startswith("/"):physical=root.joinpath(*PurePosixPath(t).parts[3:]) if t.startswith("/nix/store/") else Path(t)
        else:physical=Path(os.path.normpath(physical.parent/t))
        need(physical.is_relative_to(root),"symlink escaped store")
    raise ValueError("symlink loop")
def arch(p):
    with p.open("rb") as f: h=f.read(20)
    need(h[:6]==b"\x7fELF\x02\x01","expected 64-bit little-endian ELF")
    return struct.unpack_from("<H",h,18)[0]
def digest(p):
    with p.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()
def readelf(*x):return subprocess.check_output(["readelf",*map(str,x)],text=True)
out=mapped(a.logical_output);rows=[]
host_files=sorted((out/"bin").glob("droidloom*"))+[out/"lib/droidloom/droidloom-package-helper"]
for f in host_files:
    if not f.is_file(): continue
    with f.open("rb") as fp: magic=fp.read(4)
    if magic!=b"\x7fELF":continue
    need(arch(f)==183,"wrong host binary arch: "+f.name)
    ph=readelf("-lW",f)
    match=re.search(r"Requesting program interpreter: ([^\]]+)\]",ph)
    need(match is not None,f"no interpreter {f.name}")
    interp=match.group(1);need(interp.endswith("/lib/ld-linux-aarch64.so.1") and arch(mapped(interp))==183,"bad loader")
    dyn=readelf("-dW",f)
    needed=re.findall(r"Shared library: \[([^\]]+)\]",dyn)
    rp=re.findall(r"(?:Library rpath|Library runpath): \[([^\]]+)\]",dyn)
    libs=[]; search=[]
    for entry in rp:
        search.extend(entry.split(":"))
    search.append(str(PurePosixPath(interp).parent))
    for name in needed:
        choices=[]
        for d in search:
            if not d.startswith("/nix/store/"):continue
            lib=mapped(str(PurePosixPath(d)/name))
            if lib.is_file() and arch(lib)==183:choices.append(str(PurePosixPath(d)/name))
        need(choices,f"unresolved AArch64 {name} for {f.name}")
        libs.append({"needed":name,"resolved":choices[0]})
    rows.append({"binary":str(f.relative_to(out)),"interpreter":interp,"dependencies":libs,"sha256":digest(f)})
need(len(rows)==10,f"expected ten actual ELF host components, got {len(rows)}")
imgs={}
expected={"system.img":"7f55209f19dcad75f68e86322484b6c63a389d2b9e6a911ecec4515113644327","vendor.raw.img":"11d47d6741a1aa5d2a3955b65f4749f6218a016f8c20cb8793d791976aa74bb4"}
for f in sorted((out/"lib/droidloom/images/images").glob("*.img")):
    logical=a.logical_output+"/"+str(f.relative_to(out));q=mapped(logical)
    if not q.is_file():continue
    imgs[f.name]={"bytes":q.stat().st_size,"sha256":digest(q)}
for k,v in expected.items():need(imgs.get(k,{}).get("sha256")==v,k+" changed")
print(json.dumps({"output":a.logical_output,"elf_host_components":rows,"android_images":imgs,"physical_framework_boot":False,"apk_run":False},indent=2))
