"""Mirror Nix's text-only layout in a NEW dedicated directory. Test only, not installation."""
import json
import os
from pathlib import Path
import shutil
import sys


def stage(out, uid, readiness=False):
    src = Path(__file__).resolve().parents[1]
    out.mkdir(mode=0o700)  # must not overwrite
    b, action, obsdir = out / "bin", out / "libexec/shio-actions", out / "libexec/shioos"
    for d in (b, action, obsdir):
        d.mkdir(parents=True, exist_ok=True)
    py = str(Path(sys.executable).resolve())
    observer = obsdir / "shioctl"
    for source, dest in [(src / "entry.py", action / "shioctl-actions"), (src.parent / "shioctl.py", observer)]:
        dest.write_bytes(("#!" + py + " -IB\n").encode() + source.read_bytes())
        dest.chmod(0o555)
        (b / dest.name).symlink_to(Path("..") / "libexec" / dest.parent.name / dest.name)
    if readiness:
        shutil.copyfile(src.parent / "ylp_readiness.py", obsdir / "ylp_readiness.py")
    for f in ("runtime.py", "paths.py", "index_worker.py", "store.py", "processes.py", "user_service.py", "workspace.py", "workspace_mcp.py", "workspace_worker.py"):
        dest = action / f
        shutil.copyfile(src / f, dest)
        dest.chmod(0o444)
    bins = {k: shutil.which(k) for k in ("wc", "sort", "systemctl")}
    assert all(x and Path(x).is_absolute() for x in bins.values())
    cfg = action / "config.json"
    cfg.write_text(json.dumps({"observer": str(observer), "owner_uid": uid, **bins}))
    cfg.chmod(0o444)
    return b / "shioctl-actions"


if __name__ == "__main__":
    print(stage(Path(sys.argv[1]).absolute(), os.getuid(), readiness="--readiness" in sys.argv[2:]))
