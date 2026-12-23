import errno
import json
import os
import unittest
import subprocess
import sys
import tempfile
from pathlib import Path

from egl_probe import SYNC_IOC_FILE_INFO, sync_info, node_path
from evaluate import assess, identity, positive, negative, against_same_choice
from run_live import parse_serial


def baseline(phase="no-local-seat"):
    return {"phase":phase,"uid":15008,"gid":15008,"groups":[15008],"no_new_privs":True,
            "caps":dict.fromkeys(("CapInh","CapPrm","CapEff","CapBnd","CapAmb"),0),
            "rendered":True,"egl_platform":"GBM/0x31d7","egl_version":"1.5",
            "egl_vendor":"Mesa Project","gbm_backend":"drm","drm_node":"/dev/dri/renderD128",
            "drm_kernel_driver":"virtio_gpu","drm_caps":{"syncobj":{"return":0,"value":1}},
            "egl_display_driver":"kms_swrast","renderer":"llvmpipe (LLVM example)",
            "gles_version":"OpenGL ES 3.2 Mesa 26.3.1",
            "driver_request":"default-llvmpipe","udmabuf":{"open":"EACCES"},
            "egl_display_extensions":["EGL_KHR_fence_sync"],
            "native_extension":False,"native_sync_created":False,"ordinary_sync_created":True}


def native():
    o = baseline("normal-seat")
    o["egl_display_extensions"].append("EGL_ANDROID_native_fence_sync")
    o.update(native_extension=True,native_sync_created=True,ordinary_sync_created=False,
             kernel_sync_file={"status_initial":1,"status_final":1,"fences":1,"fences_final":1,"pollin":True},
             udmabuf={"open":"okay"},seat={"Active":"yes","Seat":"seat0"})
    return o


class Acceptance(unittest.TestCase):
    def test_same_choice_genuine_pair(self):
        a,b=baseline(),native()
        self.assertTrue(negative(a) and positive(b) and against_same_choice(a,b))
        self.assertEqual(len(assess({"measurements":[a,b]})["matched_access_contrasts"]),1)

    def test_quote_merely_does_not_prove_historical(self):
        self.assertFalse(assess({"measurements":[baseline(),native()]})["historical_M14b_acl_or_udev_state_proven"])

    def test_unverified_poweroff_rejects(self):
        self.assertFalse(assess({"measurements":[native()]})["native_support_under_existing_seat_verified"])

    def test_closed_observed_positive(self):
        o=dict(qemu_rc=0,matrix_task_exit=0,sha_unchanged=True,all_drives_readonly=True,
               clean_poweroff=True,real_switch_root=True,host_network_to_guest=False,measurements=[native()])
        self.assertTrue(assess(o)["native_support_under_existing_seat_verified"])

    def test_verified_fence_with_later_desktop_gate_failure(self):
        o=dict(qemu_rc=0,matrix_task_exit=66,sha_unchanged=True,all_drives_readonly=True,
               clean_poweroff=True,real_switch_root=True,host_network_to_guest=False,
               measurements=[baseline(),native()])
        report=assess(o)
        self.assertFalse(report["suite_closed"])
        self.assertTrue(report["native_support_under_existing_seat_verified"])
        self.assertEqual(len(report["matched_access_contrasts"]),1)

    def test_refuse_claimed_extension_without_file(self):
        a=native()
        del a["kernel_sync_file"]
        self.assertFalse(positive(a))

    def test_refuse_zero_kernel_fences(self):
        a=native()
        a["kernel_sync_file"]["fences_final"]=0
        self.assertFalse(positive(a))

    def test_refuse_unobserved_fbo(self):
        a=native()
        a["rendered"]=False
        self.assertFalse(positive(a))

    def test_refuse_accidental_wider_access(self):
        a=native()
        a["groups"].append(3)
        self.assertFalse(identity(a))
        self.assertFalse(positive(a))

    def test_refuse_fake_negative_unknown(self):
        a=baseline()
        a["probe_error"]="fixture failure"
        self.assertFalse(negative(a))

    def test_different_driver_not_same_comparison(self):
        b=native()
        b["renderer"]="virgl"
        self.assertFalse(against_same_choice(baseline(),b))

    def test_duplicate_phases_fail_closed(self):
        with self.assertRaises(ValueError):
            assess({"measurements":[native(),native()]})

    def test_node_bounds(self):
        self.assertIsNone(node_path(b"/dev/../private"))
        self.assertEqual(node_path(b"/dev/dri/renderD128"),"/dev/dri/renderD128")

    def test_not_pollable_eventfd_as_sync_file(self):
        fd=os.eventfd(1,os.EFD_CLOEXEC)
        try:
            with self.assertRaises(OSError) as cm:
                sync_info(fd)
            self.assertIn(cm.exception.errno,{errno.ENOTTY,errno.EINVAL})
        finally: os.close(fd)

    def test_isolated_entry_checks_real_gate_conditions(self):
        o=native()
        o.update(phase="desktop",drm_node="/dev/dri/card0",drm_transport="virtio-pci",
                 drm_fd_route="existing-seatd-lease",drm_kernel_driver="virtio_gpu")
        script=Path(__file__).with_name("desktop_check.py")
        with tempfile.TemporaryDirectory() as work:
            p=Path(work)/"evidence.json"
            p.write_text(json.dumps({"measurements":[o]}))
            cmd=[sys.executable,"-IB",str(script),"--gate-record",str(p)]
            proc=subprocess.run(cmd,text=True,capture_output=True,timeout=4)
            self.assertEqual(proc.returncode,0,proc.stderr)
            self.assertIn("M15_OFFLINE_GATE_REPLAY=verified-record-only",proc.stdout)
            o["drm_kernel_driver"]="virtio-pci"
            p.write_text(json.dumps({"measurements":[o]}))
            refused=subprocess.run(cmd,text=True,capture_output=True,timeout=4)
            self.assertNotEqual(refused.returncode,0)
            self.assertIn("no stock EGL native sync_file",refused.stderr)

    def test_parse_only_exact_marker_with_timestamps(self):
        obj=native()
        log="[  44.00] sh[123]: M15_EGL="+json.dumps(obj)+"\r\n"
        log += "failed: M15_EGL={}\nM15_PROBE_END=normal-seat:0\nM15_MATRIX_RETURN=0\n"
        log += "Starting Switch Root...\nStarting NixOS Activation...\n[ 99.99] reboot: Power down\n"
        out=parse_serial(log)
        self.assertEqual(out["measurements"],[obj])
        self.assertTrue(out["clean_poweroff"] and out["real_switch_root"])

    def test_no_permission_data_from_absence(self):
        self.assertEqual(parse_serial("copy text M15_EGL={}\n")["measurements"],[])


if __name__=="__main__":
    unittest.main()
