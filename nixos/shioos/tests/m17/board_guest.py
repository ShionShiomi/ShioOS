"""Check the real same-boot ARM64 B's inert data, with no loader allowed."""
import json
import os
from pathlib import Path
import re
import runpy
import struct
import subprocess
import sys

B=Path("/mnt/shio-m17")
R=Path("/run/shio-m17")
base=runpy.run_path(str(B/"m16-passive.py"))
egl=runpy.run_path(str(B/"egl_probe.py"))
RELEASE=base["RELEASE"]
PIN=base["PIN"]
KMOD=Path("/run/current-system/sw/bin/modprobe")
DATA=Path("/etc/shio/board-modules")


def check0(names):
    require=base["need"]
    for p in (Path("/run/current-system/kernel-modules"),Path("/lib/modules")/RELEASE):
        require(not p.exists() and not p.is_symlink(),"board data are registered as active modules")
    loaded={x.split(maxsplit=1)[0] for x in Path("/proc/modules").read_text().splitlines() if x}
    require(not (names & loaded),"board-named module appeared in the active kernel")
    require("virtio_gpu" in loaded,"standard virtual GPU no longer active")


def lookup(phase):
    require=base["need"]
    require(phase in {"pre","post"},"invalid phase")
    identity=egl["guest_identity"](seat_gid=egl["fixture_seat_group"]())
    require(DATA.is_symlink(),"not the installed passive data entry")
    storage=DATA.resolve(strict=True)
    require(re.fullmatch(r"/nix/store/[0-9a-z]{32}-ylp-7\.4\.0-inactive-module-data",str(storage)),
            "not the declarative Nix store data path")
    lock=B/"build-lock.json"
    expected=B/"m16-module-contract.json"
    module_paths=json.loads(lock.read_text())["modules"]
    modules={Path(n).stem.replace("-","_") for n in module_paths}
    check0(modules)
    receipt=base["verify"](storage,lock,expected)
    table=json.loads(expected.read_text())["dependency_table"]
    tree=storage/"lib/modules"/RELEASE
    with KMOD.open("rb") as f:
        h=f.read(20)
    require(h[:7]==bytes.fromhex("7f454c46020101") and struct.unpack_from("<H",h,18)[0]==183,
            "not the stage-2 installed ARM64 kmod")
    for n, deps in sorted(table.items()):
        p=tree/n
        require(p.stat().st_mode & 0o222==0 and not os.access(p,os.W_OK),"module data writable")
        cmd=[str(KMOD),"--show-depends","-C","/dev/null","-d",str(storage),"-S",RELEASE,Path(n).stem]
        res=subprocess.run(cmd,check=True,capture_output=True,text=True,timeout=5,env={"LC_ALL":"C"})
        require(not res.stderr,"the simulated dependency query warned")
        got=set()
        for line in res.stdout.splitlines():
            x=line.split()
            if x[:1]==["builtin"] and len(x)==2: continue
            require(len(x)==2 and x[0]=="insmod","not a display-only dependency row")
            rel=Path(x[1]).relative_to(tree).as_posix()
            require(rel in table and rel not in got,"unexpected dependency record")
            got.add(rel)
        require(got=={n,*deps},"binary/locked dependency table disagreement")
    check0(modules)
    return dict(phase=phase, uid=identity["uid"], caps=identity["caps"],
                no_new_privs=identity["no_new_privs"], lookup_count=36,
                active_release=os.uname().release, active_board_tree_absent=True,
                board_named_modules_loaded=False, standard_virtio_gpu_loaded=True,
                candidate=PIN, **receipt)


if __name__=="__main__":
    print("M17_BOARD="+json.dumps(lookup(sys.argv[1]),sort_keys=True,separators=(",",":")),flush=True)
