#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Offline tests. Fake property service and kernel only, never a live Android connection."""
import hashlib, importlib.util, json, os, shutil, subprocess, sys, tempfile, unittest
from pathlib import Path

D=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location("pf",D/"preflight.py")
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
FIELDS=("ro.build.version.sdk","ro.product.model","ro.product.manufacturer","ro.build.version.release",
        "ro.build.display.id","ro.build.version.security_patch","ro.bootmode","sys.usb.state")
BUILD="10.0.0.201(SP2C10E55R3P1H1)"
CAP={"schema":m.CAP,"model":"YLP-W00","manufacturer":"HONOR","api_level":"36","android_release":"16","display_build":BUILD,
     "security_patch":"2026-01-01","kernel_short":"6.12.44-android16-7","android_mode_hint":"normal","usb_adb_function":"listed","end":"ok"}
NOTES={"schema":m.NOTES,"settings_screen":{"model":"YLP-W00","android_release":"16","display_build":BUILD,
       "security_patch":"2026-01-01","kernel_short":"6.12.44-android16-7"},"observations":{"fastbootd_screen":"shown-in-photo"}}
def cj(o=CAP):return m.capture(json.dumps(o))
def nj(o=NOTES):return m.notes(json.dumps(o))
def item(**extra):
    v={"authority":"manufacturer","model":"YLP-W00","revision":"VB","stock_build":BUILD};v.update(extra);return v
def refs(entries):return m.references(json.dumps({"schema":m.REF,"items":entries}))
def rr(entries=None,cap=CAP,notes=NOTES):return m.report(cj(cap) if cap else {},*nj(notes),refs(entries or {}))

class Collector(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.work=Path(self.tmp.name); self.bin=self.work/'bin'; self.bin.mkdir();self.log=self.work/'calls'; self.empty=self.work/'cwd'; self.empty.mkdir()
        grep=shutil.which('grep')
        if not grep:self.skipTest("POSIX shell/grep required for collector simulation")
        os.symlink(grep,self.bin/'grep')
        cases="\n".join("  "+p+") printf '%s\\n' \"$V"+str(i)+"\";;" for i,p in enumerate(FIELDS))
        for name,body in {
          "getprop":"[ \"$#\" -eq 1 ] || exit 41\nprintf '%s\\n' \"getprop $1\" >>\"$CALLS\"\ncase \"$1\" in\n"+cases+"\n  *) exit 44;;\nesac\n",
          "uname":"[ \"$#\" -eq 1 ] && [ \"$1\" = '-r' ] || exit 45\nprintf '%s\\n' 'uname -r' >>\"$CALLS\"\nprintf '%s\\n' \"$KERNEL\"\n"}.items():
            p=self.bin/name;p.write_text("#!/bin/sh\n"+body);p.chmod(0o700)
    def run_c(self,over=None,shell=None,command=None):
        val=dict(zip(FIELDS,["36","YLP-W00","Honor","16",BUILD,"2026-01-01","normal","mtp,adb"]));val["uname"]="6.12.44-android16-7-gprivate-buildtag-extra"
        val.update(over or {})
        env={"LC_ALL":"C","PATH":str(self.bin),"CALLS":str(self.log),"KERNEL":val["uname"],"HOME":str(self.empty)}
        env.update({"V"+str(i):val[k] for i,k in enumerate(FIELDS)})
        self.log.write_text("")
        shell=shell or ["/bin/sh"]
        proc=subprocess.run([*shell,*(command or [])],input=(D/"collect-android.sh").read_text(),cwd=self.empty,env=env,capture_output=True,text=True,timeout=5)
        self.assertEqual(list(self.empty.iterdir()), [])
        return proc,self.log.read_text().splitlines()
    def test_round_trip_and_exact_command_set(self):
        proc,trace=self.run_c()
        self.assertEqual(proc.returncode,0);self.assertEqual(proc.stderr,"")
        self.assertEqual(m.capture(proc.stdout),cj());self.assertEqual(len(proc.stdout.splitlines()),11)
        self.assertCountEqual(trace,["getprop "+i for i in FIELDS]+["uname -r"])
    def test_copy_and_paste_preserves_existing_shell(self):
        # Shell block exits only its own subshell, even when Android is unavailable.
        proc,_=self.run_c({FIELDS[0]:""},command=["-c",'shcode=; while IFS= read -r line; do shcode="$shcode$line\n"; done; eval "$shcode"; printf "\\nAFTER_BLOCK\\n"'])
        self.assertIn("AFTER_BLOCK",proc.stdout);self.assertNotIn("schema=",proc.stdout)
    def test_bash_posix_and_dash_agree(self):
        runners=[shutil.which(x) for x in ("dash","bash")]
        if not all(runners):self.skipTest("needs both shells")
        a,_=self.run_c(shell=[runners[0]]);b,_=self.run_c(shell=[runners[1],"--posix"])
        self.assertEqual(a.stdout,b.stdout);self.assertEqual(a.returncode,b.returncode);self.assertEqual(m.capture(b.stdout),cj())
    def test_no_android_api_means_no_partial_capture(self):
        p,trace=self.run_c({FIELDS[0]:"not Android"});self.assertEqual(p.returncode,2);self.assertEqual(p.stdout,"");self.assertEqual(trace,["getprop "+FIELDS[0]])
    def test_robust_redaction_and_multiline(self):
        tag="private@example.invalid"
        p,_=self.run_c({x:("16\n"+tag) for x in (*FIELDS[1:],"uname")})
        self.assertNotIn(tag,p.stdout+p.stderr);r=m.capture(p.stdout)
        self.assertEqual(r["model"],"other");self.assertEqual(r["manufacturer"],"other")
        self.assertTrue(all(r[k]=="unknown" for k in ("android_release","display_build","security_patch","android_mode_hint","usb_adb_function","kernel_short")))
    def test_kernel_suffix_never_leaves_device(self):
        p,_=self.run_c({"uname":"6.12.44-customPrivateSuffix+other"});self.assertEqual(m.capture(p.stdout)["kernel_short"],"6.12.44");self.assertNotIn("Private",p.stdout)
    def test_generic_vendor_display_and_model_not_guessed(self):
        p,_=self.run_c({FIELDS[1]:"HONOR MagicPad3 Pro",FIELDS[4]:"BP2A.123456.001"});c=m.capture(p.stdout)
        self.assertEqual((c["model"],c["display_build"]),("other","unknown"))
    def test_bootloader_lookalike_is_not_probed(self):
        for val in ("fastboot","fastbootd","bootloader","normal","recovery","charger"):
            with self.subTest(val=val):
                p,trace=self.run_c({FIELDS[6]:val});v=m.capture(p.stdout)["android_mode_hint"]
                self.assertEqual(v,val if val in ("normal","recovery","charger") else "unknown")
                self.assertEqual(len(trace),9)
    def test_usb_config_is_only_a_token(self):
        for val,out in (("adb","listed"),("mtp,adb","listed"),("mtp","not-listed"),("none","not-listed"),("rndis,mtp","not-listed"),
                        ("","unknown"),("notadb","unknown"),("none,adb","unknown"),("adb,","unknown"),("mtp,,adb","unknown"),("adb\nnext","unknown")):
            with self.subTest(val=val):
                p,_=self.run_c({FIELDS[7]:val});self.assertEqual(m.capture(p.stdout)["usb_adb_function"],out)
    def test_no_plaintext_from_shell_metacharacters(self):
        p,_=self.run_c({FIELDS[4]:"$(touch leaked-file); @someone",FIELDS[1]:"$(echo PRIVATE)"})
        self.assertNotIn("PRIVATE",p.stdout+p.stderr);self.assertNotIn("leaked-file",p.stdout+p.stderr);self.assertEqual(m.capture(p.stdout)["display_build"],"unknown")

class Assessment(unittest.TestCase):
    def test_manual_model_not_board(self):
        r=rr(cap=None);self.assertEqual(r["identity"]["retail_model_evidence"],"exact-in-settings-only");self.assertEqual(r["identity"]["physical_board_revision"],"unverified")
    def test_model_from_os_is_not_attestation(self):
        r=rr(notes={"schema":m.NOTES});self.assertEqual(r["identity"]["retail_model_evidence"],"exact-in-capture-only");self.assertEqual(r["identity"]["stock_os_authenticity"],"unverified")
    def test_exact_matching_fields_no_false_go(self):
        r=rr();self.assertEqual(r["identity"]["retail_model_evidence"],"exact-in-both");self.assertTrue(all(x=="agree" for x in r["cross_checks"].values()));self.assertFalse(r["flashable"])
    def test_unknown_field_never_becomes_known(self):
        r=m.report({}, {}, {}, {});self.assertEqual(r["identity"]["retail_model_evidence"],"not-observed");self.assertEqual(r["usb"]["android_function_only"],"unknown")
    def test_conflicting_model_or_brand_not_accepted(self):
        for k in ("model","manufacturer"):
            with self.subTest(k=k):
                r=rr(cap={**CAP,k:"other"});self.assertEqual(r["identity"]["retail_model_evidence"],"model-or-manufacturer-conflict")
    def test_marketing_or_different_model_not_exact(self):
        r=rr(cap={**CAP,"model":"other"},notes={"schema":m.NOTES});self.assertEqual(r["identity"]["retail_model_evidence"],"not-exact-in-record")
    def test_field_conflict_or_upgrade_not_hidden(self):
        r=rr(cap={**CAP,"display_build":"10.0.0.202","security_patch":"2026-02-01","kernel_short":"6.14.0"})
        self.assertTrue(all(r["cross_checks"][k]=="different-or-updated" for k in ("display_build","security_patch","kernel_short")))
    def test_field_prefix_and_same_base_foreign_region(self):
        self.assertEqual(rr(cap={**CAP,"display_build":"10.0.0.201","kernel_short":"6.12.44"})["cross_checks"]["display_build"],"partial-match-only")
        self.assertEqual(rr(cap={**CAP,"display_build":BUILD.replace("C10","C20")})["cross_checks"]["display_build"],"different-or-updated")
    def test_android_api_mismatch_and_unknown_release(self):
        self.assertEqual(rr(cap={**CAP,"api_level":"35"})["cross_checks"]["android_api_pair"],"different-or-updated")
        self.assertEqual(rr(cap={**CAP,"android_release":"30"})["cross_checks"]["android_api_pair"],"not-comparable")
    def test_photo_fastbootd_not_bootloader(self):
        r=rr();self.assertEqual(r["mode_evidence"]["fastbootd_screen"],"shown-in-photo");self.assertEqual(r["mode_evidence"]["bootloader_screen"],"not-tested");self.assertFalse(r["usb"]["bootloader_transport_verified_by_tool"])
    def test_peer_visibility_not_another_mode(self):
        note={**NOTES,"observations":{"android_adb_peer":"owner-reports-visible","fastbootd_peer":"owner-reports-not-visible"}}
        r=rr(notes=note);self.assertFalse(r["usb"]["transport_verified_by_tool"]);self.assertEqual(r["mode_evidence"]["bootloader_screen"],"not-tested")
    def test_recovery_and_startup_warning_no_inference(self):
        r=rr(notes={**NOTES,"observations":{"recovery_screen":"shown-in-photo","startup_notice":"owner-reports"}})
        self.assertEqual(r["mode_evidence"]["full_factory_recovery"],"not-tested");self.assertFalse(r["tool_verified"]["complete_factory_recovery"])
    def test_user_assertions_never_approve(self):
        r=rr(notes={**NOTES,"observations":{k:vals[0] for k,vals in m.EVENTS.items()}})
        self.assertEqual(r["decision"],"HOLD");self.assertFalse(any(r["tool_verified"].values()))
    def test_matching_register_only_indexes_metadata(self):
        reg={k:item() for k in m.ROLES}
        for k in m.BOARD_ROLES:reg[k]["board_kernel"]=m.RELEASE
        reg["stage1"]["stage2_target"]="ShioOS-B"
        reg["board_revision"]["public_document_sha256"]="a"*64
        r=rr(reg);self.assertEqual(set(r["external_input_register"].values()),{"declared-not-authenticated"})
        self.assertFalse(r["flashable"]);self.assertEqual(set(r["unclosed_requirements"]),set(m.ROLES))
    def test_unrelated_revision_or_build_or_kernel(self):
        for key,val in (("revision","other"),("model","other"),("stock_build","10.0.0.999"),("board_kernel","other"),("stage2_target","other")):
            with self.subTest(key=key):
                a=item(board_kernel=m.RELEASE,stage2_target="ShioOS-B");a[key]=val
                self.assertEqual(rr({"stage1":a})["external_input_register"]["stage1"],"field-mismatch")
    def test_authority_not_universal(self):
        for role in m.OEM_ONLY:
            self.assertEqual(rr({role:item(authority="authorized-integrator")})["external_input_register"][role],"unaccepted-source")
        self.assertEqual(rr({"board_firmware":item(authority="other")})["external_input_register"]["board_firmware"],"unaccepted-source")
    def test_missing_scope_or_generic_build_not_enough(self):
        for a in [item(revision="unknown"),item(stock_build="unknown"),item(stock_build="10.0.0.201"),item()]:
            role="stage1" if a==item() else "board_firmware"
            self.assertEqual(rr({role:a})["external_input_register"][role],"scope-incomplete")
    def test_source_claims_version_independent_only_where_applicable(self):
        a=item(stock_build="explicitly-independent")
        self.assertEqual(rr({"board_revision":a})["external_input_register"]["board_revision"],"declared-not-authenticated")
        with self.assertRaises(m.InputError):refs({"official_factory_recovery":a})
    def test_wrong_dtb_metadata_no_substitution(self):
        self.assertEqual(rr({"composed_linux_dt":item(board_kernel="other")})["external_input_register"]["composed_linux_dt"],"field-mismatch")
    def test_safe_file_restricts_links_nonfiles_and_size(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp);data=p/"data";data.write_text("safe");link=p/"link";link.symlink_to(data)
            with self.assertRaises(m.InputError):m.safe_read(link)
            with self.assertRaises(m.InputError):m.safe_read(p)
            if hasattr(os,"mkfifo"):
                os.mkfifo(p/"pipe")
                with self.assertRaises(m.InputError):m.safe_read(p/"pipe")
            for count in (0,m.MAX+1):
                data.write_bytes(b"x"*count)
                with self.assertRaises(m.InputError):m.safe_read(data)
    def test_unknown_privacy_fields_duplicate_and_dates_rejected(self):
        with self.assertRaises(m.InputError):m.capture(json.dumps({**CAP,"serial":"private@example.invalid"}))
        with self.assertRaises(m.InputError):m.notes('{"schema":"shioos.observations.v1","schema":"alternate"}')
        with self.assertRaises(m.InputError):m.capture(json.dumps({**CAP,"security_patch":"2026-02-31"}))
        with self.assertRaises(m.InputError):m.notes(json.dumps({**NOTES,"observations":{"recovery_screen":True}}))
    def test_truncation_key_injection_and_nontext_rejected(self):
        for raw in ("schema="+m.CAP+"\n",json.dumps({**CAP,"end":"no"}),json.dumps({**CAP,"api_level":True}),json.dumps({**CAP,"model":"YLP-W00\nextra"})):
            with self.assertRaises(m.InputError):m.capture(raw)
    def test_overlong_numeric_tokens_no_traceback(self):
        with self.assertRaises(m.InputError):m.notes('{"schema":'+('7'*5000)+'}')
    def test_wrong_source_or_url_as_data_not_fetched(self):
        with self.assertRaises(m.InputError):refs({"boot_image":item()})
        with self.assertRaises(m.InputError):refs({"board_firmware":item(url="https://invalid.test/")})
    def test_bad_ref_digest_and_release_no_disclosure(self):
        with self.assertRaises(m.InputError):refs({"board_firmware":item(public_document_sha256="raw string")})
        with self.assertRaises(m.InputError):refs({"stage1":item(board_kernel="6.18.68")})

class UserCLI(unittest.TestCase):
    def go(self, *args):
        return subprocess.run([sys.executable,"-IB",str(D/"preflight.py"),*map(str,args)],text=True,capture_output=True,timeout=3)
    def test_template_and_human_exit_codes(self):
        p=self.go("--notes",D/"examples/notes-template.json","--references",D/"examples/no-references.json")
        self.assertEqual(p.returncode,3);self.assertIn("HOLD",p.stdout);self.assertEqual(p.stderr,"")
    def test_json_signed_claims_not_required_or_accepted(self):
        p=self.go("--json");j=json.loads(p.stdout);self.assertEqual(p.returncode,3);self.assertFalse(j["flashable"])
        self.assertEqual(j["external_input_register"],{k:"none" for k in m.ROLES})
    def test_utf8_bom_crlf_roundtrip_through_cli(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"caps";row="".join(k+"="+v+"\r\n" for k,v in CAP.items())
            p.write_bytes(b"\xef\xbb\xbf"+row.encode());sha=hashlib.sha256(p.read_bytes()).hexdigest()
            r=self.go("--capture",p,"--json");self.assertEqual(r.returncode,3);self.assertEqual(json.loads(r.stdout)["sources"]["locally_supplied_capture_not_attestation"],cj());self.assertEqual(hashlib.sha256(p.read_bytes()).hexdigest(),sha)
    def test_invalid_exits_2_and_does_not_echo_input(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"input";p.write_text(json.dumps({"serial_private@example.invalid":"wrong"}))
            r=self.go("--capture",p);self.assertEqual(r.returncode,2);self.assertEqual(r.stdout,"");self.assertNotIn("private@example.invalid",r.stderr)
    def test_contract_with_and_without_input(self):
        r=self.go("--contract");self.assertEqual(r.returncode,0);j=json.loads(r.stdout)
        self.assertEqual(set(j["requirements"]),set(m.ROLES));self.assertEqual(j["base"]["stage2_B_sha256"],m.B_SHA)
        self.assertEqual(self.go("--contract","--notes",D/"examples/notes-template.json").returncode,2)
def shell_pair(mksh,toybox):
    # Optional additional host test, never probes Android. mksh may use Toybox's
    # separate printf applet; the tiny fake PATH deliberately provides it.
    cases={"valid":{},"missing-sdk":{FIELDS[0]:""},"foreign-model":{FIELDS[1]:"YLP-W00A"},
           "private-freeform":{FIELDS[4]:"example@example.invalid"},"multiline":{FIELDS[3]:"16\\nPRIVATE"},
           "no-kmi":{"uname":"6.12.44-customPrivateSuffix"},"incomplete-kmi":{"uname":"6.12.44-android16"},
           "userspace-fastboot-hint":{FIELDS[6]:"fastbootd"},"recovery-hint":{FIELDS[6]:"recovery"},
           "usb-invalid":{FIELDS[7]:"none,adb"},"usb-unknown":{FIELDS[7]:""},"usb-not-adb":{FIELDS[7]:"mtp"}}
    c=Collector("test_round_trip_and_exact_command_set")
    try:
        c.setUp()
        (c.bin/"printf").symlink_to(Path(toybox).resolve())
        for name,values in cases.items():
            g=c.bin/"grep";g.unlink();g.symlink_to(shutil.which("grep"))
            a,at=c.run_c(values,shell=[shutil.which("dash")])
            g.unlink();g.symlink_to(Path(toybox).resolve())
            b,bt=c.run_c(values,shell=[str(Path(mksh).resolve())])
            c.assertEqual((b.stdout,b.stderr,b.returncode,bt),(a.stdout,a.stderr,a.returncode,at),name)
            if b.returncode==0:m.capture(b.stdout)
    finally:c.doCleanups()
    print(json.dumps({"method":"Host mksh + Toybox grep/printf vs dash + native grep, simulated getprop/uname; same original collector. No Android ADB or OEM device.",
                      "compared":"stdout, stderr, exit status, exact query trace","matched_cases":list(cases)},indent=2))
if __name__=="__main__":
    if len(sys.argv)==4 and sys.argv[1]=="--shell-pair":shell_pair(sys.argv[2],sys.argv[3])
    else:unittest.main(verbosity=2)
