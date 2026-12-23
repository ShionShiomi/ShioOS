# SPDX-License-Identifier: MIT
"""Ordinary user acceptance through the actual shioctl stdio command."""
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import test_m20_stdio as common
import stage


class WorkTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="shio-m21-work-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.state = self.root / "state"
        self.grant = self.root / "project"
        self.outside = self.root / "outside"
        for p in (self.state, self.grant, self.outside):
            p.mkdir(mode=0o700)
        self.env = {"PATH": os.environ["PATH"], "XDG_STATE_HOME": str(self.state), "HOME": str(self.root)}
        self.env.update({k:v for k,v in os.environ.items() if k in ("SHIO_ARM_ENTRY_WRAPPER",)})
        common.ENTRY = os.environ.get("SHIO_TEST_ENTRY") or str(stage.stage(self.root / "pkg", os.getuid()))

    def open(self, *a, init=True):
        s = common.Server(self.env, a)
        self.addCleanup(s.close)
        if init:
            s.initialize()
        return s

    def grant_server(self, mode="create", watch=False):
        return self.open("mcp-workspace", str(self.grant), mode, *(("--watch",) if watch else ()))

    def ok(self, s, n, **a):
        r = s.tool("shio_workspace_" + n, a)
        self.assertIn("result", r, r)
        self.assertFalse(r["result"].get("isError"), r)
        obj = r["result"]["structuredContent"]
        self.assertIs(obj["ok"], True, r)
        return obj

    def bad(self, s, n, reason=None, **a):
        r = s.tool("shio_workspace_" + n, a)
        if reason is None:
            self.assertTrue("error" in r or r.get("result", {}).get("isError"), r)
        else:
            self.assertTrue(r.get("result", {}).get("isError"), r)
            self.assertEqual(r["result"]["structuredContent"]["error"], reason, r)

    def readback(self, name, text):
        p = self.grant / name
        self.assertEqual(p.read_text(), text)
        self.assertEqual(p.stat().st_mode & 0o777, 0o600)

    def watch_until(self, s, criterion):
        end = time.monotonic() + 3
        r = self.ok(s, "watch", verb="status")
        while not criterion(r):
            if time.monotonic() > end:
                self.fail(("workspace watcher timeout", r))
            time.sleep(0.09)
            r = self.ok(s, "watch", verb="status")
        return r

    def test_default_and_read_owner_consent(self):
        base = self.open("mcp")
        names = {t["name"] for t in base.rpc("tools/list", {})["result"]["tools"]}
        self.assertFalse(any(n.startswith("shio_workspace_") for n in names))
        self.bad(base, "mkdir", path="forbidden")
        base.close()
        s = self.grant_server("read")
        self.assertEqual(self.ok(s,"info")["access"], "read")
        self.assertFalse(self.ok(s,"info")["watch_allowed"])
        self.assertEqual(self.ok(s, "list", path="")["entries"], [])
        self.bad(s, "create", path="forbidden.md", text="never written")
        self.bad(s, "mkdir", path="forbidden")
        self.bad(s, "watch", verb="start")
        (self.grant / "input.md").write_text("alpha\n")
        a = self.ok(s, "read", path="input.md")
        self.bad(s, "task", "denied", path="input.md", sha256=a["sha256"],
                 task="copy-text", output_path="forbidden.md")
        self.assertEqual([p.name for p in self.grant.iterdir()], ["input.md"])

    def test_full_project_flow_and_no_replacements(self):
        s = self.grant_server()
        self.ok(s, "mkdir", path="文档")
        p = "文档/待处理.tsv"
        b = "pear\napple green\npear\n"
        q = self.ok(s, "create", path=p, text=b)
        self.readback(p, b)
        self.assertEqual(self.ok(s,"read",path=p)["text"], b)
        self.bad(s,"create", "conflict", path=p, text="cannot overwrite")
        self.bad(s,"task", "conflict", task="count-text", path=p, sha256="0"*64)
        self.bad(s,"task", "invalid", task="exec", path=p, sha256=q["sha256"])
        self.bad(s,"task", "invalid", task="sort-unique-lines", path=p, sha256=q["sha256"], argv=["sh"])
        d = self.ok(s,"task", task="sort-unique-lines", path=p, sha256=q["sha256"], output_path="文档/结果.txt")
        self.assertEqual(d["returncode"], 0)
        self.readback("文档/结果.txt","apple green\npear\n")
        self.assertEqual(self.ok(s,"read",path="文档/结果.txt")["sha256"], d["output"]["sha256"])
        m = self.ok(s, "task", task="count-text", path=p, sha256=q["sha256"])
        self.assertEqual(m["returncode"], 0)
        self.assertEqual(m["counts"], {"newline_count":3,"word_count":4,"bytes":len(b.encode())})
        r = self.ok(s,"task",task="search-literal",query="pear",path=p,sha256=q["sha256"])
        self.assertEqual([x["line"] for x in r["matches"]],[1,3])
        x = self.ok(s,"create",path="文档/input.json",text='{"title":"汐","done":false}')
        q2 = self.ok(s,"task",task="format-json",path="文档/input.json",sha256=x["sha256"],
                     output_path="文档/readable.json")
        self.assertTrue(q2["output"]["created"])
        self.assertEqual(json.loads((self.grant/"文档/readable.json").read_text()), {"title":"汐","done":False})
        self.ok(s,"task",task="copy-text",path=p,sha256=q["sha256"],output_path="文档/副本.tsv")
        self.readback("文档/副本.tsv",b)
        data = self.ok(s,"list",path="文档")
        self.assertTrue(data["complete"])
        self.assertEqual(len(data["entries"]),5)
        self.assertEqual((self.grant/p).read_text(), b)
        trails = (self.state/"shio-actions/notes/.audit.json").read_text()
        for private in (str(self.grant), "pear", "readable.json", q["sha256"]):
            self.assertNotIn(private, trails)
        self.assertIn('"workspace.task"', trails)

    def test_nofollow_special_files_and_stale_root(self):
        s = self.grant_server()
        hidden = self.outside / "secret.txt"
        hidden.write_text("sentinel")
        os.link(hidden,self.grant/"shared.txt")
        (self.grant/"redirect").symlink_to(self.outside, target_is_directory=True)
        (self.grant/"redirect.txt").symlink_to(hidden)
        os.mkfifo(self.grant/"fifo.txt")
        (self.grant/"writable.txt").write_text("owner not isolated")
        (self.grant/"writable.txt").chmod(0o666)
        (self.grant/".hidden").mkdir()
        (self.grant/"too-big.txt").write_bytes(b"x"*13000)
        for filename in ("../outside/secret.txt",str(hidden),".hidden/output.txt","redirect/secret.txt",
                         "redirect.txt","fifo.txt","shared.txt","writable.txt","fake.sh","a//x.txt",
                         "a/\u202eexample.txt","too-big.txt"):
            self.bad(s,"read",path=filename)
        self.bad(s,"create",path="redirect/output.txt",text="no")
        self.bad(s,"create",path="redirect.txt",text="no")
        self.assertEqual([f.name for f in self.outside.iterdir()],["secret.txt"])
        self.assertEqual(hidden.read_text(),"sentinel")
        items={e["name"] for e in self.ok(s,"list",path="")["entries"]}
        self.assertEqual(items,{"too-big.txt"})
        self.grant.rename(self.root/"previous-grant")
        self.grant.mkdir(mode=0o700)
        self.bad(s,"create", "denied", path="replacement.txt", text="not allowed")
        self.assertEqual(list(self.grant.iterdir()),[])

    def test_grant_launcher_checks(self):
        bad = self.root/"link"
        bad.symlink_to(self.grant, target_is_directory=True)
        weak = self.root/"weak"; weak.mkdir(mode=0o755)
        for p in (bad, weak, Path("/"), self.state / "shio-actions"):
            r=subprocess.run([common.ENTRY,"mcp-workspace",str(p),"create"],env=self.env,
                             input="",capture_output=True,text=True,timeout=3)
            self.assertNotEqual(r.returncode,0,r)
            self.assertEqual(r.stdout,"",r)

    def test_application_feedback_with_live_workspace(self):
        s=self.grant_server(watch=True)
        before=self.ok(s,"watch",verb="start")
        self.assertEqual(before["state"],"running")
        v=self.watch_until(s,lambda x:x.get("ready") and x["snapshot"]["files_observed"]==0)
        digest=v["snapshot"]["metadata_revision"]; pid=v["snapshot"]["run_id"]
        self.ok(s,"create",path="live.md",text="work in progress")
        v=self.watch_until(s,lambda x:x.get("ready") and x["snapshot"]["files_observed"]==1)
        self.assertEqual(v["snapshot"]["run_id"],pid)
        self.assertNotEqual(v["snapshot"]["metadata_revision"],digest)
        self.assertEqual(self.ok(s,"watch",verb="stop")["state"],"stopped")
        self.assertNotIn("snapshot",self.ok(s,"watch",verb="status"))
        self.ok(s,"watch",verb="start")
        w=self.watch_until(s,lambda x:x.get("ready"))
        self.assertNotEqual(w["snapshot"]["run_id"],pid)
        s.close()
        self.assertEqual(s.p.returncode,0)
        s=self.grant_server(watch=True)
        self.assertEqual(self.ok(s,"watch",verb="status")["state"],"stopped")

    def test_range_and_notification_gates(self):
        s=self.open("mcp-workspace",str(self.grant),"create",init=False)
        self.bad(s,"create",path="before-init.txt",text="must not run")
        s.initialize()
        s.notify("tools/call",{"name":"shio_workspace_create","arguments":{"path":"notify.txt","text":"must not run"}})
        self.assertEqual(self.ok(s,"list",path="")["entries"],[])
        self.bad(s,"create","quota",path="extra.txt",text="鹅"*4097)
        self.bad(s,"create","invalid",path="extra.txt",text="text\0binary")
        self.assertEqual(list(self.grant.iterdir()),[])


if __name__=="__main__":
    if os.getuid()==0 or any(int(x.split()[1],16) for x in Path("/proc/self/status").read_text().splitlines()
                             if x.split(":")[0] in ("CapEff","CapPrm","CapInh","CapAmb")):
        raise SystemExit("Run the product test under an ordinary account with zero capabilities")
    unittest.main(verbosity=2)
