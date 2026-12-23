"""Protocol positives are mocks; no real host systemd service is touched."""
import json
import os
from pathlib import Path
import subprocess
import stat
from types import SimpleNamespace
import sys
import unittest
from unittest.mock import patch, Mock
import user_service as m


def fixture(active="inactive", sub="dead", *, unit=m.UNIT, transient="no", load="loaded"):
    return (f"Id={unit}\nLoadState={load}\nActiveState={active}\n"
            f"SubState={sub}\nTransient={transient}\n").encode()


class AdapterProtocolTests(unittest.TestCase):
    def setUp(self):
        self.service = m.UserService("/fixed-package/bin/systemctl", os.getuid())
        self.check = patch.object(self.service, "_check").start()
        self.bounded = patch.object(m, "_bounded").start()
        self.addCleanup(patch.stopall)

    def replies(self, *items):
        self.bounded.side_effect = items

    def test_no_status_raw_logs_or_inherited_environment(self):
        with patch.dict(os.environ, {"DBUS_SESSION_BUS_ADDRESS":"tcp:host=example.org",
                                     "XDG_RUNTIME_DIR":"/tmp/other", "LD_PRELOAD":"bad.so"}):
            self.replies((0,fixture()))
            r=self.service.act("status")
        self.assertEqual(set(r), {"verb","unit","outcome","observed","changed","reason","provenance_verified"})
        self.assertEqual((r["outcome"],r["observed"]["active_state"],r["changed"]),
                         ("ok","inactive",False))
        args,env=self.bounded.call_args.args
        self.assertEqual(args,["/fixed-package/bin/systemctl","--user","--no-ask-password",
                              "--no-pager","show","--property=Id","--property=LoadState",
                              "--property=ActiveState","--property=SubState","--property=Transient",
                              "--",m.UNIT])
        self.assertEqual(set(env),{"LC_ALL","LANG","PATH","DBUS_SESSION_BUS_ADDRESS"})
        self.assertEqual(env["DBUS_SESSION_BUS_ADDRESS"],f"unix:path=/run/user/{os.getuid()}/bus")
        self.assertEqual(self.check.call_count,1)

    def test_start_stop_rejected_before_any_bus_or_command(self):
        # All current states (including a legitimate or overridden fixed-name
        # unit) are deliberately irrelevant to mutation authorization.
        for v in ("start","stop"):
            with self.subTest(verb=v):
                r=self.service.act(v)
                self.assertEqual((r["outcome"],r["observed"],r["changed"],r["reason"]),
                                 ("denied",None,False,"unit_provenance_unverified"))
                self.assertIs(r["provenance_verified"],False)
                self.assertIs(r["effect_not_started"],True)
        self.bounded.assert_not_called(); self.check.assert_not_called()

    def test_status_readback_never_certifies_package_or_running_worker(self):
        for active,sub in (("active","running"),("inactive","dead"),("active","exited"),("activating","start")):
            with self.subTest(active=active,sub=sub):
                self.bounded.reset_mock()
                self.replies((0,fixture(active,sub)))
                r=self.service.act("status")
                self.assertEqual((r["outcome"],r["changed"],r["reason"]),("ok",False,"named_unit_status_observed"))
                self.assertEqual(r["observed"]["sub_state"],sub)
                self.assertFalse(r["provenance_verified"])
                self.assertEqual(self.bounded.call_count,1)

    def test_status_manager_failure_is_not_inactive(self):
        self.replies((1,b""))
        r=self.service.act("status")
        self.assertEqual((r["outcome"],r["changed"],r["observed"]),("unavailable",None,None))
        self.assertEqual(self.bounded.call_count,1)

    def test_invalid_inputs_never_survive_or_run(self):
        for v in ("restart","enable","--system","start evil.service","start\x00",["start"],None,42):
            with self.subTest(v=v):
                r=self.service.act(v)
                self.assertEqual((r["verb"],r["outcome"],r["reason"]),(None,"invalid","unsupported_verb"))
        self.bounded.assert_not_called(); self.check.assert_not_called()

    def test_bogus_or_transient_unit_rejected_without_mutation(self):
        for data in (fixture(unit="elsewhere.service"),fixture(transient="yes"),
                     fixture()+b"LoadState=loaded\n",fixture()+b"X=raw secret\n",
                     fixture().replace(b"SubState=dead",b"SubState=dead\x00secret"),
                     fixture().replace(b"SubState=dead\n",b""),
                     fixture(load="not-found"),fixture("strange","dead")):
            with self.subTest(data=data):
                self.bounded.reset_mock()
                self.replies((0,data))
                r=self.service.act("status")
                self.assertIn(r["outcome"], ("unknown","unavailable"))
                self.assertIsNone(r["observed"])
                self.assertEqual(self.bounded.call_count,1)
                self.assertNotIn("secret",json.dumps(r))


class RealLocalBoundaryTests(unittest.TestCase):
    def test_missing_user_session_manager(self):
        uid=os.getuid()
        # Do not contact host services if running on an actual desktop.
        if Path(f"/run/user/{uid}/bus").exists(): self.skipTest("real desktop bus exists")
        result=m.UserService("/usr/bin/systemctl",uid).act("status")
        self.assertEqual(result["outcome"],"unavailable")
        self.assertEqual(result["reason"],"own_user_bus_missing")

    def test_wrong_uid_or_root_denied_without_bus_call(self):
        for uid in (0,-1,True,os.getuid()+1):
            with self.subTest(uid=uid),patch.object(m,"_check_local_bus") as b:
                self.assertEqual(m.UserService("/usr/bin/systemctl",uid).act("status")["reason"],
                                 "own_normal_uid_required")
                b.assert_not_called()

    def test_noncanonical_program_path_rejected(self):
        for p in ("systemctl",sys.executable,"/tmp/systemctl","/usr/bin/../bin/systemctl"):
            if p.endswith("/../bin/systemctl"):
                # On pathlib, '..' remains a meaningful unresolved input.
                self.assertNotEqual(Path(p), Path(p).resolve())
            with self.assertRaises(m._Issue):
                m._trusted_executable(p)

    def test_only_sticky_group_writable_exact_nix_store_allowed(self):
        executable=Path("/nix/store/aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa-systemd-262.2/bin/systemctl")
        store=Path("/nix/store")
        output=executable.parent.parent
        good={str(d):SimpleNamespace(st_mode=stat.S_IFDIR|0o755,st_uid=0)
              for d in executable.parents}
        good[str(store)] = SimpleNamespace(st_mode=stat.S_IFDIR|0o1775,st_uid=0)
        good[str(executable)]=SimpleNamespace(st_mode=stat.S_IFREG|0o555,st_uid=0)
        bad=[
            (store,stat.S_IFDIR|0o775,0), # sticky bit missing
            (store,stat.S_IFDIR|0o1777,0), # world writable
            (store,stat.S_IFDIR|0o1775,1000), # not root-owned
            (Path("/nix"),stat.S_IFDIR|0o1775,0), # not exact store
            (output,stat.S_IFDIR|0o1775,0), # output entry may not be writable
            (output,stat.S_IFDIR|0o755,1000), # output owner must be root
            (executable.parent,stat.S_IFDIR|0o1775,0), # descendants not exempt
            (executable.parent,stat.S_IFLNK|0o777,0), # no symlink
            (executable,stat.S_IFREG|0o775,0), # program not group writable
            (executable,stat.S_IFLNK|0o777,0), # no executable symlink
        ]
        with patch.object(Path,"resolve",autospec=True,return_value=executable):
            with patch.object(Path,"lstat",autospec=True,side_effect=lambda path:good[str(path)]):
                self.assertIsNone(m._trusted_executable(str(executable)))
            for path, mode, owner in bad:
                with self.subTest(path=str(path), mode=oct(mode), owner=owner):
                    tree={**good,str(path):SimpleNamespace(st_mode=mode,st_uid=owner)}
                    with patch.object(Path,"lstat",autospec=True,side_effect=lambda p:tree[str(p)]):
                        with self.assertRaises(m._Issue) as e:
                            m._trusted_executable(str(executable))
                        self.assertEqual(e.exception.reason,"trusted_executable_required")

    def test_real_bounded_child_output_and_timeout(self):
        # These are disposable local subprocesses; not a service manager.
        code="import sys; sys.stdout.write('small'); sys.stderr.write('private')"
        rc,body=m._bounded([sys.executable,"-I","-c",code],{"LANG":"C"})
        self.assertEqual((rc,body),(0,b"small"))
        with self.assertRaisesRegex(m._Issue,"") as e:
            m._bounded([sys.executable,"-I","-c","print('x'*16000)"],{"LANG":"C"})
        self.assertEqual(e.exception.reason,"output_limit")
        with patch.object(m,"_TIMEOUT",0.15):
            with self.assertRaises(m._Issue) as e:
                m._bounded([sys.executable,"-I","-c","import time;time.sleep(10)"],{"LANG":"C"})
        self.assertEqual(e.exception.reason,"command_timeout")


class RuntimeEarlyDenialTests(unittest.TestCase):
    def test_runtime_denies_before_audit_or_backend_even_if_status_mocked_valid(self):
        # The runner copies the component alone; import the actual runtime
        # only when it is staged with all sibling product sources.
        import importlib.util
        file=Path(__file__).resolve().parent.parent/"runtime.py"
        if not file.is_file():
            file=Path(__file__).resolve().parent/"runtime.py"
        if not file.is_file():
            self.skipTest("runtime tested separately via real product stdio")
        spec=importlib.util.spec_from_file_location("guard_runtime",file)
        mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
        a=mod.Actions.__new__(mod.Actions)
        a.notes=Mock();a.service=Mock();a.proc=Mock()
        a.service.act.return_value={"outcome":"ok","observed":{"active_state":"active","sub_state":"running"}}
        for verb in ("start","stop"):
            result=a.call("shio_app_control",{"app":"notes-user-service","verb":verb})
            self.assertFalse(result["ok"]);self.assertTrue(result["effect_not_started"])
            self.assertEqual(result["reason"],"unit_provenance_unverified")
        self.assertEqual(a.notes.mock_calls,[])
        self.assertEqual(a.service.mock_calls,[])
        self.assertEqual(a.proc.mock_calls,[])


if __name__ == "__main__":
    unittest.main(verbosity=2)
