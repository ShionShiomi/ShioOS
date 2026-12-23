"""Offline negative controls for the M14 entry point, not live VM evidence."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from chain import Boot, INITRD_SHA, KERNEL_SHA, boot_line, entry_text, prepare, replay

GEN='/nix/store/h2cs5g9fbxbvw23ylb3g2ak66agwm06q-nixos-system-ylp-w00-27.05pre-git'
MOUNT='[   30.110000] systemd[1]: Mounted /sysroot.'
SWITCH='[   36.000000] systemd[1]: Switching root.'
MCP='[  110.370000] guest-bootstrap.sh[600]: SHIO_M6_EVIDENCE={"mcp_tool_calls":3}'
PRE='[  100.170000] sidecar[270]: M11_BOARD_MODULES={"uid":15008,"phase":"pre"}'
POST='[  155.110000] sidecar[280]: M11_BOARD_MODULES={"uid":15008,"phase":"post"}'


def trace(efi=False):
    parts=[f'[    0.000000] Kernel command line: {boot_line(GEN)}',
           '[    6.480000] Freeing initrd memory: 28996K',
           '[    9.510000] systemd[1]: Running in initrd.',MOUNT,
           '[   30.420000] EXT4-fs (vda): mounted filesystem sample r/w',
           f'[   35.000000] initrd-nixos-activation-start[192]: {GEN}/init is not a NixOS system - not activating',
           SWITCH,'<<< NixOS Stage 2 >>>',f'[   38.300000] booting system configuration {GEN}',
           f'[   88.220000] stage1-entry.sh[385]: M14_STAGE2={GEN} root=YLP-ROOTFS kernel=6.18.68 isolation=lo']
    if efi:
        parts.insert(1,'[    0.000000] efi: EFI v2.7 by Debian distribution of EDK II')
        parts.append('[   89.980000] stage1-entry.sh[386]: M13_EFI_ENTRY=shioos-test.conf')
    parts += ['[   90.110000] stage1-entry.sh[385]: M14_BOOT_MODE='+('uefi' if efi else 'direct-initrd'),
              PRE,MCP,'[  111.000000] guest-bootstrap.sh[600]: SHIO_M6_CAPTURE=window',POST,
              '[  156.000000] guest-bootstrap.sh[600]: SHIO_M6_RETURN=0',
              '[  157.000000] stage1-entry.sh[385]: M14_COMPLETE=multi-user-active',
              '[  169.000000] reboot: Power down']
    return '\n'.join(parts)


class Contract(unittest.TestCase):
    def setUp(self):
        self.b=Boot(GEN,Path('/not-used-for-serial'))

    def test_direct_requires_both_initrd_and_real_switch(self):
        self.assertTrue(self.b.verify_serial(trace())['actual_stock_initrd'])
        for signal in (SWITCH,'systemd[1]: Running in initrd.','Freeing initrd memory: 28996K'):
            with self.subTest(signal=signal),self.assertRaises(ValueError):
                self.b.verify_serial(trace().replace(signal,'absent'))

    def test_cannot_substitute_direct_init_for_root_discovery(self):
        with self.assertRaisesRegex(ValueError,'root or generation'):
            self.b.verify_serial(trace().replace('root=LABEL=YLP-ROOTFS','root=/dev/vda'))

    def test_mounted_syroot_alone_is_not_success(self):
        with self.assertRaisesRegex(ValueError,'actual-switch-root'):
            self.b.verify_serial(trace().replace(SWITCH,'Failed to switch root: os-release missing'))

    def test_ext4_driver_log_order_may_differ(self):
        s=trace().replace(MOUNT,'').replace('mounted filesystem sample r/w','mounted filesystem sample r/w\n'+MOUNT)
        self.assertEqual(self.b.verify_serial(s)['active_device'],'virtio /dev/vda')
        with self.assertRaisesRegex(ValueError,'early ext4'):
            self.b.verify_serial(s.replace('EXT4-fs (vda)','EXT4-fs (vdb)'))

    def test_running_stage2_cannot_use_foreign_generation(self):
        with self.assertRaisesRegex(ValueError,'same-active-generation'):
            self.b.verify_serial(trace().replace('M14_STAGE2='+GEN,'M14_STAGE2=/wrong-generation'))

    def test_ordered_joint_gates_cannot_use_separate_or_incomplete_runs(self):
        for corrupt in (trace().replace(PRE,POST).replace(MCP,PRE+'\n'+MCP),
                        trace().replace(POST,'no final board verification'),
                        trace().replace(MCP,'no active session'),
                        trace().replace('M14_COMPLETE=multi-user-active','no final systemd observation'),
                        trace().replace('reboot: Power down','host terminated VM')):
            with self.subTest(corrupt=corrupt[-130:]),self.assertRaises(ValueError):
                self.b.verify_serial(corrupt)

    def test_partial_early_trace_is_labeled_noncompleted(self):
        s=trace().split(PRE,1)[0]
        self.assertFalse(self.b.verify_serial(s,end=False)['clean_guest_shutdown'])
        with self.assertRaises(ValueError):
            self.b.verify_serial(s)

    def test_efi_must_confirm_selected_entry_from_actual_guest(self):
        e=Boot(GEN,Path('/unused'),Path('/uefi'),Path('/fat'))
        self.assertEqual(e.verify_serial(trace(efi=True))['efi_bls_entry'],'shioos-test.conf')
        for s in (trace(efi=True).replace('M13_EFI_ENTRY=shioos-test.conf','M13_EFI_ENTRY=other.conf'),
                  trace(efi=True).replace('efi: EFI v2.7 by Debian distribution of EDK II',''),trace()):
            with self.assertRaises(ValueError):
                e.verify_serial(s)

    def test_efi_launch_has_no_direct_linux_options(self):
        with tempfile.TemporaryDirectory() as s:
            p=Path(s);fw=p/'generic.fd';fw.write_bytes(b'test');esp=p/'esp';esp.mkdir()
            e=Boot(GEN,p/'unused-initrd',fw,esp)
            argv=e.qemu_args(p/'nonexistent-kernel')
            self.assertFalse({'-kernel','-initrd','-append'}&set(argv));self.assertIn('-bios',argv)
            self.assertIn('virtio-blk-pci,drive=m14esp,bootindex=1',argv)

    def test_direct_uses_unchanged_initrd_and_named_stage2_init(self):
        with tempfile.TemporaryDirectory() as s:
            p=Path(s);k=p/'kernel';i=p/'early';k.touch();i.touch();b=Boot(GEN,i)
            argv=b.qemu_args(k)
            self.assertEqual(argv[:4],['-kernel',str(k),'-initrd',str(i)])
            self.assertIn('init='+GEN+'/init',argv[-1])

    def test_no_bad_generation_or_arbitrary_sidecar_commands(self):
        with self.assertRaises(ValueError):
            boot_line(GEN+' systemd.run=/arbitrary')
        self.assertEqual(boot_line(GEN).count('systemd.run='),1)
        self.assertIn('systemd.run=/mnt/shio-m6/stage1-entry.sh',entry_text(GEN))

    def test_replay_disagrees_with_wrong_host_generation(self):
        import json
        from types import SimpleNamespace
        with tempfile.TemporaryDirectory() as s:
            p=Path(s); serial=p/'serial'; host=p/'qmp-host';serial.write_text(trace(efi=True))
            host.write_text(json.dumps({'m14_stage1':{'genuine_generation':'foreign'},'rootfs_sha256':'same'}))
            args=SimpleNamespace(generation=GEN,boot_mode='uefi',serial=serial,host=host,frames=p,rootfs=p/'image')
            import sys
            sys.path.insert(0,str(Path(__file__).parents[1]/"m10"))
            import replay_clock
            with patch.object(replay_clock,'replay',return_value=dict(m11_board=True,m11_native_display=True,mcp_tool_calls=3,rootfs_sha256='same')):
                with self.assertRaisesRegex(ValueError,'disagree'):
                    replay(args)

    def test_replay_requires_board_checks_from_same_guest(self):
        from types import SimpleNamespace
        with tempfile.TemporaryDirectory() as s:
            p=Path(s);serial=p/'serial';serial.write_text(trace(efi=True).replace(POST,'missing'))
            args=SimpleNamespace(generation=GEN,boot_mode='uefi',serial=serial)
            with self.assertRaisesRegex(ValueError,'board-post'):
                replay(args)

    def test_prepare_rejects_other_assets_before_writing(self):
        with tempfile.TemporaryDirectory() as s:
            p=Path(s);k=p/'kernel';i=p/'early';e=p/'bootmgr'
            for x in (k,i,e): x.write_bytes(b'fake')
            with self.assertRaisesRegex(ValueError,'unknown official'):
                prepare(p/'esp',GEN,k,i,e)
            self.assertFalse((p/'esp').exists())

    def test_root_and_sidecar_have_to_be_physically_readonly_files(self):
        from types import SimpleNamespace
        with tempfile.TemporaryDirectory() as s:
            p=Path(s);k=p/'kernel';i=p/'early';r=p/'root';f=p/'sidecar'
            for x in (k,i,r,f): x.touch()
            f.chmod(0o444)
            args=SimpleNamespace(kernel=k,rootfs=r,payload=f,m10_shell_clock=True,gles_control=False,
                                 console_control=False,compact=False,m10_early=False,m10_profile=False)
            with patch('chain.sha', side_effect=lambda x: KERNEL_SHA if x==k else INITRD_SHA):
                with self.assertRaisesRegex(ValueError,'read-only host'):
                    Boot(GEN,i).validate(args)
                r.chmod(0o444)
                Boot(GEN,i).validate(args)


if __name__=='__main__':
    unittest.main()
