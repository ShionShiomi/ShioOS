#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Build two offline Android v4 layouts for a RAM-only ARM64 userland."""
import argparse,hashlib,json,runpy,stat,struct,zipfile
from pathlib import Path
import lz4.block
HERE=Path(__file__).resolve().parent
def need(x,m):
    if not x: raise ValueError(m)
def sha(x):return hashlib.sha256(x).hexdigest()
def main():
    p=argparse.ArgumentParser(description=__doc__)
    for k in ('m34','busybox','aosp','out'): p.add_argument('--'+k,type=Path,required=True)
    a=p.parse_args();need(not a.out.exists(),'new output directory required')
    bb=a.busybox.read_bytes()
    need(sha(bb)=='7d93682be37cf6ed46699f6fff546b80bf133cf8ec342c2d04bc23387f78bc34','unexpected BusyBox')
    boot=a.m34.read_bytes()
    need(sha(boot)=='2f9e100deb0db6e29913431ffced035bfa15542cf57f4bb5262bf53caba6d9e0','unexpected M34')
    k=boot[4096:4096+24539648]
    need(sha(k)=='b5a03127d25e5d9c60dad0155072123d75ad4a9d34e5183f81fe7dbd5dc2288e','unexpected M33 kernel')
    base=HERE.parent
    m22=runpy.run_path(str(base/'m22/tools/build_samples.py'))
    inspector=runpy.run_path(str(base/'m22/tools/verify_v4.py'))['inspect']
    pack=runpy.run_path(str(base/'m27/build.py'))['pack']
    cpcheck=runpy.run_path(str(base/'m35/build.py'))['cpio_check']
    for f,(gh,h) in m22['FILES'].items():
        x=(a.aosp/f).read_bytes()
        need(sha(x)==h and hashlib.sha1(b'blob '+str(len(x)).encode()+b'\0'+x).hexdigest()==gh,'AOSP tool mismatch')
    rows=[(d,stat.S_IFDIR|0o755,0,0,b'') for d in ('bin','dev','proc','sys','run','tmp')]
    rows += [('dev/console',stat.S_IFCHR|0o600,5,1,b''),('dev/null',stat.S_IFCHR|0o666,1,3,b''),
             ('bin/busybox',stat.S_IFREG|0o755,0,0,bb),
             ('init',stat.S_IFREG|0o755,0,0,(HERE/'init').read_bytes()),
             ('bin/shio-status',stat.S_IFREG|0o755,0,0,(HERE/'shio-status').read_bytes())]
    rows += [('bin/'+s,stat.S_IFLNK|0o777,0,0,b'busybox') for s in ('sh','ls','cat','uname','dmesg','mount','df','free','ip','sleep','reboot')]
    raw=pack(rows);names=cpcheck(raw,rows)
    # LZ4 legacy has 8 MiB uncompressed blocks; this complete archive fits one.
    need(len(raw)<8<<20,'archive exceeds one legacy block')
    b=lz4.block.compress(raw,mode='high_compression',compression=12,store_size=False)
    rd=b'\x02\x21\x4c\x18'+struct.pack('<I',len(b))+b
    need(lz4.block.decompress(rd[8:],uncompressed_size=8<<20)==raw,'LZ4 round-trip mismatch')
    a.out.mkdir();o=a.out.resolve()
    (o/'ram.cpio.lz4').write_bytes(rd);(o/'kernel.Image').write_bytes(k)
    (o/'ShioOS-M38-boot-split-NOT-FOR-FLASH.bin').write_bytes(boot)
    results=[inspector(boot,k,b'','split-kernel')]
    for label,role,opts in [('init_boot','split-ramdisk',[]),('combined','combined',['--kernel',o/'kernel.Image'])]:
        name=f'ShioOS-M38-{label}-RAM-NOT-FOR-FLASH.bin'
        p=o/name;q=o/(name+'.repeat')
        arg=['--header_version','4',*opts,'--ramdisk',o/'ram.cpio.lz4']
        for dst in (p,q):m22['invoke'](a.aosp.resolve()/'mkbootimg.py',*arg,'--output',dst)
        need(p.read_bytes()==q.read_bytes(),'nonrepeatable v4 bytes');q.unlink()
        fields=inspector(p.read_bytes(),k,rd,role)
        ex=o/(label+'-unpack');ex.mkdir()
        m22['invoke'](a.aosp.resolve()/'unpack_bootimg.py','--boot_img',p,'--out',ex)
        need((ex/'kernel').read_bytes()==(k if opts else b''),'kernel payload mismatch')
        need((ex/'ramdisk').read_bytes()==rd,'ramdisk payload mismatch')
        cpcheck(lz4.block.decompress((ex/'ramdisk').read_bytes()[8:],uncompressed_size=8<<20),rows)
        need(p.stat().st_size < (8<<20 if label=='init_boot' else 96<<20),'exceeds observed partition capacity')
        results.append(fields)
    report={'aosp_commit':m22['COMMIT'],'busybox_sha256':sha(bb),'kernel_sha256':sha(k),'cpio_sha256':sha(raw),'ramdisk_sha256':sha(rd),'members':names,'images':results,'same_v4_payload_on_official_readback':True,'no_persistent_storage_required_by_init':True,'live_board_runtime_fdt_composition':'M37 accepted via actual Android userspace, not Linux kernel startup','physical_boot_tested':False,'flash_authorization_verified':False}
    (o/'VERIFIED.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps([{'role':r['role'],'bytes':r['fixture_bytes'],'sha256':r['fixture_sha256']} for r in results],indent=2))
if __name__=='__main__':main()
