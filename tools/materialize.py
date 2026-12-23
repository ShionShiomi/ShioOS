#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Recreate an exact ShioOS source tree from a local, pinned public Git checkout."""
import argparse
import ctypes
import errno
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
from pathlib import Path, PurePosixPath

BASE_COMMIT = "c6bf51e1ded9ea01f52603c53eafcf8168aa91c7"
PUBLIC_ROOT = Path(__file__).resolve().parent.parent
HEX = re.compile(r"^[0-9a-f]{40}$")
MODES = {b"100644": 0o644, b"100755": 0o755}
GLUE = {".github/workflows/main.yml", "nixos/default.nix", "nixos/shioos/module.nix"}
MAX_FILES = 20000
MAX_BLOB = 64 * 1024 * 1024
MAX_TOTAL = 512 * 1024 * 1024
MAX_PATCH = 2 * 1024 * 1024

class ReproductionError(ValueError):
    pass

def need(ok,why):
    if not ok: raise ReproductionError(why)

def path_parts(rel):
    need(type(rel) is str and rel and not rel.startswith(("/", "-")) and
         "\\" not in rel and ":" not in rel and
         all(ord(c)>=32 and ord(c)!=127 for c in rel),
         "unsafe source path")
    p=PurePosixPath(rel)
    need(p.parts and p.as_posix()==rel and all(x not in (".","..") and x.casefold()!=".git" for x in p.parts),
         "noncanonical source path")
    return p.parts

def object_id(s):
    need(type(s) is str and HEX.fullmatch(s),"invalid Git object id")
    return s

def absolute_directory(value):
    # Require ordinary real paths, not symlink aliases.
    p=Path(os.path.abspath(value))
    need(p.is_dir() and p.resolve(strict=True)==p,"expected real directory")
    return p

def source_file(root,rel):
    p=root.joinpath(*path_parts(rel))
    need(p.resolve(strict=True)==p and stat.S_ISREG(p.lstat().st_mode),"linked/nonregular source path")
    need(p.stat().st_size<=MAX_BLOB,"source file exceeds limit")
    return p

def git_env():
    e={k:v for k,v in os.environ.items() if not k.startswith("GIT_")}
    e.update({"GIT_CONFIG_NOSYSTEM":"1","GIT_CONFIG_GLOBAL":os.devnull,"GIT_ATTR_NOSYSTEM":"1",
              "GIT_NO_REPLACE_OBJECTS":"1","GIT_OPTIONAL_LOCKS":"0","GIT_TERMINAL_PROMPT":"0",
              "GIT_NO_LAZY_FETCH":"1","GIT_ALLOW_PROTOCOL":"","LC_ALL":"C"})
    return e

def git(cwd,*args,data=None,check=True):
    executable=shutil.which("git")
    need(executable is not None,"local Git executable required")
    r=subprocess.run([executable,"--no-replace-objects","--no-optional-locks",
          "-c","core.hooksPath="+os.devnull,"-c","protocol.allow=never",
          "-c","core.autocrlf=false","-c","core.attributesFile="+os.devnull,
          "-c","core.fsmonitor=false","-c","submodule.recurse=false",
          *args],cwd=cwd,input=data,capture_output=True,env=git_env(),timeout=120)
    if check:need(r.returncode==0,"local Git operation failed: "+args[0])
    return r.stdout if check else r

def under(p, root):
    return p==root or root in p.parents

def ensure_outside_git(parent):
    for p in (parent,*parent.parents):
        need(not os.path.lexists(p/".git"),"target is inside a Git checkout")
    need(git(parent,"rev-parse","--git-dir",check=False).returncode!=0,
         "target is inside a Git repository")

def manifest(public,edition):
    p=source_file(public,"source-manifest.json")
    need(p.stat().st_size<=1024*1024,"manifest exceeds limit")
    def distinct(items):
        out={}
        for k,v in items:
            need(k not in out,"duplicate manifest field");out[k]=v
        return out
    m=json.loads(p.read_bytes(),object_pairs_hook=distinct)
    need(type(m) is dict and m.get("base_commit")==BASE_COMMIT,
         "unexpected public base commitment")
    bt=object_id(m["base_tree"]);eds=m["editions"]
    need(type(eds) is dict and edition in eds and edition in ("m19","current"),
         "unknown source edition")
    row=eds[edition];tree=object_id(row["tree"]);overlays=row["overlay"]
    need(type(overlays) is list and len(overlays)<=MAX_FILES,"invalid overlay inventory")
    names=set()
    for n in overlays:
        parts=path_parts(n)
        need(len(parts)>=3 and parts[:2]==("nixos","shioos") and n not in names,
             "invalid or duplicate overlay path")
        names.add(n)
    need(("nixos/shioos/module.nix" in names)==(edition=="current"),
         "edition module overlay rule mismatch")
    patch=row["patch"];need(patch==f"reproduction/{edition}-glue.patch","unexpected edition patch route")
    return bt,tree,overlays,patch

def write_blob(target,rel,data,mode):
    p=target.joinpath(*path_parts(rel))
    p.parent.mkdir(parents=True,exist_ok=True)
    need(not p.exists() or (p.is_file() and not p.is_symlink()),"file/directory overlay collision")
    with p.open("wb") as f:f.write(data)
    p.chmod(mode)

def checkout_base(checkout,stage,base_tree):
    root=git(checkout,"rev-parse","--show-toplevel").decode("utf-8").strip()
    need(Path(root)==checkout,"input must be the checkout root")
    actual=git(checkout,"rev-parse",BASE_COMMIT+"^{tree}").decode("ascii").strip()
    need(actual==base_tree,"fixed base tree mismatch")
    raw=git(checkout,"ls-tree","-r","-z","--full-tree",BASE_COMMIT)
    entries=raw.split(b"\0")
    need(entries[-1]==b"" and 0<len(entries)-1<=MAX_FILES,"invalid original tracked inventory")
    total=0;seen=set()
    for entry in entries[:-1]:
        head,sep,name=entry.partition(b"\t")
        need(sep and len(head.split())==3,"bad tracked tree entry")
        mode,typ,oid=head.split()
        need(mode in MODES and typ==b"blob","original tree includes symlink/submodule or unknown mode")
        rel=name.decode("utf-8");path_parts(rel)
        need(rel not in seen,"duplicate tracked path");seen.add(rel)
        blob=object_id(oid.decode("ascii"))
        length=int(git(checkout,"cat-file","-s",blob).decode("ascii"))
        need(0<=length<=MAX_BLOB and total+length<=MAX_TOTAL,"original blob exceeds limit")
        data=git(checkout,"cat-file","blob",blob)
        need(len(data)==length and git_hash(b"blob",data).hex()==blob,"original object bytes mismatch")
        write_blob(stage,rel,data,MODES[mode]);total+=length

def overlay_files(public,stage,names):
    total=0
    for rel in names:
        p=source_file(public,rel);mode=stat.S_IMODE(p.stat().st_mode)
        data=p.read_bytes();total+=len(data)
        need(total<=MAX_TOTAL,"overlay exceeds limit")
        write_blob(stage,rel,data,0o755 if mode&0o111 else 0o644)

def apply_glue(public,stage,rel):
    p=source_file(public,rel);need(p.stat().st_size<=MAX_PATCH,"patch exceeds limit")
    patch=p.read_bytes()
    if not patch.strip():return []
    # Require exact ordinary zero-context Git diff file paths. No binary or
    # rename syntax, no path escape, no symlink/submodule mode.
    for line in patch.splitlines():
        if line.startswith(b"diff --git "):
            try: parts=line.decode("utf-8").split(" ")
            except UnicodeError:raise ReproductionError("nonstandard glue header") from None
            need(len(parts)==4 and parts[2].startswith("a/") and parts[3].startswith("b/") and
                 parts[2][2:]==parts[3][2:] and parts[2][2:] in GLUE,"unexpected glue patch path")
        elif line.startswith((b"old mode ",b"new mode ",b"new file mode ",b"deleted file mode ")):
            need(line.split()[-1] in MODES,"unsupported glue mode")
        elif line.startswith((b"rename from ",b"rename to ",b"copy from ",b"copy to ",b"GIT binary patch")):
            raise ReproductionError("unsupported glue patch operation")
    args=("apply","--unidiff-zero","--whitespace=nowarn")
    stats=git(stage,*args,"--numstat","-z","-",data=patch)
    rows=stats.split(b"\0");need(rows[-1]==b"" and 0<len(rows)-1<=len(GLUE),"invalid glue patch inventory")
    names=[]
    for row in rows[:-1]:
        fields=row.split(b"\t")
        need(len(fields)==3 and fields[0].isdigit() and fields[1].isdigit(),"nontext glue patch")
        name=fields[2].decode("utf-8")
        need(name in GLUE and name not in names,"unexpected or repeat glue patch path");names.append(name)
    git(stage,*args,"--check","-",data=patch)
    git(stage,*args,"-",data=patch)
    return names

def git_hash(typ,data):
    return hashlib.sha1(typ+b" "+str(len(data)).encode("ascii")+b"\0"+data).digest()

def tree_id(root):
    count=0;total=0
    def walk(directory):
        nonlocal count,total
        rows=[]
        for p in directory.iterdir():
            name=p.name;path_parts(name)
            mode=p.lstat().st_mode
            if stat.S_ISDIR(mode):
                sub,empty=walk(p)
                if not empty:rows.append((name.encode("utf-8")+b"/",b"40000",name.encode("utf-8"),sub))
            else:
                need(stat.S_ISREG(mode),"generated tree has nonregular file")
                size=p.stat().st_size;count+=1;total+=size
                need(count<=MAX_FILES and size<=MAX_BLOB and total<=MAX_TOTAL,"generated tree exceeds limit")
                # Git recognizes only executable vs nonexecutable.
                fm=b"100755" if mode&0o111 else b"100644"
                data=p.read_bytes()
                rows.append((name.encode("utf-8"),fm,name.encode("utf-8"),git_hash(b"blob",data)))
        content=b"".join(mode+b" "+name+b"\0"+oid for _,mode,name,oid in sorted(rows))
        return git_hash(b"tree",content),not rows
    digest,_=walk(root)
    return digest.hex()

def rename_noreplace(src,dst):
    # Linux does not let renameat2 overwrite an existing target, even an empty
    # directory. On unsupported OS/filesystems fail closed rather than clobber.
    lib=ctypes.CDLL(None,use_errno=True)
    rename=getattr(lib,"renameat2",None)
    need(rename is not None,"atomic no-replace rename unavailable")
    rename.argtypes=[ctypes.c_int,ctypes.c_char_p,ctypes.c_int,ctypes.c_char_p,ctypes.c_uint]
    rename.restype=ctypes.c_int
    if rename(-100,os.fsencode(src),-100,os.fsencode(dst),1)!=0:
        code=ctypes.get_errno()
        if code==errno.EEXIST:raise ReproductionError("output already exists")
        raise ReproductionError("atomic no-replace output publication failed")

def materialize(checkout,output,edition,public_root=PUBLIC_ROOT):
    checkout=absolute_directory(checkout);public=absolute_directory(public_root)
    target=Path(os.path.abspath(output));parent=absolute_directory(target.parent)
    need(not os.path.lexists(target),"output already exists")
    need(not under(target,checkout) and not under(target,public),"output overlaps an input tree")
    ensure_outside_git(parent)
    base_tree,expected, overlays,patch=manifest(public,edition)
    # Private sibling staging. Failed verification removes only our new temp
    # directory, never an existing input, target or checkout.
    with tempfile.TemporaryDirectory(prefix=".shioos-materialize-",dir=parent) as tmp:
        stage=Path(tmp)
        checkout_base(checkout,stage,base_tree)
        need(tree_id(stage)==base_tree,"exported original tree mismatch")
        overlay_files(public,stage,overlays)
        names=apply_glue(public,stage,patch)
        got=tree_id(stage);need(got==expected,"generated edition tree mismatch")
        stage.chmod(0o755)
        rename_noreplace(stage,target)
    return {"edition":edition,"base_commit":BASE_COMMIT,"base_tree":base_tree,"verified_tree":expected,
            "overlays":len(overlays),"glue_files":len(names),"git_metadata_in_output":False}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--base","--upstream",dest="base",required=True,type=Path)
    p.add_argument("--edition",choices=("m19","current"),required=True)
    p.add_argument("--out","--output",dest="out",required=True,type=Path)
    a=p.parse_args()
    print(json.dumps(materialize(a.base,a.out,a.edition),indent=2))
if __name__=="__main__":
    try:main()
    except (OSError,ValueError,KeyError,TypeError,UnicodeError,subprocess.TimeoutExpired) as e:
        print("REJECT: "+str(e),file=sys.stderr);sys.exit(2)
