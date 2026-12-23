"""Narrow acceptance-collector and intake regressions, without a fake VM result."""
import copy
from pathlib import Path
import runpy
import sys
import unittest

D=Path(__file__).resolve().parent
S=D.parent
sys.path.insert(0,str(D))
import joint
PASSIVE=runpy.run_path(str(S.parent/"board-integration/m16-passive.py"))
TOP="/nix/store/"+"1"*32+"-nixos-system-ylp-w00-27.05pre-git"


class BootCheck(unittest.TestCase):
    def test_actual_mount_order_tolerates_console_interleave_only(self):
        self.assertTrue(joint.early(self.serial(),TOP,"uefi")["actual_official_initrd_switch"])
        self.assertTrue(joint.early(self.serial(mount_first=True),TOP,"uefi")["actual_official_initrd_switch"])

    def serial(self,mount_first=False,mode="uefi"):
        mounts=["systemd[1]: Mounted /sysroot.","EXT4-fs (vda): mounted filesystem UUID r/w"]
        if mount_first:
            mounts.reverse()
        return "\n".join(["[ 0.000000] efi: EFI v2.7 by Debian distribution of EDK II",
           "Kernel command line: "+joint.boot_line(TOP),"Freeing initrd memory",
           "systemd[1]: Running in initrd.",*mounts,"systemd[1]: Switching root.",
           "<<< NixOS Stage 2 >>>","booting system configuration "+TOP,
           "M17_STAGE2="+TOP+" root=YLP-ROOTFS kernel=6.18.68 isolation=lo",
           *(["M13_EFI_ENTRY=shioos-test.conf"] if mode=="uefi" else []),
           "M17_BOOT_MODE="+mode])

    def test_no_selected_efi_id(self):
        with self.assertRaisesRegex(ValueError,"selection"):
            joint.early(self.serial().replace("M13_EFI_ENTRY=shioos-test.conf",""),TOP,"uefi")

    def test_initramfs_does_not_prove_switch(self):
        with self.assertRaisesRegex(ValueError,"actual-switch-root"):
            joint.early(self.serial().replace("Switching root.","Not switching."),TOP,"uefi")

    def test_real_root_cannot_be_sidecar(self):
        with self.assertRaisesRegex(ValueError,"of vda"):
            joint.early(self.serial().replace("(vda)","(vdb)"),TOP,"uefi")

    def test_direct_requires_complete_handoff_and_no_uefi_receipt(self):
        self.assertIsNone(joint.early(self.serial(mode="direct-initrd"),TOP,"direct-initrd")["selected_BLS_entry"])
        with self.assertRaisesRegex(ValueError,"unexpected unrelated"):
            joint.early(self.serial(mode="direct-initrd")+"\nM13_EFI_ENTRY=shioos-test.conf",TOP,"direct-initrd")

    def test_standard_kernel_must_receive_expected_command_line(self):
        with self.assertRaisesRegex(ValueError,"stock kernel"):
            joint.early(self.serial().replace("root=LABEL=YLP-ROOTFS ","root=LABEL=YLP-ROOTFS-TEST "),TOP,"uefi")

    def test_markers_are_json_and_individually_tagged(self):
        r=joint.parse_ordinary('systemd[23]: M17_BOARD={"phase":"pre"}\n'
               'M15_EGL={"native":true}\n[ 3.1416] sh[46]: M17_DESKTOP_PHASE=original-launcher-executed\n')
        self.assertEqual(r,([{"phase":"pre"}],[{"native":True}],[],["original-launcher-executed"]))


class FenceCheck(unittest.TestCase):
    def setUp(self):
        self.identity={"uid":15008,"gid":15008,"caps":{k:0 for k in joint.CAPS},"groups":[989,15008],
           "seat":{"Active":"yes","Seat":"seat0","Remote":"no"},"no_new_privs":True}
        self.a=dict(self.identity,phase="desktop",egl_display_driver="kms_swrast",renderer="llvmpipe (fixture)",
            egl_platform="GBM/0x31d7",gbm_backend="drm",gles_version="OpenGL ES 3.2 Mesa 26.3.1",
            egl_display_extensions=[joint.NATIVE,"EGL_KHR_fence_sync"],native_extension=True,
            native_sync_created=True,ordinary_sync_created=False,kernel_sync_file={"fences_final":1,
            "status_final":1,"pollin":True},rendered=True,udmabuf={"open":"okay"},drm_node="/dev/dri/card0",
            drm_fd_route="existing-seatd-lease",drm_kernel_driver="virtio_gpu",drm_transport="virtio-pci")

    def test_fence_keeps_complete_real_seat_groups(self):
        self.assertTrue(joint.genuine_fence(self.a,self.identity))
        self.assertFalse(joint.genuine_fence(dict(self.a,groups=[15008]),self.identity))
        self.assertFalse(joint.genuine_fence(dict(self.a,groups=[989,1000,15008]),self.identity))

    def test_no_inferred_capability_from_extensions_alone(self):
        for x in [dict(self.a,kernel_sync_file={}),dict(self.a,ordinary_sync_created=True),
                  dict(self.a,udmabuf={"open":"EACCES"}),dict(self.a,drm_fd_route="different"),
                  dict(self.a,kernel_sync_file={"fences_final":1,"status_final":0,"pollin":True})]:
            with self.subTest(changed=x):
                self.assertFalse(joint.genuine_fence(x,self.identity))

    def test_records_not_modified_on_failure(self):
        c=copy.deepcopy(self.a)
        c["kernel_sync_file"]["status_final"]=0
        before=copy.deepcopy(c)
        self.assertFalse(joint.genuine_fence(c,self.identity))
        self.assertEqual(c,before)


class InactiveCheck(unittest.TestCase):
    def test_only_relations_from_fixed_closure(self):
        n={"kernel/a.ko","kernel/b.ko"}
        self.assertEqual(PASSIVE["dependencies"](["kernel/a.ko: kernel/b.ko","kernel/b.ko:"],n),
                         {"kernel/a.ko":["kernel/b.ko"],"kernel/b.ko":[]})
        for x in [["kernel/a.ko: kernel/b.ko"],["kernel/a.ko: kernel/a.ko","kernel/b.ko:"],
                  ["kernel/a.ko: outside/b.ko","kernel/b.ko:"],["kernel/a.ko:","kernel/a.ko:","kernel/b.ko:"]]:
            with self.subTest(candidate=x), self.assertRaises(ValueError):
                PASSIVE["dependencies"](x,n)


if __name__=="__main__":
    unittest.main(verbosity=2)
