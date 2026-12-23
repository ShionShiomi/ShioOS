#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Read-only target-userspace lookup through its own ARM64 modprobe. Never inserts .ko."""
import argparse,json,re,struct,subprocess
from pathlib import Path
def verify(generation,board,qemu=None):
    top=Path(generation); cli=top/'sw/bin/modprobe'
    if not re.fullmatch(r'/nix/store/[a-z0-9]{32}-nixos-system-ylp-w00-[\w.+-]+',str(top)):
        raise ValueError('expected NixOS target generation')
    f=cli.resolve(strict=True)
    with f.open('rb') as fp:h=fp.read(20)
    if h[:7]!=bytes.fromhex('7f454c46020101') or struct.unpack_from('<H',h,18)[0]!=183:raise ValueError('expected ARM64 kmod')
    if (top/'kernel-modules').exists():raise ValueError('unexpected active kernel-modules entry')
    release='7.4.0-ylp-preview'; base=(Path(board)/'modules').resolve(strict=True); tree=base/'lib/modules'/release
    deps={s.split(':',1)[0]:set(s.split(':',1)[1].split()) for s in (tree/'modules.dep').read_text().splitlines()}
    lock=json.loads(Path(__file__).resolve().with_name('build-lock.json').read_text())['modules']
    if set(deps)!=set(lock):raise ValueError('wrong set of modules')
    for rel in sorted(lock):
        prefix=[] if qemu is None else [str(qemu),'-0','modprobe']
        r=subprocess.run([*prefix,str(cli),'--show-depends','-C','/dev/null','-d',str(base),'-S',release,Path(rel).stem],
               timeout=12,check=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
        paths=set()
        for line in r.stdout.splitlines():
            a=line.split()
            if a[:1]==['builtin']:continue
            if len(a)<2 or a[0]!='insmod':raise ValueError('unexpected output from display-only query')
            paths.add(Path(a[1]).relative_to(tree).as_posix())
        if paths!={rel,*deps[rel]}:raise ValueError('index disagreement: '+rel)
    return {'generation':str(top),'target_module_lookups':len(lock),'kernel_release_supplied_for_lookup':release,
            'active_kernel_modules_link_absent':True,'qemu_user_mode':qemu is not None,'module_loaded':False}
if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('--generation',required=True)
    ap.add_argument('--board',required=True);ap.add_argument('--qemu-aarch64',type=Path)
    a=ap.parse_args();print(json.dumps(verify(a.generation,a.board,a.qemu_aarch64),indent=2))
