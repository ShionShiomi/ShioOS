# SPDX-License-Identifier: MIT
"""Exercise the published CLI against a real *local* staged set, without altering it."""
import argparse,hashlib,json,os,shutil,subprocess,sys,tempfile
from pathlib import Path
HERE=Path(__file__).resolve().parent
def sha(p):
 h=hashlib.sha256()
 with p.open('rb') as f:
  for block in iter(lambda:f.read(1<<18),b''):h.update(block)
 return h.hexdigest()
def main():
 p=argparse.ArgumentParser();p.add_argument('--board',required=True,type=Path);p.add_argument('--rootfs',required=True,type=Path)
 p.add_argument('--generation',required=True); args=p.parse_args();src=args.board.resolve(strict=True);cases=[]
 def reject(name,argv,fragment):
  r=subprocess.run([sys.executable,'-IB',str(HERE/'board_pair.py'),*map(str,argv)],text=True,capture_output=True)
  if r.returncode==0 or fragment not in r.stderr:raise AssertionError((name,r.returncode,r.stderr))
  cases.append(name)
 def save_json(p,v):
  p.unlink();p.write_text(json.dumps(v,sort_keys=True)+'\n')
 with tempfile.TemporaryDirectory(prefix='shio-board-negative-') as tmp:
  t=Path(tmp)
  def clone(n):
   # Independent copies including metadata: no hard links to the real build.
   b=t/n;shutil.copytree(src,b)
   # Nix-store sources may be read-only. Only these temp copies become writable.
   for q in [b,*b.rglob('*')]:q.chmod(0o700 if q.is_dir() else 0o600)
   return b
  b=clone('meta');p=b/'board.json';d=json.loads(p.read_text());d['flashable']=True;save_json(p,d)
  reject('false-flashable-label',['verify-board','--board',b],'not the pinned non-flashable profile')
  b=clone('extra');(b/'boot.img').write_bytes(b'not-a-boot-image');p=b/'board.json';d=json.loads(p.read_text())
  d['files']['boot.img']={'bytes':(b/'boot.img').stat().st_size,'sha256':sha(b/'boot.img')};save_json(p,d)
  reject('unrelated-payload-even-with-updated-manifest',['verify-board','--board',b],'unexpected file')
  b=clone('module');target=next(b.rglob('ylp-oem.ko'));key=target.relative_to(b).as_posix()
  with target.open('r+b') as q:
   byte=q.read(1);q.seek(0);q.write(bytes([byte[0]^1]))
  p=b/'board.json';d=json.loads(p.read_text());d['files'][key]['sha256']=sha(target);save_json(p,d)
  reject('modified-module-even-with-updated-manifest',['verify-board','--board',b],'wrong kernel module set')
  b=clone('index');idx=next(b.rglob('modules.dep'));withfile=idx.read_text().splitlines();idx.write_text('\n'.join(withfile[1:])+'\n')
  p=b/'board.json';d=json.loads(p.read_text());d['files'][idx.relative_to(b).as_posix()]={'bytes':idx.stat().st_size,'sha256':sha(idx)};save_json(p,d)
  reject('missing-dependency-index-entry',['verify-board','--board',b],'incomplete module index')
  alt='/nix/store/aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa-nixos-system-ylp-w00-27.05pre-git'
  reject('same-board-label-but-wrong-stage2-generation',['pair','--board',src,'--rootfs',args.rootfs,'--generation',alt,'--report',t/'bad.json'],'wrong generation')
  reject('default-stage2-does-not-fake-inactive-module-data',['pair','--board',src,'--rootfs',args.rootfs,'--generation',args.generation,'--expect-module-tree','--report',t/'bad2.json'],'debugfs read failed')
  assert not (t/'bad.json').exists() and not (t/'bad2.json').exists()
 print(json.dumps({'real_artifact_negative_cases_passed':cases,'original_inputs_modified':False},indent=2))
if __name__=='__main__':main()
