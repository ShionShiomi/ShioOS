#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Offline M49 triplet verification and packaging. Opens regular files only.
No device access, flashing commands, or security changes."""
from pathlib import Path
import argparse, gzip, hashlib, json, os, re, struct, subprocess, tempfile, uuid, zipfile, zlib
PAGE=4096
ROOT_SIZE=2677014528
ROOT_SHA='069413d0b681960bd24c0693eba78163970fe95f4ebc898fe52a6ebdfb631f17'
EXPECT={
 'boot.img':'f824505b77527e14a76885bee54a2ae74fd737e629cc297742bdb2f016bdf373',
 'recovery_a.img':'114c89a5e42e4c00d487f5598fd3943cded51085507e0e37dde0fe3d409c108a',
 'userdata.img':'6ca1d04840d639b87da0416b1b9ca99d5fa2fe6429cfc5ee4bcc8766471b1d52'}
ROOT_UUID=uuid.UUID('44444444-4444-4444-8888-888888888888')
NAMES=('Image','board.dtb','initramfs.cpio.gz','cmdline')
CMD=b'shio.install=ylp-single-v1 fstab=no systemd.gpt_auto=0 console=tty0 loglevel=7\n'
def need(x,msg):
 if not x:raise ValueError(msg)
def sha(b):return hashlib.sha256(b).hexdigest()
def file_sha(p):
 need(p.is_file() and not p.is_symlink(),'regular file only')
 with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def fsck(tool,p):
 r=subprocess.run([str(tool),'-f','-n',str(p)],capture_output=True,text=True)
 need(r.returncode==0,f'e2fsck failed {p.name}: {r.stdout[-500:]} {r.stderr[-500:]}')
def dump(tool,img,path,dst):
 # Fixed path literals and private temp files, no input-dependent command execution.
 r=subprocess.run([str(tool),'-R',f'dump {path} {dst}',str(img)],capture_output=True,text=True)
 need(r.returncode==0 and dst.is_file(),f'debugfs failed {path}')
 return dst.read_bytes()
def sparse(src,raw):
 total=0;h=hashlib.sha256();c=0;z=bytes(PAGE)
 with src.open('rb') as f,raw.open('xb') as g:
  hdr=f.read(28)
  magic,major,minor,hs,cs,bs,nb,nc,expected=struct.unpack('<I4H4I',hdr)
  need((magic,major,minor,hs,cs,bs)==(0xed26ff3a,1,0,28,12,PAGE),'sparse header')
  need(nb*bs==ROOT_SIZE and nc==174,'root extent')
  for _ in range(nc):
   t,res,n,size=struct.unpack('<HHII',f.read(12))
   need(res==0 and 0<n<=4096,'sparse chunk')
   if t==0xcac1:
    need(size==12+n*bs,'RAW chunk size');d=f.read(n*bs);need(len(d)==n*bs,'RAW truncated');g.write(d)
   elif t==0xcac2:
    need(size==16 and f.read(4)==bytes(4),'zero FILL chunk');d=z*n;g.seek(len(d),1)
   else:raise ValueError('unexpected sparse chunk')
   total+=len(d);h.update(d);c=zlib.crc32(d,c)
  g.truncate(total)
  need(not f.read(1) and total==ROOT_SIZE and h.hexdigest()==ROOT_SHA and c==expected,'sparse reconstruction')
 return {'expanded_bytes':total,'expanded_sha256':h.hexdigest(),'crc32':f'{c:08x}','chunks':nc}
def cpio_init(b):
 o=0;files={}
 while True:
  need(b[o:o+6]==b'070701','CPIO magic');v=[int(b[o+6+i*8:o+14+i*8],16) for i in range(13)]
  length,namesz=v[6],v[11];o+=110
  n=b[o:o+namesz];need(n.endswith(b'\0'),'CPIO name');name=n[:-1].decode();o=(o+namesz+3)&~3
  d=b[o:o+length];need(len(d)==length,'CPIO data');o=(o+length+3)&~3
  if name=='TRAILER!!!':break
  need(name not in files,'duplicate CPIO file');files[name]=(v[1],d)
 need(set(files)=={'bin','dev','proc','sys','run','newroot','dev/console','dev/null','bin/busybox','init'},'CPIO set')
 bb=files['bin/busybox'][1];need(bb[:4]==b'\x7fELF' and bb[4:6]==b'\x02\x01' and struct.unpack_from('<H',bb,18)[0]==183,'ARM64 BusyBox')
 return files['init'][1]
def main():
 p=argparse.ArgumentParser()
 for k in ('boot','recovery','userdata','init-script','copyright','debugfs','e2fsck','avbtool','out'):p.add_argument('--'+k,required=True,type=Path)
 a=p.parse_args()
 paths={'boot.img':a.boot,'recovery_a.img':a.recovery,'userdata.img':a.userdata}
 need(not a.out.exists(),'new output only')
 for name,path in paths.items():need(file_sha(path)==EXPECT[name],name+' SHA-256')
 b=a.boot.read_bytes()
 need(len(b)==100663296 and b[:8]==b'ANDROID!' and struct.unpack_from('<I',b,40)[0]==4 and struct.unpack_from('<I',b,8)[0]==0x200000 and b[4096+56:4096+60]==b'ARMd' and b[-64:-60]==b'AVBf','M48 boot structure')
 subprocess.run(['python3',str(a.avbtool),'verify_image','--image',str(a.boot)],check=True)
 sel=b[4096+0x100:4096+0x100+188]
 need(sel[:8]==b'YLP181CG' and struct.unpack_from('<I',sel,8)[0]==0 and any(sel[12:28]),'selection contract')
 sizes=struct.unpack_from('<4I',sel,28);digests=[sel[44+32*i:76+32*i].hex() for i in range(4)];fs_uuid=sel[-16:]
 need(a.recovery.stat().st_size==67108864,'recovery capacity')
 with a.recovery.open('rb') as f:
  f.seek(1024);sb=f.read(1024)
 need(sb[56:58]==b'\x53\xef' and sb[104:120]==fs_uuid,'recovery ext4 UUID')
 fsck(a.e2fsck,a.recovery)
 print('Recovery ext4 clean; selection UUID matched',flush=True)
 with tempfile.TemporaryDirectory(prefix='m49-verify-') as t:
  tmp=Path(t);files={}
  for i,name in enumerate(NAMES):
   d=dump(a.debugfs,a.recovery,'/'+name,tmp/name)
   need(len(d)==sizes[i] and sha(d)==digests[i],f'selection binding {name}')
   files[name]=d
  need(files['cmdline']==CMD,'cmdline contract')
  k=files['Image'];need(k[56:60]==b'ARMd' and struct.unpack_from('<Q',k,8)[0]==0 and len(k)<=struct.unpack_from('<Q',k,16)[0]<=32*1024*1024,'kernel format')
  need(cpio_init(gzip.decompress(files['initramfs.cpio.gz']))==a.init_script.read_bytes(),'exact M41 init')
  print('All four recovery files matched sealed hashes and M41 init script',flush=True)
  raw=tmp/'root.ext4';root=sparse(a.userdata,raw)
  with raw.open('rb') as f:f.seek(1024);sb=f.read(1024)
  need(sb[56:58]==b'\x53\xef' and sb[104:120]==ROOT_UUID.bytes,'root ext4 identity')
  fsck(a.e2fsck,raw)
  for i,(name,digest) in enumerate([
  ('/nix/store/03g549wxqi07rd96r4xv4gy2qd2m342j-nixos-system-ylp-w00-27.05pre-git/init','fef51411cbafd8256be6cc0cd4e759c90755627653bd7a324bad4c09167d3366'),
  ('/nix/store/68g78bby5y2m9agwc2rvi3j5phmqkma1-shioctl-actions-0.2.0/libexec/shio-actions/processes.py','03c9b3899a445d4a3b500b57a552c0fa59d9cab3a8e23dae6ab2b5f106f39f2c')]):
   need(sha(dump(a.debugfs,raw,name,tmp/('root-check'+str(i))))==digest,'root generation binding')
  print('Sparse fully decoded, ext4 clean, NixOS generation + AI action hashes matched',flush=True)
  manifest={'schema':'shioos-m49-complete-v1','device':'HONOR YLP-W00 VB','boot_chain':'M48 U-Boot -> M45 ext4 recovery content -> M41 init -> M28 NixOS','files':{n:{'bytes':p.stat().st_size,'sha256':EXPECT[n],'partition':{'boot.img':'boot_a','recovery_a.img':'recovery_a','userdata.img':'userdata'}[n]} for n,p in paths.items()},'verified_recovery_contents':{n:{'bytes':sizes[i],'sha256':digests[i]} for i,n in enumerate(NAMES)},'root':root,'root_uuid':str(ROOT_UUID),'physical_boot_verified':False,'device_written':False,'flash_transport_verified':False,'root_sized_for_single_download':False}
  readme=Path(__file__).with_name('PACKAGE-README.md').read_bytes()
  sums=''.join(EXPECT[n]+'  '+n+'\n' for n in paths)
  print('Writing complete archive',flush=True)
  with zipfile.ZipFile(a.out,'x',compression=zipfile.ZIP_DEFLATED,compresslevel=3,allowZip64=True) as z:
   for n,path in paths.items():z.write(path,n)
   z.writestr('README.md',readme);z.writestr('manifest.json',json.dumps(manifest,indent=2,ensure_ascii=False)+'\n');z.writestr('SHA256SUMS',sums);z.write(a.copyright,'BUSYBOX-COPYRIGHT')
  with zipfile.ZipFile(a.out) as z:
   for name in paths:
    with z.open(name) as f:need(hashlib.file_digest(f,'sha256').hexdigest()==EXPECT[name],'ZIP readback '+name)
   need(z.read('SHA256SUMS').decode()==sums and json.loads(z.read('manifest.json'))==manifest,'metadata readback')
 print('archive bytes',a.out.stat().st_size,'sha256',file_sha(a.out),flush=True)
if __name__=='__main__':main()
