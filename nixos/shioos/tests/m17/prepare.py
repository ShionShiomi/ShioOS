"""Generate the immutable, generic M17 QA disk. It cannot be a board disk."""
import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import subprocess
import tempfile

BASE=Path(__file__).resolve().parent
S=BASE.parent
BOARD=S.parent/"board-integration"
EXPECTED="8f13fef7d667a98fa6b4a2c74f953a780536ca90c18f7bfae9eca51860294f12"
GEN=re.compile(r"/nix/store/[0-9a-z]{32}-nixos-system-ylp-w00-[a-zA-Z0-9._+-]+\Z")

def need(v, text):
    if not v: raise ValueError(text)

def sha(p):
    with p.open("rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest()

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    for x in ("mkfs","kmods","output"):
        ap.add_argument("--"+x,required=True,type=Path)
    ap.add_argument("--generation",required=True)
    a=ap.parse_args()
    need(GEN.fullmatch(a.generation),"unexpected generation")
    need(a.output.is_absolute() and not a.output.exists() and not a.output.is_symlink(),"new regular output required")
    k=a.kmods.resolve(strict=True)
    manifest=k/"manifest.json"
    need(manifest.is_file() and not manifest.is_symlink() and sha(manifest)==EXPECTED,"wrong official module manifest")
    meta=json.loads(manifest.read_text("utf-8"))
    need(meta["generic_virtual_device_only"] is True and meta["requested_module"]=="virtio_gpu"
         and meta["kernel"]=="6.18.68","only the generic 6.18 virtio input")
    with tempfile.TemporaryDirectory(prefix="shioos-m17-qa-") as tmp:
        d=Path(tmp)/"payload"
        d.mkdir(mode=0o755)
        d.chmod(0o755)
        assets=[
            (BASE/"guest-bootstrap.sh","guest-bootstrap.sh",0o555),
            (BASE/"guest-session.sh","guest-session.sh",0o555),
            (BASE/"egl_probe.py","egl_probe.py",0o444),
            (BASE/"desktop_check.py","desktop_check.py",0o444),
            (BASE/"board_guest.py","board_guest.py",0o444),
            (BOARD/"m16-passive.py","m16-passive.py",0o444),
            (BOARD/"build-lock.json","build-lock.json",0o444),
            (BOARD/"m16-module-contract.json","m16-module-contract.json",0o444),
            (S/"m16-graphics/fixed_wayland.py","fixed_wayland.py",0o444),
            (S/"m16-graphics/fixed_render_stats.py","fixed_render_stats.py",0o444),
            (S/"m13/guest_probe.py","m13-efi-readback.py",0o444),
        ]
        for src,name,mode in assets:
            shutil.copyfile(src,d/name)
            (d/name).chmod(mode)
        top=d/"expected-toplevel"
        top.write_text(a.generation+"\n")
        top.chmod(0o444)
        for name,h in meta["files"].items():
            q=PurePosixPath(name)
            need(not q.is_absolute() and ".." not in q.parts and
                 re.fullmatch(r"(?:kernel/[A-Za-z0-9_./+-]+\.ko\.xz|modules\.[a-z.]+)",name),
                 "not a permitted generic virtual driver file")
            rel=Path("lib/modules/6.18.68")/name
            p=k/rel
            need(p.resolve(strict=True).is_relative_to(k) and not p.is_symlink()
                 and stat.S_ISREG(p.stat().st_mode) and 0<p.stat().st_size<8*1024**2 and sha(p)==h,
                 "generic input changed")
            out=d/"kmods"/rel
            out.parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(p,out)
            out.chmod(0o444)
        sums=d/"SHA256SUMS"
        sums.write_text("".join(f"{sha(p)}  {p.relative_to(d)}\n" for p in sorted(d.rglob("*")) if p.is_file()))
        sums.chmod(0o444)
        device=Path(tmp)/"accessory.ext4"
        with device.open("xb") as f: f.truncate(24*1024**2)
        subprocess.run([str(a.mkfs.resolve(strict=True)),"-q","-L","SHIO-M17-QA","-d",str(d),str(device)],check=True)
        with device.open("rb") as f,a.output.open("xb") as dst:
            shutil.copyfileobj(f,dst)
        a.output.chmod(0o444)
    print(sha(a.output))

if __name__=="__main__":
    main()
