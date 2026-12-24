#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Bind a separate M42+ native generation; never write real block devices."""
import argparse, hashlib, re, subprocess, os
from pathlib import Path
HERE=Path(__file__).resolve().parent
OLD="/nix/store/03g549wxqi07rd96r4xv4gy2qd2m342j-nixos-system-ylp-w00-27.05pre-git"
ACTION="/nix/store/68g78bby5y2m9agwc2rvi3j5phmqkma1-shioctl-actions-0.2.0"
DROID="/nix/store/p8hxbnm9as2ka0gq6hycxmg69jk928qd-droidloom-0.1.0-71"
KERNEL_SHA="54b6a336650c3b2638dca55dff90e866825144c6e1a5b4d7cd047889543e096e"
CONFIG_SHA="f8f6e16ea3471016766cf70d354b052a7ae00d9a0e040ed91fc06e1f3cd2faad"
UUID="44444444444444448888888888888843"
def need(c,msg):
    if not c: raise ValueError(msg)
def digest(x):
    with x.open('rb') as f: return hashlib.file_digest(f,'sha256').hexdigest()
def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--generation',type=Path,required=True);p.add_argument('--store',default='local');p.add_argument('--store-root',type=Path,default=Path('/'));p.add_argument('--output',type=Path,required=True);a=p.parse_args();top=str(a.generation)
    need(re.fullmatch(r'/nix/store/[a-z0-9]{32}-nixos-system-ylp-w00-[A-Za-z0-9._+-]+',top) and top!=OLD,"new native NixOS generation required")
    need(not a.output.exists() and not a.output.is_symlink(),'new output required')
    r=subprocess.run(['nix-store','--store',a.store,'--query','--requisites',top],check=True,capture_output=True,text=True)
    closure=set(r.stdout.splitlines());need({top,ACTION,DROID}<=closure,'generation must reference both AI and Droidloom')
    root=a.store_root.resolve()
    need(root==Path('/') or a.store==f'local?root={root}', 'store root and Nix URI differ')
    def real(logical):
        # Resolve store-internal absolute symlinks against the alternate store,
        # not the builder's own /nix/store.
        name=Path(logical)
        need(str(name).startswith('/nix/store/'), 'path outside store')
        path=root/str(name).lstrip('/')
        for _ in range(12):
            if not path.is_symlink(): return path
            target=Path(os.readlink(path))
            if target.is_absolute():
                need(str(target).startswith('/nix/store/'),'symlink outside store')
                path=root/str(target).lstrip('/')
            else: path=path.parent/target
        raise ValueError('symlink loop')
    # Native realised store only; a toplevel expression or predicted path is not enough.
    for path in (real(a.generation/'init'),real(a.generation/'kernel')):
        need(path.is_file(),'generation component missing')
    need(digest(real(a.generation/'kernel'))==KERNEL_SHA,'wrong generation kernel')
    k=real(a.generation/'kernel-modules');need((k/'lib/modules/7.4.0-ylp-preview/modules.dep').is_file(),'matching module tree missing')
    need((k/'kernel.config').is_file() and digest(k/'kernel.config')==CONFIG_SHA,'wrong kernel configuration')
    need(real(a.generation/'init').is_file() and not (root/str(a.generation/'init').lstrip('/')).is_symlink(),'wrong init')
    a_hash=digest(real(Path(ACTION)/'libexec/shio-actions/processes.py')); top_hash=digest(real(a.generation/'init'))
    script=(HERE/'../../boot/m41/init').resolve().read_text()
    script=script.replace(OLD,top).replace('fef51411cbafd8256be6cc0cd4e759c90755627653bd7a324bad4c09167d3366',top_hash).replace('03c9b3899a445d4a3b500b57a552c0fa59d9cab3a8e23dae6ab2b5f106f39f2c',a_hash).replace('ylp-single-v1','ylp-droidloom-v2').replace('44444444444444448888888888888888',UUID)
    # Validate the actual embedded config from the running kernel before
    # locating or mounting userdata. M41 has the same release string, so uname alone is insufficient.
    marker='need "$B" mount -t sysfs -o nosuid,nodev,noexec sysfs /sys'
    check='\nconfig=$("$B" zcat /proc/config.gz | "$B" sha256sum | "$B" cut -d\' \' -f1)\n[ "$config" = '+CONFIG_SHA+' ] || stop wrong-running-kernel-config\n'
    need(script.count(marker)==1,'unexpected stage1 template');script=script.replace(marker,marker+check)
    # Read-only verify the staged immutable Droidloom executable before any persistent mount.
    d=Path(DROID)/'bin/droidloomctl'; physical=root/str(d).lstrip('/');need(physical.is_file(),'Droidloom program missing')
    # File may be a symlink in a future release; pin only an actual regular binary.
    need(not physical.is_symlink(),'unexpected Droidloom executable symlink')
    marker2='check "/newroot$PKG/libexec/shio-actions/processes.py" '+a_hash
    need(script.count(marker2)==1,'unexpected stage1 marker');script=script.replace(marker2,marker2+'\ncheck "/newroot'+str(d)+'" '+digest(physical))
    with a.output.open('x') as f:f.write(script)
    a.output.chmod(0o755)
    print('bound',top,top_hash)
if __name__=='__main__':main()
