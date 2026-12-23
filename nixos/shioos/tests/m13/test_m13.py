"""Local negative controls for the M13 serial/source harness (not VM evidence)."""
import json
from pathlib import Path
import subprocess
import tempfile
import unittest

import guest_probe
import verify

GEN = "/nix/store/h2cs5g9fbxbvw23ylb3g2ak66agwm06q-nixos-system-ylp-w00-27.05pre-git"
SW = "systemd[1]: Switching root."
MT = "systemd[1]: Mounted /sysroot."
EX = "EXT4-fs (vda): mounted filesystem TEST r/w"
A = "systemd[1]: Finished NixOS Activation."
I = "systemd[1]: Running in initrd."
NOACT = "initrd-nixos-activation-start[205]: "+GEN+"/init is not a NixOS system - not activating"
READBACK = dict(uid=15008,no_new_privs=True,cap_eff=0,cap_prm=0,cap_bnd=0,mcp_tool_calls=3,
    mcp_protocol="2025-11-25",mcp_tools=["shio_desktop_evidence","shio_service_status","shio_system_summary"],
    os_id="nixos",kernel_version="6.18.68",multi_user_active=True,display_manager="not-found",
    graphics_runtime_tested=False,board_names_checked=36,board_named_modules_active=0,board_data_tree_present=False)


def record(*,data=None,efi=False):
    return "\n".join(("Kernel command line: "+verify.cmdline(GEN),"Freeing initrd memory: 123K",I,MT,EX,NOACT,A,SW,
          "<<< NixOS Stage 2 >>>","booting system configuration "+GEN,
          "M13_STAGE2="+GEN+" root=YLP-ROOTFS kernel=6.18.68 isolation=lo", "M13_EFI="+("observed\nM13_EFI_ENTRY=shioos-test.conf" if efi else "not-observed"),
          "M13_SYSTEMD=multi-user-active","M13_MCP="+json.dumps(READBACK if data is None else data),
          "M13_GUEST_RETURN=0 phase=complete","reboot: Power down"))


class Trace(unittest.TestCase):
    def test_full_real_initrd_shape(self):
        self.assertEqual(verify.verify_trace(record(),GEN)["stage2"]["mcp_tool_calls"],3)

    def test_efi_must_be_an_observed_mode(self):
        with self.assertRaises(ValueError):
            verify.verify_trace(record(),GEN,True)
        self.assertTrue(verify.verify_trace(record(efi=True),GEN,True)["efi_observed"])

    def test_efi_requires_selected_boot_entry(self):
        with self.assertRaisesRegex(ValueError,"loader entry not observed"):
            verify.verify_trace(record(efi=True).replace("M13_EFI_ENTRY=shioos-test.conf",""),GEN,True)

    def test_efi_variable_decodes_only_expected_entry(self):
        with tempfile.TemporaryDirectory() as x:
            p=Path(x)/"efi-variable";p.write_bytes(b"\x06\x00\x00\x00"+"shioos-test.conf\x00".encode("utf-16-le"))
            self.assertEqual(guest_probe.efi_entry(p),"shioos-test.conf")
            p.write_bytes(b"\x06\x00\x00\x00"+"other.conf\x00".encode("utf-16-le"))
            with self.assertRaisesRegex(ValueError,"wrong boot manager"):
                guest_probe.efi_entry(p)

    def test_ext4_printk_order_not_required(self):
        self.assertEqual(verify.verify_trace(record().replace(MT+"\n"+EX,EX+"\n"+MT),GEN)["root_label"],"YLP-ROOTFS")

    def test_old_direct_init_cannot_pass(self):
        with self.assertRaisesRegex(ValueError,"systemd-initrd"):
            verify.verify_trace(record().replace(I,"Not booted in initrd"),GEN)

    def test_stage2_banner_and_init_must_occur_after_switch(self):
        for changed in (record().replace("<<< NixOS Stage 2 >>>",""),
                        record().replace("booting system configuration "+GEN,"booting system configuration /wrong-gen")):
            with self.assertRaises(ValueError):
                verify.verify_trace(changed,GEN)

    def test_phase_milestone_alone_cannot_pass(self):
        with self.assertRaisesRegex(ValueError,"switch-root"):
            verify.verify_trace(record().replace(SW,"Starting Switch Root...\nFailed to switch root"),GEN)

    def test_swapped_phase_order_rejected(self):
        with self.assertRaises(ValueError):
            verify.verify_trace(record().replace(MT,"unused").replace(SW,MT+"\n"+SW),GEN)

    def test_wrong_disk_rejected(self):
        with self.assertRaisesRegex(ValueError,"early ext4 device"):
            verify.verify_trace(record().replace(EX,"EXT4-fs (vdb): mounted filesystem TEST"),GEN)

    def test_wrong_root_arg_rejected(self):
        with self.assertRaisesRegex(ValueError,"root label"):
            verify.verify_trace(record().replace("root=LABEL=YLP-ROOTFS","root=/dev/vdc"),GEN)

    def test_wrong_generation_rejected(self):
        with self.assertRaisesRegex(ValueError,"same-stage2"):
            verify.verify_trace(record().replace("M13_STAGE2="+GEN,"M13_STAGE2=/wrong-generation"),GEN)

    def test_unexpected_privilege_or_live_board_module_rejected(self):
        for data in [dict(READBACK,uid=0),dict(READBACK,cap_eff=1),dict(READBACK,cap_prm=1),
                     dict(READBACK,cap_bnd=1),dict(READBACK,no_new_privs=False),
                     dict(READBACK,board_named_modules_active=1),dict(READBACK,board_data_tree_present=True),
                     dict(READBACK,mcp_tool_calls=2),dict(READBACK,uid=True)]:
            with self.subTest(data=data),self.assertRaisesRegex(ValueError,"ordinary MCP"):
                verify.verify_trace(record(data=data),GEN)

    def test_serial_output_classification_rejects_double_result(self):
        with self.assertRaisesRegex(ValueError,"repeated"):
            verify.verify_trace(record()+"\nM13_MCP="+json.dumps(READBACK),GEN)

    def test_timeout_or_emergency_not_a_boot(self):
        for replacement in ("M13_GUEST_RETURN=1 phase=guard","emergency.service"):
            with self.assertRaisesRegex(ValueError,"clean-return"):
                verify.verify_trace(record().replace("M13_GUEST_RETURN=0 phase=complete",replacement),GEN)
        with self.assertRaisesRegex(ValueError,"poweroff"):
            verify.verify_trace(record().replace("reboot: Power down","killed by host"),GEN)

    def test_bad_generation_in_kernel_args(self):
        with self.assertRaises(ValueError):
            verify.cmdline(GEN+" rd.systemd.unit=emergency.target")

    def test_bounded_serial(self):
        with tempfile.TemporaryDirectory() as x:
            p=Path(x)/"serial.txt";p.write_bytes(b"x"*(verify.CAP+1))
            with self.assertRaisesRegex(ValueError,"serial limit"):
                verify.text_log(p)

    def test_guest_has_no_arbitrary_mcp_method(self):
        req=guest_probe.requests()
        self.assertEqual([x["method"] for x in req],
              ["initialize","notifications/initialized","tools/list"]+["tools/call"]*3)
        self.assertEqual({x["params"]["name"] for x in req if x["method"]=="tools/call"},guest_probe.NAMES)

    def test_script_syntax(self):
        for src in ("guest.sh","prepare.sh"):
            subprocess.run(["sh","-n",str(Path(__file__).with_name(src))],check=True)


if __name__=="__main__":
    unittest.main()
