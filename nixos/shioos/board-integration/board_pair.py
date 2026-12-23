#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Assemble public build outputs, then assess one offline ShioOS/board pair. No device I/O."""
import argparse
import hashlib
import json
import os
import posixpath
import re
import shutil
import struct
import subprocess
import sys
import tempfile
from pathlib import Path, PurePosixPath

PORT="32b89a3705814aaebb60d6f061794daf8e3a3e02"
LINUX="87b69755cfd30f028f8f8822a7f1ea88036f7d88"
FORK="c6bf51e1ded9ea01f52603c53eafcf8168aa91c7"
REL="7.4.0-ylp-preview"
DT="kaanapali-honor-ylp-w00.dtb"
KNOWN={"kernel.config":"fed5e82ec33e7a823e5ff982d082a87bc2c1eea9d07dc7b4785c471db9034914",
       DT:"2a83629b064d91b282bcf8fc582b8143200bc7a28969ab255146a4a94a2ff138",
       "Image":"cef07482522e3ca2ffa71d3b59b8840d0776fbd2a782a298db9a359890a32475"}
SAFE_NAME=re.compile(r"[A-Za-z0-9_+.@-]+")
GEN=re.compile(r"/nix/store/[a-z0-9]{32}-nixos-system-ylp-w00-[a-zA-Z0-9+._-]+")
LIMITS=["matched-device-tree-composition", "board-specific-firmware-and-calibration",
        "compatible-stage1-and-supported-handoff", "physical-start-and-recovery-check",
        "physical-desktop-and-hardware-validation"]
EXTERNAL=("crc-itu-t.ko","ylp-oem.ko")
def need(v,why):
    if not v: raise ValueError(why)

def regular(p):
    p=Path(p)
    need(not p.is_symlink() and p.is_file(),"not a regular input: "+p.name)
    return p

def named_file(root,name):
    p=PurePosixPath(name)
    need(not p.is_absolute() and bool(p.parts) and str(p)==name and
         all(SAFE_NAME.fullmatch(s) and s not in (".","..") for s in p.parts),"unsafe file name")
    root=Path(root).resolve(strict=True)
    f=root/p
    need(f.resolve(strict=True)==f,"unexpected symbolic link: "+name)
    return regular(f)

def digest(p):
    h=hashlib.sha256()
    with regular(p).open('rb') as f:
        for b in iter(lambda:f.read(1<<20),b''): h.update(b)
    return h.hexdigest()

def read_json(p):
    return json.loads(regular(p).read_text(encoding='utf-8'))

def write_json(p,d):
    with Path(p).open('x',encoding='utf-8') as f:
        json.dump(d,f,sort_keys=True,indent=2,ensure_ascii=False); f.write('\n')

def cmd(args,to=60):
    return subprocess.run([str(x) for x in args],stdout=subprocess.PIPE,stderr=subprocess.PIPE,
                          env={**os.environ,"LC_ALL":"C"},timeout=to,check=True)

def filemap(root):
    root=Path(root)
    entries={}
    for p in sorted(root.rglob("*")):
        need(not p.is_symlink(),"symlink in staged payload")
        if p.is_dir(): continue
        regular(p)
        name=p.relative_to(root).as_posix()
        if name!="board.json":entries[name]={"bytes":p.stat().st_size,"sha256":digest(p)}
    return entries

def order_list(obj):
    raw=named_file(obj,"modules.order").read_text(encoding="ascii").splitlines()
    need(len(raw)==34 and len(set(raw))==34,"need exactly 34 unique in-tree module order entries")
    out=[]
    for s in raw:
        need(s.endswith((".o",".ko")),"invalid modules.order entry")
        relative=str(PurePosixPath(s).with_suffix(".ko"))
        f=named_file(obj,relative)
        out.append((relative,f))
    need(len({r for r,f in out})==len(out),"duplicate module aliases in modules.order")
    return out

def module_meta(f):
    with regular(f).open("rb") as src: hdr=src.read(20)
    need(hdr[:7]==bytes.fromhex('7f454c46020101') and struct.unpack_from('<HH',hdr,16)==(1,183),
         "module not an ARM64 relocatable ELF: "+f.name)
    def field(n): return cmd(["modinfo","-F",n,f]).stdout.decode("ascii").strip()
    name=field("name"); vermagic=field("vermagic")
    need(name==f.stem.replace("-","_"),"module name does not match file: "+f.name)
    need(vermagic.split() and vermagic.split()[0]==REL,"module release mismatch: "+f.name)
    return name,vermagic

def built(obj,out):
    obj=Path(obj).resolve(strict=True); out=Path(out)
    rel=named_file(obj,"include/config/kernel.release").read_text(encoding='ascii').strip()
    need(rel==REL,"kernel.release mismatch (old CI / wrong build?)")
    files={"kernel.config":".config","Image":"arch/arm64/boot/Image",
           DT:"arch/arm64/boot/dts/qcom/"+DT}
    for dst,src in files.items():
        f=named_file(obj,src); h=digest(f)
        # The binary reference set is fixed to the measured public build(s).
        accepted=({KNOWN[dst]} | set(lock().get("additional_image_sha256",[]))) if dst=="Image" else {KNOWN[dst]}
        need(h in accepted,"unrecognized digest for "+dst+": "+h)
        shutil.copyfile(f,out/dst)
    cfg=set((out/"kernel.config").read_text().splitlines())
    core_keys=("ARM64 ARM64_4K_PAGES BINFMT_ELF BINFMT_SCRIPT DEVTMPFS EXT4_FS BLK_DEV_INITRD "
               "PROC_FS SYSFS TMPFS UNIX CGROUPS").split()
    need(all("CONFIG_"+key+"=y" in cfg for key in core_keys),"basic native stage2 kernel capability missing")
    need('CONFIG_EXTRA_FIRMWARE=""' in cfg,"unexpected embedded firmware list")
    with (out/"Image").open("rb") as f:
        need(f.read(64)[56:60]==b'ARM\x64',"wrong ARM64 Image header")
    need(cmd(["fdtget","-ts",out/DT,"/","compatible"]).stdout.strip()==b"honor,ylp-w00 qcom,kaanapali","wrong base DT")
    need(cmd(["fdtget","-ts",out/DT,"/soc@0/pcie@1c00000","status"]).stdout.strip()==b"disabled","not the public base DT composition")
    modules=out/"modules"; lib=modules/"lib"/"modules"/REL
    lib.mkdir(parents=True)
    order=order_list(obj); canonical=[]; names={}; vermagics=set()
    for dest,src in [("kernel/"+r,p) for r,p in order]+[("updates/"+n,named_file(obj,"relay/"+n)) for n in EXTERNAL]:
        name,vm=module_meta(src);need(name not in names,"duplicate module name");names[name]=dest; vermagics.add(vm)
        actual=digest(src)
        need(lock()["modules"].get(dest)==actual,"module does not match pinned build: "+dest)
        d=lib/dest; d.parent.mkdir(parents=True,exist_ok=True); shutil.copyfile(src,d)
        if dest.startswith("kernel/"): canonical.append(dest)
    need(len(vermagics)==1,"inconsistent vermagic")
    (lib/"modules.order").write_text("".join(x+"\n" for x in canonical),encoding="ascii")
    for f in ("modules.builtin","modules.builtin.modinfo"):
        src=named_file(obj,f)
        need(digest(src)==lock()["metadata"][f],"module builtin metadata mismatch")
        shutil.copyfile(src, lib/f)
    need(digest(lib/"modules.order")==lock()["metadata"]["modules.order"],"module order mismatch")
    # No host /lib/modules, no modules_install, no insmod, no real /sys or /dev.
    system_map=named_file(obj,"System.map")
    d=cmd(["depmod","-C","/dev/null","-b",modules,"-e","-F",system_map,REL])
    need(not d.stderr.strip(),"depmod emitted warnings: "+d.stderr[:360].decode(errors="replace"))
    deps=(lib/"modules.dep").read_text().splitlines()
    paths=set(names.values()); depnames=set()
    for line in deps:
        k,sep,v=line.partition(":"); need(sep and k in paths and k not in depnames,"malformed depmod index")
        depnames.add(k); need(all(x in paths for x in v.split()),"unresolved module dependency")
    need(depnames==paths,"missing module index members")
    for name,relname in names.items():
        # This display-only lookup does not load anything.
        result=cmd(["modprobe","--show-depends","-C","/dev/null","-d",modules,"-S",REL,name]).stdout.decode()
        need(any(line.startswith("insmod ") and line.split()[1].endswith("/"+relname) for line in result.splitlines()),
             "module not resolved in staged tree: "+name)
    manifest={"schema":1,"type":"public-board-outputs-only","release":rel,"board_port":PORT,
              "linux":LINUX,"in_tree":len(canonical),"external":len(EXTERNAL),
              "vermagic":next(iter(vermagics)),"offline_module_lookups":len(names),
              "verified_physical_boot":False,"flashable":False,"missing_for_deployment":LIMITS,
              "files":filemap(out)}
    write_json(out/"board.json",manifest)
    return manifest

def lock():
    return read_json(Path(__file__).resolve().with_name("build-lock.json"))

def audit_board(board):
    board=Path(board).resolve(strict=True); m=read_json(named_file(board,"board.json"))
    need(m.get("schema")==1 and m.get("type")=="public-board-outputs-only" and m.get("release")==REL and
         m.get("board_port")==PORT and m.get("linux")==LINUX and m.get("flashable") is False and
         m.get("verified_physical_boot") is False and m.get("missing_for_deployment")==LIMITS,
         "board metadata is not the pinned non-flashable profile")
    observed=filemap(board)
    need(m.get("files")==observed,"payload missing, added, or changed after packing")
    l=lock()
    for name,sha in KNOWN.items():
        accepted=({sha}|set(l.get('additional_image_sha256',[]))) if name=="Image" else {sha}
        need(observed[name]["sha256"] in accepted,"pinned output mismatch: "+name)
    pre="modules/lib/modules/"+REL+"/"
    expected={pre+k:v for k,v in l["modules"].items()}
    need(len(expected)==36 and {p:v["sha256"] for p,v in observed.items() if p.endswith('.ko')}==expected,
         "wrong kernel module set")
    for name,sha in l['metadata'].items(): need(observed[pre+name]["sha256"]==sha,"metadata differs: "+name)
    indices=set(("modules.dep modules.dep.bin modules.alias modules.alias.bin modules.symbols modules.symbols.bin "
                 "modules.softdep modules.weakdep modules.devname modules.builtin.bin modules.builtin.alias.bin").split())
    allowed=set(KNOWN)|set(expected)|{pre+p for p in set(l["metadata"])|indices}
    need(set(observed)<=allowed,"unexpected file outside public board output contract")
    need(m.get("in_tree")==34 and m.get("external")==2 and m.get("offline_module_lookups")==36,"bad module summary")
    for f in ('modules.dep','modules.dep.bin','modules.alias.bin','modules.symbols.bin'):
        need(observed[pre+f]["bytes"]>0,"missing depmod index")
    lib=board/'modules'/'lib'/'modules'/REL; deps={}
    for line in (lib/'modules.dep').read_text().splitlines():
        k,sep,deps_s=line.partition(':'); need(sep and k not in deps and k in l['modules'],"bad module index key")
        values=deps_s.split();need(all(v in l['modules'] for v in values),"bad dependency index")
        deps[k]=values
    need(set(deps)==set(l['modules']),"incomplete module index")
    for k in l['modules']:
        name=PurePosixPath(k).stem
        lines=cmd(['modprobe','--show-depends','-C','/dev/null','-d',board/'modules','-S',REL,name]).stdout.decode().splitlines()
        returned=[]
        for line in lines:
            words=line.split()
            if words[:1]==['builtin']: continue
            need(len(words)>=2 and words[0]=='insmod',"unexpected dry lookup action")
            p=Path(words[1]); need(p.is_relative_to(lib),"dry lookup escaped board tree")
            returned.append(p.relative_to(lib).as_posix())
        need(k in returned and set(returned)=={k,*deps[k]},"binary and text dependency indexes disagree")
    return m

class Ext:
    """Read-only debugfs on a regular file. Resolve symlinks *inside* the image."""
    def __init__(self,img): self.img=regular(img)
    def get(self,action):
        r=cmd(["debugfs","-R",action,self.img],to=30)
        err=r.stderr.decode(errors="replace").splitlines()
        need(not any(x and not x.startswith("debugfs ") for x in err),"debugfs read failed: "+action)
        return r.stdout
    def stat(self,p):
        data=self.get('stat '+p).decode(errors="replace")
        m=re.search(r'^Inode:\s*(\d+)\s+Type:\s*(\w+)',data,re.M)
        n=re.search(r'\bSize:\s*(\d+)',data)
        need(m and n,"missing ext4 object: "+p)
        return int(m[1]),m[2],int(n[1]),data
    def target(self,p):
        ino,k,n,data=self.stat(p); need(k=='symlink' and 0<n<1024,"invalid symlink")
        fast=re.search(r'^Fast link dest: "(.*)"$',data,re.M)
        s=fast[1] if fast else self.get(f"cat <{ino}>").decode("ascii")
        need(len(s)==n and all(SAFE_NAME.fullmatch(x) for x in s.split('/') if x),"unsafe image link")
        return s
    def resolve(self,path):
        need(path.startswith('/'),"expected absolute image path")
        left=path[1:].split('/'); prefix='/'; count=0
        while left:
            name=left.pop(0); need(SAFE_NAME.fullmatch(name) and name not in ('.','..'),"unsafe image component")
            p=posixpath.join(prefix,name); _,kind,_,_=self.stat(p)
            if kind=='symlink':
                count+=1;need(count<=30,"too many image symlinks")
                link=self.target(p); normalized=posixpath.normpath(posixpath.join(prefix,link))
                need(normalized.startswith('/'),"bad link"); left=normalized.strip('/').split('/')+left;prefix='/'
            else:
                if left: need(kind=='directory',"image parent not a directory")
                prefix=p
        return prefix
    def small(self,p,limit=65536):
        q=self.resolve(p); i,k,n,_=self.stat(q);need(k=='regular' and 0<n<=limit,"small file missing")
        b=self.get(f'cat <{i}>');need(len(b)==n,"partial image read"); return b
    def elf_arm64(self,p):
        q=self.resolve(p);ino,k,n,_=self.stat(q);need(k=='regular' and n>=64,"missing binary")
        with tempfile.TemporaryFile() as err:
            proc=subprocess.Popen(['debugfs','-R',f'cat <{ino}>',str(self.img)],stdout=subprocess.PIPE,stderr=err,
                env={**os.environ,"LC_ALL":"C"})
            try: hdr=proc.stdout.read(20)
            finally:
                proc.stdout.close();proc.terminate();proc.wait(timeout=15)
        need(hdr[:7]==bytes.fromhex('7f454c46020101') and struct.unpack_from('<HH',hdr,16)[0] in (2,3)
             and struct.unpack_from('<H',hdr,18)[0]==183,"stage2 executable is not ARM64")
        return q

def stage2(img,generation,expect_module_tree=False):
    # Nix may present a store-file symlink by design. Never inspect a block device.
    img=Path(img).resolve(strict=True);regular(img)
    need(GEN.fullmatch(generation),"unexpected NixOS generation")
    with img.open('rb') as f: f.seek(1024); s=f.read(256)
    need(len(s)==256 and s[56:58]==b'\x53\xef' and s[120:136].split(b'\0',1)[0]==b'YLP-ROOTFS',"not YLP-ROOTFS ext4")
    cmd(['e2fsck','-f','-n',img],to=300)
    fs=Ext(img)
    for p,want in (('/init',generation+'/init'),('/sbin/init',generation+'/init'),('/nix/var/nix/profiles/system',generation)):
        need(fs.target(p)==want,"wrong generation in "+p)
    ini=fs.resolve('/init');need(fs.stat(ini)[1]=='regular',"broken init")
    need(fs.small(generation+'/etc/shio/desktop')==b'denial\n',"missing Denial desktop")
    m=json.loads(fs.small(generation+'/etc/shio/mcp.json'))['mcpServers']['shio']
    need(m['args']==['mcp'] and fs.resolve(m['command'])==fs.resolve(generation+'/sw/bin/shioctl'),"wrong MCP entry")
    # Head of the release binaries is checked in the image, not in a host checkout.
    desktop=fs.resolve(generation+'/sw/bin/denial-session')
    root=desktop.rsplit('/bin/',1)[0]
    need(re.fullmatch(r'/nix/store/[a-z0-9]{32}-shio-denial-0\.7\.6-aarch64-linux',root),"unexpected Denial package")
    fs.elf_arm64(root+'/bin/deniald');fs.elf_arm64(root+'/lib/denial/flutter/lib/libflutter_engine.so')
    staged_modules=None
    if expect_module_tree:
        tree=fs.resolve(generation+'/etc/shio/board-modules')
        need(re.fullmatch(r'/nix/store/[a-z0-9]{32}-ylp-7\.4\.0-inactive-module-data',tree),"bad inactive module data root")
        folder=tree+'/lib/modules/'+REL+'/'
        modules=lock()['modules']
        for name,want in {**modules,**lock()["metadata"]}.items():
            ino,kind,size,_=fs.stat(folder+name)
            need(kind=='regular' and 0<size<(48<<20),"bad staged module file")
            raw=fs.get(f'cat <{ino}>')
            need(len(raw)==size and hashlib.sha256(raw).hexdigest()==want,"image contains a mismatching module: "+name)
        staged_modules=len(modules)
    return {'generation':generation,'bytes':img.stat().st_size,'sha256':digest(img),'label':'YLP-ROOTFS',
            'e2fsck_readonly':True,'init_resolves':True,'denial_and_flutter_aarch64':True,'mcp_entry_matches':True,'inactive_modules_checked_in_image':staged_modules}

def pair(board,img,generation,expect_module_tree=False):
    m=audit_board(board);s=stage2(img,generation,expect_module_tree)
    return {'schema':1,'type':'offline-board-stage2-pair','public_board_inputs_checked':True,
        'board_manifest_sha256':digest(Path(board)/'board.json'),'board_port':PORT,'shioos_fork':FORK,
        'kernel_release':REL,'base_dtb':DT,'module_lookups':len(lock()['modules']),'stage2':s,
        'board_kernel_booted':False,'desktop_visible_on_tablet':False,'flashable':False,
        'missing_for_deployment':LIMITS}

def cli(args=None):
    ap=argparse.ArgumentParser(description=__doc__); sub=ap.add_subparsers(dest='command',required=True)
    p=sub.add_parser('pack');p.add_argument('--obj',required=True,type=Path);p.add_argument('--out',required=True,type=Path)
    p=sub.add_parser('verify-board');p.add_argument('--board',required=True,type=Path)
    p=sub.add_parser('pair');p.add_argument('--board',required=True,type=Path);p.add_argument('--rootfs',required=True,type=Path)
    p.add_argument('--generation',required=True);p.add_argument('--report',required=True,type=Path)
    p.add_argument('--expect-module-tree',action='store_true')
    a=ap.parse_args(args)
    if a.command=='pack':
        out=a.out.absolute();need(not os.path.lexists(out),"output already exists")
        with tempfile.TemporaryDirectory(prefix='board-prep-',dir=out.parent) as tmp:
            d=Path(tmp)/'payload';d.mkdir();built(a.obj,d);audit_board(d)
            # Do not overwrite an existing destination.
            need(not os.path.lexists(out),"output appeared during assembly");d.rename(out)
        print('Public development board outputs staged. Not flashable.')
    elif a.command=='verify-board':
        audit_board(a.board);print('Board artifacts and offline module lookup passed. No hardware used.')
    else:
        need(not os.path.lexists(a.report),"report already exists")
        write_json(a.report,pair(a.board,a.rootfs,a.generation,a.expect_module_tree)); print('Offline board/stage2 pair verified. Not boot-tested or flashable.')
if __name__=='__main__':
    try: cli()
    except (OSError,ValueError,KeyError,subprocess.SubprocessError,UnicodeError) as e:
        print("FAILED:",e,file=sys.stderr);sys.exit(1)
