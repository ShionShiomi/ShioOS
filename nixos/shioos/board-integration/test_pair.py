# SPDX-License-Identifier: MIT
"""Unit and end-to-end tests; tiny ext4 files here are synthetic, not bootable."""
import importlib.util,json,os,struct,subprocess,tempfile,unittest
from pathlib import Path
sp=importlib.util.spec_from_file_location('board_pair',Path(__file__).with_name('board_pair.py'))
m=importlib.util.module_from_spec(sp);sp.loader.exec_module(m)
GEN='/nix/store/'+'a'*32+'-nixos-system-ylp-w00-27.05pre-git'
D='/nix/store/'+'b'*32+'-shio-denial-0.7.6-aarch64-linux'
M='/nix/store/'+'c'*32+'-mcp'
class Inputs(unittest.TestCase):
    def test_bad_release_rejected_first(self):
        with tempfile.TemporaryDirectory() as t:
            top=Path(t); (top/'include/config').mkdir(parents=True);(top/'include/config/kernel.release').write_text('7.4.0-rc6-ylp-preview\n')
            with self.assertRaisesRegex(ValueError,"kernel.release"): m.built(top,top)
    def test_wrong_board_header(self):
        with tempfile.TemporaryDirectory() as t:
            top=Path(t); f=top/'a.ko';f.write_bytes(b'\0'*64)
            with self.assertRaisesRegex(ValueError,'module not'):m.module_meta(f)
    def test_duplicate_order(self):
        with tempfile.TemporaryDirectory() as t:
            top=Path(t);(top/'modules.order').write_text('drivers/aa.o\n'*34)
            with self.assertRaisesRegex(ValueError,'unique'):m.order_list(top)
    def test_rejects_traversal_and_symlinks(self):
        with tempfile.TemporaryDirectory() as t:
            top=Path(t);(top/'x').write_text('ok');(top/'alias').symlink_to('x')
            for p in ('../x','./x','/x','alias','x//x'):
                with self.subTest(p=p),self.assertRaises((OSError,ValueError)):m.named_file(top,p)
    def test_no_fake_file_as_ext4(self):
        with tempfile.TemporaryDirectory() as t:
            f=Path(t)/'file';f.write_bytes(b'x'*4096)
            with self.assertRaisesRegex(ValueError,'not YLP'):m.stage2(f,GEN)
    def test_no_overwrite(self):
        with tempfile.TemporaryDirectory() as t:
            top=Path(t);out=top/'existing';out.write_text('keep')
            with self.assertRaisesRegex(ValueError,'exists'):m.cli(['pack','--obj',t,'--out',str(out)])
            self.assertEqual(out.read_text(),'keep')
    def test_reject_symlink_in_payload(self):
        with tempfile.TemporaryDirectory() as t:
            top=Path(t);(top/'other').symlink_to('/dev/null')
            with self.assertRaisesRegex(ValueError,'symlink'):m.filemap(top)
class Images(unittest.TestCase):
    def img(self,t,arch=183,label='YLP-ROOTFS',init=None,break_mcp=False):
        r=Path(t)/'root';r.mkdir()
        def to(p): return r/p.lstrip('/')
        def put(p,b):
            x=to(p);x.parent.mkdir(parents=True,exist_ok=True);x.write_bytes(b)
        def link(p,d):
            x=to(p);x.parent.mkdir(parents=True,exist_ok=True);x.symlink_to(d)
        link('/init',init or GEN+'/init');link('/sbin/init',GEN+'/init');link('/nix/var/nix/profiles/system',GEN)
        put(GEN+'/init',b'#!/test\n');put(GEN+'/etc/shio/desktop',b'denial\n')
        put(GEN+'/etc/shio/mcp.json',json.dumps({'mcpServers':{'shio':{'command':M+'/bin/shioctl','args':['mcp' if not break_mcp else 'wrong']}}}).encode())
        put(M+'/bin/shioctl',b'x');link(GEN+'/sw/bin/shioctl',M+'/bin/shioctl')
        link(GEN+'/sw/bin/denial-session',D+'/bin/denial-session');put(D+'/bin/denial-session',b'd')
        hdr=bytearray(96);hdr[:7]=bytes.fromhex('7f454c46020101'); struct.pack_into('<HH',hdr,16,3,arch)
        put(D+'/bin/deniald',hdr);put(D+'/lib/denial/flutter/lib/libflutter_engine.so',hdr)
        f=Path(t)/'test.ext4'
        with f.open('xb') as fp:fp.truncate(16<<20)
        subprocess.run(['mke2fs','-q','-F','-t','ext4','-L',label,'-d',r,f],check=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
        return f
    def test_valid_synthetic_ext4(self):
        with tempfile.TemporaryDirectory() as t:
            f=self.img(t);before=m.digest(f);res=m.stage2(f,GEN)
            self.assertTrue(res['denial_and_flutter_aarch64']);self.assertEqual(before,m.digest(f))
    def test_wrong_arch(self):
        with tempfile.TemporaryDirectory() as t:
            with self.assertRaisesRegex(ValueError,'not ARM64'):m.stage2(self.img(t,arch=62),GEN)
    def test_wrong_generation_rejected(self):
        with tempfile.TemporaryDirectory() as t:
            with self.assertRaisesRegex(ValueError,'wrong generation'):m.stage2(self.img(t,init=GEN.replace('a'*32,'d'*32)+'/init'),GEN)
    def test_wrong_volume_label(self):
        with tempfile.TemporaryDirectory() as t:
            with self.assertRaisesRegex(ValueError,'not YLP'):m.stage2(self.img(t,label='GENERIC'),GEN)
    def test_wrong_mcp_entry(self):
        with tempfile.TemporaryDirectory() as t:
            with self.assertRaisesRegex(ValueError,'wrong MCP'):m.stage2(self.img(t,break_mcp=True),GEN)
if __name__=='__main__':unittest.main(verbosity=2)
