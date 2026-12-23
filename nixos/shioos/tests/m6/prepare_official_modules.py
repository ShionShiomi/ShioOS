"""Prepare literal virtual-DRM modules from a fixed official ARM64 NixOS ISO.

These modules are only for the QEMU test fixture. No real-device inputs.
No extraction of bootloader, firmware, user data or arbitrary target files.
"""
import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import subprocess

SHA = "773b45aabce9f6a5186c688a46f36cce1f402cad057921c179cadcaa8886139a"
ISO_SIZE = 1842038784
SQUASH_OFFSET = 211050496  # '/nix-store.squashfs' at ISO LBA 103052
ROOT = "4xdry34vfdvrsmfwzsbch2xf4jmp4vvx-linux-6.18.68-modules/lib/modules/6.18.68"
GPU = "kernel/drivers/gpu/drm/virtio/virtio-gpu.ko.xz"
INDEX = ("modules.dep", "modules.dep.bin", "modules.builtin", "modules.builtin.bin",
         "modules.builtin.modinfo", "modules.alias.bin", "modules.softdep")
KERNEL = "6.18.68"
MAX_MODULES = 24


def hash_of(p):
    h = hashlib.sha256()
    with p.open("rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def dep_path(p):
    path = PurePosixPath(p)
    if not re.fullmatch(r"kernel/[A-Za-z0-9_./+-]+\.ko(?:\.(?:xz|zst|gz))?", p) or \
            path.is_absolute() or ".." in path.parts or "." in path.parts:
        raise ValueError("unsafe official module path in dependency list")
    return str(path)


def selected(data):
    dep = {}
    for l in data.splitlines():
        k, sep, v = l.partition(":")
        if not sep or not k or k in dep:
            raise ValueError("malformed official module index")
        dep[k] = v.split()
    need = {GPU}
    paths = set()
    while need:
        p=dep_path(need.pop())
        if p in paths:
            continue
        if len(paths)>=MAX_MODULES or p not in dep:
            raise ValueError("unsupported virtual GPU closure")
        paths.add(p)
        need.update(dep[p])
    return sorted(paths)


def run(a):
    iso = a.iso.resolve(strict=True)
    if not iso.is_file() or iso.stat().st_size!=ISO_SIZE or hash_of(iso)!=SHA:
        raise ValueError("ISO is not the fixed official 6.18.68 source")
    dest=a.out.resolve()
    dest.mkdir(exist_ok=False,parents=False)
    def cat(path, max_bytes):
        p=subprocess.run([str(a.unsquashfs),"-no-progress","-processors","2","-offset",str(SQUASH_OFFSET),
                          "-cat",str(iso),ROOT+"/"+path],
                         check=True,capture_output=True,timeout=45)
        if not (0<len(p.stdout)<=max_bytes):
            raise ValueError("unexpected size at official module path")
        return p.stdout
    index = cat("modules.dep", 2**21)
    chosen = selected(index.decode("ascii"))
    target=dest/"lib"/"modules"/KERNEL
    target.mkdir(parents=True)
    hashes={}
    for item in [*INDEX,*chosen]:
        b=cat(item,8*2**20)
        p=target/item
        p.parent.mkdir(parents=True,exist_ok=True)
        p.write_bytes(b)
        p.chmod(0o444)
        hashes[item]=hashlib.sha256(b).hexdigest()
    manifest={"kernel":KERNEL,"official_iso_sha256":SHA,
              "generic_virtual_device_only":True,"files":hashes,"requested_module":"virtio_gpu"}
    (dest/"manifest.json").write_text(json.dumps(manifest,indent=2,sort_keys=True)+"\n")
    print("Verified official ISO; selected "+str(len(chosen))+" virtual GPU kernel modules.")


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for k in ("iso","out","unsquashfs"):
        p.add_argument("--"+k,required=True,type=Path)
    run(p.parse_args())


if __name__=="__main__":
    main()
