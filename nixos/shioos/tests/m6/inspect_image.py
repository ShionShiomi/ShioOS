"""Read-only check of the actual built ext4 and registered Denial entry."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tempfile


def need(condition, reason):
    if not condition:
        raise ValueError(reason)


def inspect(a):
    img=a.rootfs.resolve(strict=True); top=a.toplevel.resolve(strict=True)
    need(img.is_file() and str(img).startswith("/nix/store/"), "expected the actual Nix rootfs output")
    need(re.fullmatch(r"/nix/store/[a-z0-9]{32}-nixos-system-ylp-w00-[A-Za-z0-9._+-]+",str(top)),
         "wrong stage-2 generation")
    def debug(action):
        return subprocess.run(["debugfs","-R",action,str(img)],check=True,stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE,timeout=25).stdout
    def match_file(p,limit=65536):
        p=p.resolve(strict=True)
        need(str(p).startswith("/nix/store/") and p.stat().st_size<=limit,"unexpected packaged input")
        b=p.read_bytes()
        need(b and debug("cat "+str(p))==b,"file missing or differs in ext4: "+p.name)
        return b
    need(re.search(rb"(?m)^Filesystem volume name:\s+YLP-ROOTFS\s*$",debug("stats")),"bad root label")
    need(b"Type: symlink" in debug("stat /init") and b"Type: regular" in debug("stat "+str(top/"init")),
         "stage-2 entry is missing in ext4")
    marker=match_file(top/"etc/shio/desktop")
    need(marker==b"denial\n","wrong desktop marker")
    mcp=json.loads(match_file(top/"etc/shio/mcp.json"))["mcpServers"]["shio"]
    command=Path(mcp["command"])
    need(mcp["args"]==["mcp"] and command.resolve(strict=True)==(top/"sw/bin/shioctl").resolve(strict=True),
         "packaged MCP config does not point to the system's command")
    cli=command.resolve(strict=True)
    shio=match_file(cli)
    need(shio.startswith(b"#!/nix/store/") and b" -IB\n" in shio.split(b"\n",1)[0]+b"\n",
         "MCP interpreter is not the pinned guest Python")
    need(not cli.with_name("ylp_readiness.py").exists(),"scope changed: M6 enabled the M4 hardware probes")
    launcher=(top/"sw/bin/denial-session").resolve(strict=True)
    root=launcher.parent.parent
    need(re.fullmatch(r"/nix/store/[a-z0-9]{32}-shio-denial-0\.7\.6-aarch64-linux",str(root)),
         "not the pinned Denial Nix package")
    match_file(launcher)
    entry=root/"share/wayland-sessions/denial.desktop"
    need({p.name for p in entry.parent.glob("*.desktop")}=={entry.name},"multiple packaged sessions")
    desktop=match_file(entry).decode("utf8")
    need("Exec="+str(launcher) in desktop.splitlines(),"desktop entry uses another command")
    need(not (top/"etc/pam.d/greetd").exists(),"unexpected shipped getty/PAM configuration")
    need(not (root/"lib/systemd/system/denial-protect@.service").exists() and
         not (root/"share/polkit-1/rules.d").exists(),"unexpected vendor privileged services")
    with tempfile.TemporaryDirectory(prefix="shio-m6-readonly-") as d:
        for i,p in enumerate((root/"bin/deniald",root/"lib/denial/flutter/lib/libflutter_engine.so")):
            copy=Path(d)/f"elf{i}"
            debug("dump "+str(p)+" "+str(copy))
            with copy.open("rb") as f:
                header=f.read(20)
            need(header[:7]==bytes.fromhex("7f454c46020101") and int.from_bytes(header[18:20],"little")==183,
                 "desktop or Flutter ELF in the image is not ARM64")
    h=hashlib.sha256()
    with img.open("rb") as f:
        for b in iter(lambda:f.read(2**20),b""): h.update(b)
    return {"bytes":img.stat().st_size,"sha256":h.hexdigest(),
            "stage2_ext4":True,"arm64_denial":True,"arm64_flutter_engine":True,
            "mcp_config_present":True,"only_desktop_entry":"denial.desktop","ylp_probe_bundled":False,
            "upstream_target":"aarch64-linux","ext4_label":"YLP-ROOTFS"}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--rootfs",required=True,type=Path)
    p.add_argument("--toplevel",required=True,type=Path)
    print(json.dumps(inspect(p.parse_args()),indent=2,sort_keys=True))


if __name__=="__main__":
    main()
