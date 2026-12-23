"""Strict data-only intake for the M16 public module closure; never loads modules."""
import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import struct

RELEASE = "7.4.0-ylp-preview"
PIN = "911e9d3f1aacd0346c3b9f434fb3d64266c3364e"
PUBLIC_LOCK_SHA = "705665eb21ab76af993c12c31c7b3afbc66975cf1a962286700dcea753f0c90f"
CONTRACT_SHA = "8131dad48c45c6805300fde862f7d358db0be2fcb68a5248f678518ec23bda5d"
INDEX = re.compile(r"modules\.[a-z.]+\Z")
MODULE = re.compile(r"(?:kernel|updates)/[A-Za-z0-9_/+.-]+\.ko\Z")
HEX = re.compile(r"[a-f0-9]{64}\Z")


def need(ok, why):
    if not ok:
        raise ValueError(why)


def digest(p):
    with p.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def plain(p, maxsize=8*1024*1024):
    s = p.lstat()
    need(stat.S_ISREG(s.st_mode) and 0<s.st_size<=maxsize, "not bounded regular data")
    return s


def dependencies(lines, modules):
    ds={}
    for line in lines:
        name, sep, tail=line.partition(":")
        names=tail.split()
        need(sep and name in modules and name not in ds and len(names)==len(set(names))
             and set(names)<=set(modules)-{name},"invalid module dependency graph")
        ds[name]=names
    need(set(ds)==set(modules),"incomplete module dependency graph")
    return ds


def verify(root, published_lock, m16_contract):
    root = Path(root)
    need(root.is_dir() and not root.is_symlink(), "data root is not a real directory")
    root=root.resolve(strict=True)
    lk, c = Path(published_lock), Path(m16_contract)
    plain(lk,32768)
    plain(c,32768)
    need(digest(lk)==PUBLIC_LOCK_SHA, "old and renewed source inventories disagree")
    need(digest(c)==CONTRACT_SHA, "M16 module and offline index evidence changed")
    old = json.loads(lk.read_text("utf-8"))
    contract = json.loads(c.read_text("utf-8"))
    need(old["schema"]==1 and old["release"]==RELEASE,"historical inventory schema mismatch")
    need(contract.get("schema")=="shioos.m17.m16-inactive-module-contract.v1" and
         contract["upstream"]==PIN and contract["release"]==RELEASE and
         contract["module_source_lock_sha256"]==PUBLIC_LOCK_SHA,"candidate provenance mismatch")
    modules=old["modules"]
    idx=contract["indices"]
    need(len(modules)==36 and len(idx)==14 and len({Path(n).stem.replace("-","_") for n in modules})==36,
         "unexpected inventory count")
    for key, d in modules.items():
        pp=PurePosixPath(key)
        need(MODULE.fullmatch(key) and all(x not in {".",".."} for x in pp.parts)
             and str(pp)==key and HEX.fullmatch(d), "invalid module lock entry")
    for name, entry in idx.items():
        need(INDEX.fullmatch(name) and set(entry)=={"bytes","sha256"}
             and type(entry["bytes"]) is int and 0<entry["bytes"]<1024**2 and
             HEX.fullmatch(entry["sha256"]),"invalid index lock entry")
    need(all(idx[n]["sha256"]==h for n,h in old["metadata"].items()),
         "old and renewed metadata inventory disagree")
    fs=root/"lib/modules"/RELEASE
    need(fs.resolve(strict=True)==fs and fs.is_dir(),"unexpected data-tree ancestry")
    allowed={fs/n for n in set(modules)|set(idx)}
    wanted_dirs={root}
    for p in allowed:
        d=p.parent
        while d!=root:
            wanted_dirs.add(d)
            d=d.parent
    seen=set()
    for current, dirs, files in os.walk(root,followlinks=False):
        p=Path(current)
        for d in dirs:
            ch=p/d
            need(ch in wanted_dirs and stat.S_ISDIR(ch.lstat().st_mode),"unexpected directory or link")
        for n in files:
            ch=p/n
            need(ch in allowed and ch not in seen,"unexpected non-module content")
            plain(ch)
            seen.add(ch)
    need(seen==allowed,"module data are incomplete")
    for name,want in modules.items():
        p=fs/name
        with p.open("rb") as f:
            h=f.read(64)
        need(h[:7]==bytes.fromhex("7f454c46020101") and struct.unpack_from("<HH",h,16)==(1,183),
             "not an ARM64 ELF relocatable")
        need(digest(p)==want,"module digest mismatch: "+name)
    for n,entry in idx.items():
        p=fs/n
        need(p.stat().st_size==entry["bytes"] and digest(p)==entry["sha256"],"index digest mismatch: "+n)
    table=dependencies((fs/"modules.dep").read_text("ascii").splitlines(),modules)
    expected=contract["dependency_table"]
    # modules.dep byte ordering is already locked by its exact digest above.
    # A separately collected dependency report need not choose that same order.
    need(table.keys()==expected.keys() and all(len(expected[k])==len(table[k])
         and set(expected[k])==set(table[k]) for k in table),
         "renewed binary provenance does not match textual relation")
    return {"scope":"passive data only","modules":36,"index_files":14,"dependency_rows":len(table),
            "public_source":PIN,"release":RELEASE,"lock_sha256":PUBLIC_LOCK_SHA,
            "no_kernel_or_device_assets_in_input":True}


if __name__ == "__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,required=True)
    p.add_argument("--published",type=Path,required=True)
    p.add_argument("--candidate",type=Path,required=True)
    a=p.parse_args()
    print(json.dumps(verify(a.root,a.published,a.candidate),sort_keys=True))
