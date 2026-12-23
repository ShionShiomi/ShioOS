"""Extract only the two declared virtual 6.18.68 modules and stock indexes."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

REF = Path(__file__).with_name("official-virtio-lock.json")
MOD_STORE = "4xdry34vfdvrsmfwzsbch2xf4jmp4vvx-linux-6.18.68-modules"
# Public pinned site's ISO9660 location for /nix-store.squashfs; never use a
# device offset or another ISO's offsets. The complete ISO is checked first.
SQUASHFS_OFFSET = 211050496
LOCK = "8f13fef7d667a98fa6b4a2c74f953a780536ca90c18f7bfae9eca51860294f12"


def sha(p):
    with p.open("rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest()


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for s in ("official-iso","unsquashfs","new-out"):
        p.add_argument("--"+s,type=Path,required=True)
    a=p.parse_args()
    iso=a.official_iso
    dst=a.new_out
    if sha(REF)!=LOCK or not iso.is_file() or iso.is_symlink() or not dst.is_absolute() or dst.exists() or dst.is_symlink():
        raise ValueError("require a normal pinned official ISO and a new output directory")
    meta=json.loads(REF.read_text("utf-8"))
    if sha(iso)!=meta["official_iso_sha256"]:
        raise ValueError("not the exact pinned official NixOS ARM64 Live ISO")
    fix=Path("lib/modules/6.18.68")
    with tempfile.TemporaryDirectory(prefix="m17-official-virtio-",dir=dst.parent) as tmp:
        staging=Path(tmp)/"result"
        for rel,h in meta["files"].items():
            if not re.fullmatch(r"(?:kernel/[A-Za-z0-9_./+-]+\.ko\.xz|modules\.[a-z.]+)",rel) or ".." in Path(rel).parts:
                raise ValueError("not a limited generic module path")
            file=staging/fix/rel
            file.parent.mkdir(parents=True,exist_ok=True)
            with file.open("xb") as f:
                subprocess.run([str(a.unsquashfs.resolve(strict=True)),"-offset",str(SQUASHFS_OFFSET),"-cat",
                    str(iso.resolve(strict=True)),(Path(MOD_STORE)/fix/rel).as_posix()],stdout=f,check=True,timeout=35)
            if not 0<file.stat().st_size<8*1024**2 or sha(file)!=h:
                raise ValueError("file is not the documented generic driver input")
            file.chmod(0o444)
        shutil.copyfile(REF,staging/"manifest.json")
        (staging/"manifest.json").chmod(0o444)
        staging.rename(dst)
    print(f"verified {len(meta['files'])} pinned generic files; not board drivers")

if __name__=="__main__":
    main()
