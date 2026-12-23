"""Verify pinned inert 7.4 module data from the ordinary generic 6.18 guest."""
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import struct
import subprocess
import sys

BOARD_RELEASE="7.4.0-ylp-preview"
GENERIC_RELEASE="6.18.68"
LOCK_SHA="705665eb21ab76af993c12c31c7b3afbc66975cf1a962286700dcea753f0c90f"
DATA=Path("/etc/shio/board-modules")
KMOD=Path("/run/current-system/sw/bin/modprobe")
SIDECAR=Path("/mnt/shio-m6")
LOCK=SIDECAR/"board-module-lock.json"
META={"modules.builtin","modules.builtin.modinfo","modules.order"}
# Each index digest is from the already verified public board manifest.
DEP_SHA={'modules.dep': 'c0207006d2236b09f62a032f1b5ec87da14164d955cee2920cd1b30ae5477747', 'modules.dep.bin': 'c7ba1254e30385712091b3e4f731be4a380d457a97df3da7fa58472bf62ef85a'}
PATH=re.compile(r"(?:kernel|updates)/[A-Za-z0-9_./+-]+\.ko")
H=re.compile(r"[0-9a-f]{64}")


def require(ok,kind):
    if not ok:
        raise ValueError(kind)


def module_name(path):
    return Path(path).stem.replace("-","_")


def module_paths(meta):
    require(isinstance(meta,dict) and len(meta)==36,"module inventory size")
    names=set()
    for route,h in meta.items():
        p=Path(route)
        require(len(route)<240 and PATH.fullmatch(route) and
                all(k not in {".",".."} for k in p.parts)
                and re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_-]*",p.stem)
                and isinstance(h,str) and H.fullmatch(h),"invalid module reference")
        names.add(module_name(route))
    require(len(names)==36,"ambiguous module names")
    return names


def load_lock(path):
    require(path.is_file() and not path.is_symlink() and 0<path.stat().st_size<32768,"lock file")
    b=path.read_bytes()
    require(hashlib.sha256(b).hexdigest()==LOCK_SHA,"lock hash")
    x=json.loads(b)
    require(x.get("schema")==1 and x.get("release")==BOARD_RELEASE,"lock identity")
    module_paths(x["modules"])
    require(set(x["metadata"])==META and all(H.fullmatch(v) for v in x["metadata"].values()),"index inventory")
    return x


def inventory(root,meta,index_expected):
    """Read only regular ext4 Data, not host or guest /lib/modules."""
    box=root.resolve(strict=True)
    fs=box/"lib"/"modules"/BOARD_RELEASE
    require(fs.resolve(strict=True)==fs,"index directory escape")
    have={p.relative_to(fs).as_posix() for p in fs.rglob("*.ko")}
    require(have==set(meta),"module inventory mismatch")
    for rel,h in {**meta,**index_expected}.items():
        p=fs/rel
        require(p.resolve(strict=True)==p and p.is_file() and 0<p.stat().st_size<8*2**20,
                "linked or oversized module data")
        b=p.read_bytes()
        require(hashlib.sha256(b).hexdigest()==h,"module/index SHA mismatch")
        if rel.endswith(".ko"):
            require(len(b)>=64 and b[:7]==bytes.fromhex("7f454c46020101")
                    and struct.unpack_from("<HH",b,16)==(1,183),"wrong module ELF")
    return fs, dependency_table((fs/"modules.dep").read_text(),set(meta))


def dependency_table(text,paths):
    deps={}
    for line in text.splitlines():
        k,sep,v=line.partition(":")
        d=v.split()
        require(sep and k in paths and k not in deps and set(d)<=paths-{k}
                and len(set(d))==len(d),"invalid textual dependency mapping")
        deps[k]=set(d)
    require(set(deps)==paths,"incomplete textual dependency mapping")
    return deps


def parse_display(text,tree):
    found=set()
    for line in text.splitlines():
        x=line.split()
        if x[:1]==["builtin"] and len(x)==2:
            continue
        require(len(x)==2 and x[0]=="insmod","unexpected lookup record")
        # The word insmod is a label emitted by --show-depends, not executed.
        p=Path(x[1]).relative_to(tree).as_posix()
        require(PATH.fullmatch(p) and p not in found,"wrong indexed module path")
        found.add(p)
    return found


def read_proc():
    status={a:b.strip() for a,b in (x.split(":",1) for x in
             Path("/proc/self/status").read_text().splitlines() if ":" in x)}
    require(os.uname().machine=="aarch64" and os.uname().release==GENERIC_RELEASE
            and SIDECAR.is_mount() and Path("/etc/shio/desktop").read_text()=="denial\n","not the declared guest")
    require(os.getuid()==os.geteuid()==os.getgid()==os.getegid()==15008
            and status.get("NoNewPrivs")=="1"
            and all(int(status[k],16)==0 for k in ("CapBnd","CapEff","CapPrm")),"privilege mismatch")
    for active in (Path("/run/current-system/kernel-modules"),Path("/lib/modules")/BOARD_RELEASE):
        require(not active.exists() and not active.is_symlink(),"unexpected active module tree")
    return {line.split(maxsplit=1)[0] for line in Path("/proc/modules").read_text().splitlines() if line}


def run(phase):
    require(phase in {"pre","post"},"invalid phase")
    loaded=read_proc()
    k=load_lock(LOCK)
    names=module_paths(k["modules"])
    require(not (names&loaded),"board-named modules in running kernel table")
    require(DATA.is_symlink(),"inactive directory is not the system-defined link")
    storage=DATA.resolve(strict=True)
    require(re.fullmatch(r"/nix/store/[0-9a-z]{32}-ylp-7\.4\.0-inactive-module-data",str(storage)),
            "inactive store path mismatch")
    lookups=0
    if phase=="pre":
        fs,deps=inventory(storage,k["modules"],{**k["metadata"],**DEP_SHA})
        require(KMOD.is_file(),"no installed kmod")
        with KMOD.open("rb") as f:
            header=f.read(20)
        require(header[:7]==bytes.fromhex("7f454c46020101")
                and struct.unpack_from("<H",header,18)[0]==183,"not the guest ARM64 kmod")
        for rel in sorted(deps):
            command=[str(KMOD),"--show-depends","-C","/dev/null","-d",str(storage),
                     "-S",BOARD_RELEASE,Path(rel).stem]
            output=subprocess.run(command,check=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
                                  text=True,timeout=5,env={"LC_ALL":"C"})
            require(parse_display(output.stdout,fs)=={rel,*deps[rel]},"binary index disagrees with text")
            lookups+=1
        require(not (read_proc()&names),"board-named modules appeared during read-only query")
    return dict(phase=phase,active_kernel=GENERIC_RELEASE,data_kernel=BOARD_RELEASE,
                inventory_verified=36 if phase=="pre" else 0,lookups=lookups,
                no_board_named_modules_loaded=True,active_board_tree_absent=True,
                uid=15008,cap_eff=0,cap_prm=0,cap_bnd=0,no_new_privs=True,lock_sha256=LOCK_SHA)


if __name__=="__main__":
    try:
        print("M11_BOARD_MODULES="+json.dumps(run(sys.argv[1]),sort_keys=True,separators=(",",":")),flush=True)
    except (IndexError,KeyError,OSError,ValueError,struct.error,subprocess.SubprocessError) as e:
        # Do not forward a loader command or guest file path into evidence.
        print("M11_BOARD_CHECK_FAILED="+type(e).__name__,flush=True)
        sys.exit(2)
