#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Add the M28 fixed-UID stdio MCP package to the exact M19 stage-2 filesystem.
This tool accepts *ordinary files* only. It never mounts or operates on devices.
The input is verified before writing. The result has no board boot chain.
"""
import argparse, hashlib, json, os, re, shutil, stat, subprocess, tempfile
from pathlib import Path
from contextlib import ExitStack

BASE_ZST = "347eb6dc85039914b4f091388094243763f7f37afc3741bda2d6cbd80d7dc39a"
BASE_RAW = "2625a838e814d74ee8bee7857c38dfb3f39b7f1a87e6cb345f422a07b5a2bf4d"
BASE_SIZE = 2677014528
PACKAGE = "/nix/store/68g78bby5y2m9agwc2rvi3j5phmqkma1-shioctl-actions-0.2.0"
NAR_SHA = "da50d78bbd610094d8855cfb0e7f0873f5f3037102cf17795767c163f98cdc07"
NAR_SIZE = 93576
REFS = {"/nix/store/01kb7mraj8vbb2cyi8vg0l58swpxsk8m-python3-3.14.10",
        "/nix/store/0qbj0jv0hzqx52afyj81fx0rdffd7py9-shioctl-0.2.0",
        "/nix/store/fb9k5vj51n3anv86i0cbq7p8bn95x1vi-coreutils-9.12",
        "/nix/store/ndxn9vqa0qfhqj0g3j8j96iwnk3mig8s-systemd-262.2"}
EPOCH = "315532800"
SAFE = re.compile(r"/[A-Za-z0-9/._+-]+\Z")
def require(ok, msg):
    if not ok: raise ValueError(msg)
def sha(path):
    with path.open("rb") as f: return hashlib.file_digest(f,"sha256").hexdigest()
def regular(p): return not p.is_symlink() and p.is_file()
def safe(p):
    require(SAFE.fullmatch(str(p)), "use paths with ASCII letters, digits, dot, underscore, plus, slash or hyphen")
    return str(p)
def registry(raw):
    lines=iter(raw.decode("ascii").splitlines()); result={}
    while (name:=next(lines,None)) is not None:
        require(name.startswith("/nix/store/") and name not in result,"bad or duplicate registration")
        nsha,size,drv,k=(next(lines) for _ in range(4))
        refs=[next(lines) for _ in range(int(k))]
        result[name]=(nsha,int(size),drv,set(refs))
    return result
def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--base-zst",type=Path,required=True)
    ap.add_argument("--output",type=Path,required=True)
    ap.add_argument("--debugfs",default="debugfs"); ap.add_argument("--e2fsck",default="e2fsck")
    ap.add_argument("--nix-store",default="nix-store")
    a=ap.parse_args(); src=a.base_zst.absolute(); out=a.output.absolute()
    safe(out); require(regular(src) and sha(src)==BASE_ZST,"M19 base is not the approved compressed image")
    require(out.parent.is_dir() and not (out.is_symlink() or out.exists()),"output must be a new local file")
    package=Path(PACKAGE); require(package.is_dir() and not package.is_symlink(),"build the pinned ARM64 package first")
    env={**os.environ,"LC_ALL":"C","TZ":"UTC","E2FSPROGS_FAKE_TIME":EPOCH}
    def run(cmd,**kw):return subprocess.run(cmd,check=True,env=env,**kw)
    nar=run([a.nix_store,"--dump",PACKAGE],capture_output=True).stdout
    require(len(nar)==NAR_SIZE and hashlib.sha256(nar).hexdigest()==NAR_SHA,"M28 NAR bytes mismatch")
    reg=run([a.nix_store,"--dump-db",PACKAGE],capture_output=True).stdout
    ent=registry(reg); require(set(ent)=={PACKAGE} and ent[PACKAGE][1]==NAR_SIZE and ent[PACKAGE][3]==REFS,"unexpected package registration")
    require(ent[PACKAGE][0]==NAR_SHA,"unexpected NAR hash representation")
    with tempfile.TemporaryDirectory(prefix="shio-layer-",dir=out.parent) as tmp:
        root=Path(tmp); safe(root); image=root/"stage2.ext4"
        # No preexisting/block target can be overwritten, even if validation fails.
        with image.open("xb") as f: run(["zstd","--sparse","-d","-c","--",str(src)],stdout=f)
        require(image.stat().st_size==BASE_SIZE and sha(image)==BASE_RAW,"raw base checksum mismatch")
        def dbg(op):
            r=run([a.debugfs,"-R",op,str(image)],capture_output=True)
            require(len(r.stderr.splitlines())<=1,"debugfs read failed: "+op)
            return r.stdout
        base=dbg("cat /nix-path-registration")
        entries=registry(base); require(REFS<=set(entries) and PACKAGE not in entries,"base runtime mismatch")
        closure=set(run([a.nix_store,"-qR",PACKAGE],capture_output=True).stdout.decode().splitlines())
        require(len(closure)==81 and closure-{PACKAGE}<=set(entries),"incomplete Nix runtime closure")
        allreg=root/"registration"; allreg.write_bytes(base+reg)
        options=root/"workspace-example.json"
        options.write_text(json.dumps({"mcpServers":{"shio":{"command":"/opt/shioos/bin/shioctl-actions","args":["mcp-workspace","/home/OWNER/ShioWorkspace","create"]}}},indent=2)+"\n")
        cmds=[]
        def mkdir(path,mode="0755"):
            cmds.extend(["mkdir "+path,"set_inode_field "+path+" mode 0"+format(stat.S_IFDIR|int(mode,8),"o")])
        def write(local,path,mode):
            cmds.extend(["write "+safe(local)+" "+path,"set_inode_field "+path+" mode 0"+format(stat.S_IFREG|mode,"o")])
        for d in [package,*sorted(package.rglob("*"),key=lambda x:(len(x.parts),str(x)))]:
            path=safe(d); mode=d.lstat().st_mode
            if stat.S_ISLNK(mode):
                dst=os.readlink(d); require(path==PACKAGE+"/bin/shioctl-actions" and dst=="../libexec/shio-actions/shioctl-actions","unknown package symlink")
                cmds.append("symlink "+path+" "+dst)
            elif stat.S_ISDIR(mode): mkdir(path,"0555")
            else:
                require(stat.S_ISREG(mode) and not mode&0o222 and d.stat().st_nlink>=1,"unexpected Nix output")
                write(d,path,mode&0o777)
        # Preserve the original NixOS generation and its default observe-only MCP.
        # This new stable path is an explicit opt-in, not an auto-started service.
        for d in ["/opt","/opt/shioos","/opt/shioos/bin","/nix/var/nix/gcroots"]: mkdir(d)
        cmds+=["symlink /opt/shioos/bin/shioctl-actions "+PACKAGE+"/bin/shioctl-actions",
               "symlink /nix/var/nix/gcroots/shioctl-actions "+PACKAGE,
               "rm /nix-path-registration"]
        write(allreg,"/nix-path-registration",0o444)
        write(options,"/opt/shioos/workspace-example.json",0o444)
        cmdfile=root/"debugfs-commands";cmdfile.write_text("\n".join(cmds)+"\n")
        r=run([a.debugfs,"-w","-f",str(cmdfile),str(image)],capture_output=True)
        require(len(r.stderr.splitlines())<=1,"debugfs write failed: "+r.stderr.decode(errors="replace")[:300])
        require(dbg("cat /nix-path-registration")==base+reg,"registration readback failed")
        require(dbg("cat /opt/shioos/workspace-example.json")==options.read_bytes(),"MCP config mismatch")
        for d in sorted(package.rglob("*")):
            if not d.is_symlink() and d.is_file():
                require(dbg("cat "+safe(d))==d.read_bytes(),"stored package file mismatch")
                require(f"Mode:  0{d.stat().st_mode&0o777:03o}".encode() in dbg("stat "+str(d)),"stored file mode mismatch")
        run([a.e2fsck,"-f","-n",str(image)],stdout=subprocess.DEVNULL)
        os.chmod(image,0o444); os.link(image,out)
    print(json.dumps({"sha256":sha(out),"size":out.stat().st_size,"base":BASE_RAW,"package":PACKAGE,"closure_paths":len(closure),"new_store_outputs":1,"board_boot_image":False},sort_keys=True))
if __name__=="__main__":main()
