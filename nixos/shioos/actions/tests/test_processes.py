#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Real local process tests, POSIX Linux ordinary non-root UID only."""
import importlib.util, os, sys, tempfile, time, unittest
from pathlib import Path
from unittest.mock import patch
p=Path(__file__).resolve().parent
s=importlib.util.spec_from_file_location("processes",p/"processes.py")
m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
F=str(p/"fixture_program.py"); P=str(Path(sys.executable).resolve())
def fixture(*args):return (P,F,*args)

class Tests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.path=Path(self.temp.name)
        self.marker=self.path/"started"
        self.recipes={"count":("/usr/bin/wc","-l"),"bytes":("/usr/bin/wc","-c"),
          "unique":("/usr/bin/sort","-u"),"hang":fixture("hang"),"flood":fixture("flood"),
          "stderr-flood":fixture("flood-stderr"),"fail":fixture("fail"),"caps":fixture("caps"),
          "file-limit":fixture("file-limit",str(self.path))}
        self.apps={"sample":fixture("app",str(self.marker)),"instant":("/usr/bin/false",),"stubborn":fixture("app",str(self.path/"stubborn"),"ignore-term"),"short":fixture("short")}
        self.m=m.Processes(self.recipes,self.apps)
    def tearDown(self):
        self.m.close();self.temp.cleanup()
    def test_real_count_and_unique(self):
        self.assertEqual(self.m.run("count","one\ntwo\n")["stdout"].strip(),"2")
        self.assertEqual(self.m.run("bytes","甲\n")["stdout"].strip(),"4")
        payload="z\na\nz\n; echo NOT_EXECUTED\n"
        self.assertEqual(self.m.run("unique",payload)["stdout"],"; echo NOT_EXECUTED\na\nz\n")
    def test_gate_and_input_rejection(self):
        self.assertTrue(m.ordinary_uid())
        with patch.object(m,"ordinary_uid",return_value=False):
            self.assertFalse(self.m.run("count","a")["ok"])
            with self.assertRaises(m.ProcessError):m.Processes({}, {})
        for data in ("x"*(m.MAX_INPUT_BYTES+1),"甲"*m.MAX_INPUT_BYTES,None,"\0","\ud800"):
            self.assertFalse(self.m.run("count",data)["ok"])
        self.assertFalse(self.m.run("not-known","a")["ok"])
        self.assertFalse(self.m.app("sample","kill")["ok"])
    def test_frozen_packager_config(self):
        self.recipes["count"]=("/usr/bin/wc","-c")
        self.assertEqual(self.m.run("count","abc\n")["stdout"].strip(),"1")
        self.apps.clear()
        self.assertEqual(self.m.app("sample","status")["state"],"stopped")
        with self.assertRaises(m.ProcessError):m.Processes({"bad":("/bin/sh","-c","oops")},{})
        with self.assertRaises(m.ProcessError):m.Processes({"bad":("wc","-l")},{})
        with self.assertRaises(m.ProcessError):m.Processes({"bad":["/usr/bin/wc","-l"]},{})
    def test_parent_death_signal_set_across_exec(self):
        with m.Processes({"inspect":fixture("pdeath")}, {}) as q:
            r=q.run("inspect","")
            self.assertTrue(r["ok"])
            self.assertEqual(r["stdout"].strip(),str(int(__import__("signal").SIGKILL)))

    def test_fast_helper_preserves_path_checks(self):
        for path in ("/usr//bin/sort","/usr/bin/./sort","/usr/bin/../bin/sort","/usr/bin/sort/"):
            with self.subTest(path=path), self.assertRaises(m.ProcessError):
                m.executable(path)
        for name, mode in (("writable",0o722),("setuid",0o4700),("setgid",0o2700),("not-executable",0o600)):
            f=self.path/name;f.touch(mode=0o600);f.chmod(mode)
            with self.subTest(name=name), self.assertRaises(m.ProcessError):
                m.executable(str(f))

    def test_helper_omits_parent_only_modules(self):
        import subprocess
        opt=subprocess.run([sys.executable,"-I","-S","-X","importtime",str(p/"processes.py")],
                           capture_output=True, text=True, timeout=5)
        self.assertEqual(opt.returncode,2)  # unsupported empty command; inspect imports only
        imported={line.rsplit("|",1)[-1].strip() for line in opt.stderr.splitlines() if line.startswith("import time:")}
        self.assertTrue({"_ctypes","resource"} <= imported)
        self.assertFalse({"ctypes","subprocess","pathlib","selectors","sysconfig"} & imported)

    def test_safe_spawn_phase_classification(self):
        for exc,stage in ((m.SpawnFailure("handshake_timeout"),"handshake_timeout"),
                          (m.SpawnFailure("child_setup_failed"),"child_setup_failed"),
                          (OSError("PRIVATE-VALUE"),"parent_setup_failed")):
            with self.subTest(stage=stage), patch.object(self.m,"_spawn",side_effect=exc):
                for result in (self.m.run("count","PRIVATE-TEXT"),self.m.app("sample","start")):
                    self.assertEqual((result["error"],result["spawn_stage"]),("spawn_failed",stage))
                    self.assertNotIn("PRIVATE-",str(result))

    def test_fixed_symlink_preserves_multicall_basename(self):
        # Use the real ELF interpreter's original invocation argv. A shebang
        # script is not suitable here because Linux rewrites its interpreter
        # argv even when the underlying execve received the chosen argv0.
        fixture=self.path/"inspect_argv.py";alias=self.path/"fixed-alias"
        fixture.write_text("import os,sys\nprint(os.path.basename(sys.orig_argv[0]))\n")
        alias.symlink_to(P)
        with m.Processes({"alias":(str(alias),str(fixture))}, {}) as q:
            result=q.run("alias","")
            self.assertTrue(result["ok"])
            self.assertEqual(result["stdout"].strip(),"fixed-alias")
    def test_fixed_symlink_retarget_rejected(self):
        target=self.path/"original";replacement=self.path/"replacement";alias=self.path/"alias"
        for f in (target,replacement):
            f.write_text("#!"+P+"\nprint('untouched')\n");f.chmod(0o700)
        alias.symlink_to(target)
        with m.Processes({"alias":(str(alias),)}, {}) as q:
            alias.unlink();alias.symlink_to(replacement)
            result=q.run("alias","")
            self.assertFalse(result["ok"])
            self.assertEqual(result["error"],"spawn_failed")
    def test_actual_privilege_and_resource_reductions(self):
        a=self.m.run("caps","")
        self.assertTrue(a["ok"]);self.assertEqual(a["stdout"].split(),["1","0000000000000000","0","0"])
        b=self.m.run("file-limit","")
        self.assertEqual(b["state"],"failed")
        self.assertIn(b["returncode"],(9,-getattr(__import__("signal"),"SIGXFSZ")))
    def test_timeout_and_process_failure(self):
        start=time.monotonic();r=self.m.run("hang","")
        self.assertFalse(r["ok"]);self.assertEqual(r["state"],"timed_out")
        self.assertLess(time.monotonic()-start,4)
        r=self.m.run("fail","")
        self.assertFalse(r["ok"]);self.assertEqual(r["returncode"],7);self.assertIn("fixture failure",r["stderr"])
    def test_outputs_bounded(self):
        for recipe,key in (("flood","stdout"),("stderr-flood","stderr")):
            r=self.m.run(recipe,"");self.assertFalse(r["ok"]);self.assertEqual(r["state"],"output_limit")
            self.assertLessEqual(len(r["stdout"].encode())+len(r["stderr"].encode()),m.MAX_OUTPUT_BYTES)
    def test_app_actual_lifecycle(self):
        self.assertEqual(self.m.app("sample","status")["state"],"stopped")
        a=self.m.app("sample","start");self.assertTrue(a["ok"]);self.assertEqual(a["state"],"running")
        for _ in range(50):
            if self.marker.exists():break
            time.sleep(.02)
        self.assertEqual(self.marker.read_text(),"fixture-started\n")
        self.assertTrue(self.m.app("sample","start")["already_running"])
        self.assertEqual(self.m.app("sample","status")["state"],"running")
        self.assertEqual(self.m.app("sample","stop")["state"],"stopped")
        self.assertEqual(self.m.app("sample","status")["state"],"stopped")
        self.assertEqual(self.m.app("sample","stop")["state"],"stopped")
    def test_close_stubborn_child_and_reap(self):
        self.assertTrue(self.m.app("stubborn","start")["ok"])
        child=self.m._children["stubborn"] # test only: privately observe Popen reaping
        self.m.close()
        self.assertIsNotNone(child.returncode)
        self.assertFalse(self.m._children)
        self.assertFalse(self.m.app("stubborn","status")["ok"])
    def test_natural_exit(self):
        self.assertTrue(self.m.app("short","start")["ok"])
        time.sleep(.25)
        self.assertEqual(self.m.app("short","status")["state"],"stopped")
        self.assertFalse(self.m._children)
    def test_cleanup_no_fd_accumulation(self):
        before=len(os.listdir("/proc/self/fd"))
        for _ in range(6):
            self.assertTrue(self.m.run("count","one\n")["ok"])
            self.assertTrue(self.m.app("sample","start")["ok"])
            self.assertTrue(self.m.app("sample","stop")["ok"])
        self.assertEqual(len(os.listdir("/proc/self/fd")),before)
    def test_bounded_live_app_count_and_immediate_exit(self):
        r=self.m.app("instant","start")
        self.assertFalse(r["ok"]);self.assertEqual(r["state"],"failed")
        self.assertEqual(self.m.app("instant","status")["state"],"stopped")
        configs={"a"+str(i):fixture("app",str(self.path/("marker"+str(i)))) for i in range(m.MAX_CHILDREN+1)}
        with m.Processes({},configs) as other:
            for i in range(m.MAX_CHILDREN):self.assertTrue(other.app("a"+str(i),"start")["ok"])
            r=other.app("a"+str(m.MAX_CHILDREN),"start")
            self.assertFalse(r["ok"]);self.assertEqual(r["error"],"app_limit")
            self.assertEqual(len(other._children),m.MAX_CHILDREN)
        self.assertFalse(other._children)
    def test_distinct_sessions_cannot_stop_each_other(self):
        self.assertTrue(self.m.app("sample","start")["ok"])
        with m.Processes({}, {"sample":self.apps["sample"]}) as second:
            self.assertEqual(second.app("sample","stop")["state"],"stopped")
            self.assertEqual(self.m.app("sample","status")["state"],"running")
if __name__=="__main__":unittest.main(verbosity=2)
