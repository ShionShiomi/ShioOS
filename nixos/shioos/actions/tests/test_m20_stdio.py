#!/usr/bin/env python3
"""Independent MCP stdio/real filesystem product acceptance. No mocks for product calls."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import select
import subprocess
import tempfile
import time
import unittest

ENTRY=os.environ.get("SHIO_TEST_ENTRY","")
def sha(t):return hashlib.sha256(t.encode("utf-8")).hexdigest()

class Server:
    def __init__(self,env,args=("mcp",)):
        self.p=subprocess.Popen([ENTRY,*args],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
                                env=env,bufsize=0)
        self.buf=b"";self.n=0
    def send(self,req):
        self.p.stdin.write(json.dumps(req,ensure_ascii=False,separators=(",",":")).encode()+b"\n")
        self.p.stdin.flush()
    def recv(self,timeout=1.6):
        end=time.monotonic()+timeout
        while b"\n" not in self.buf:
            left=end-time.monotonic()
            if left<=0 or not select.select([self.p.stdout],[],[],left)[0]:raise AssertionError("MCP reply timeout")
            b=os.read(self.p.stdout.fileno(),65536)
            if not b:raise AssertionError("MCP exited before complete reply")
            self.buf+=b
            if len(self.buf)>512*1024:raise AssertionError("unbounded server output")
        line,self.buf=self.buf.split(b"\n",1);return json.loads(line)
    def rpc(self,method,params=None):
        self.n+=1;req={"jsonrpc":"2.0","id":self.n,"method":method}
        if params is not None:req["params"]=params
        self.send(req);res=self.recv()
        assert res.get("jsonrpc")=="2.0" and res.get("id")==self.n,res
        return res
    def notify(self,method,params=None):
        req={"jsonrpc":"2.0","method":method}
        if params is not None:req["params"]=params
        self.send(req)
    def initialize(self):
        r=self.rpc("initialize",{"protocolVersion":"2024-11-05","capabilities":{},"clientInfo":{"name":"acceptance","version":"1"}})
        assert "result" in r and "error" not in r,r
        self.notify("notifications/initialized")
        return r
    def tool(self,name,args):return self.rpc("tools/call",{"name":name,"arguments":args})
    def close(self):
        if self.p.stdin and not self.p.stdin.closed:self.p.stdin.close()
        try:self.p.wait(timeout=.7)
        except subprocess.TimeoutExpired:
            self.p.terminate()
            try:self.p.wait(timeout=.4)
            except subprocess.TimeoutExpired:self.p.kill();self.p.wait(timeout=.4)
        if self.p.stdout:self.p.stdout.close()

class ProductTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not ENTRY or not Path(ENTRY).is_absolute() or not os.access(ENTRY,os.X_OK):
            raise unittest.SkipTest("provide absolute executable SHIO_TEST_ENTRY")
        assert os.getuid()!=0 and os.getuid()==os.geteuid()
        caps=Path("/proc/self/status").read_text().splitlines()
        for name in ("CapEff","CapPrm","CapAmb"):
            assert int(next(x for x in caps if x.startswith(name+":")).split()[1],16)==0
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(prefix="shio-m20-integration-")
        self.addCleanup(self.tmp.cleanup)
        self.home=Path(self.tmp.name)
        self.state=self.home/"state";self.state.mkdir(mode=0o700)
        self.run=self.home/"runtime";self.run.mkdir(mode=0o700)
        self.dir=self.state/"shio-actions"
        self.env={**os.environ,"HOME":str(self.home),"XDG_STATE_HOME":str(self.state),"XDG_RUNTIME_DIR":str(self.run)}
        # No access to an existing user D-Bus session; isolated runtime.
        self.env.pop("DBUS_SESSION_BUS_ADDRESS",None)
        self.s=None
    def start(self,initialize=True):
        self.s=Server(self.env);self.addCleanup(self.s.close)
        if initialize:self.s.initialize()
        return self.s
    def cli(self,*args,check=True):
        r=subprocess.run([ENTRY,*args],env=self.env,capture_output=True,text=True,timeout=2)
        if check:self.assertEqual(r.returncode,0,r.stderr)
        return r
    def good(self,res):
        self.assertNotIn("error",res,res)
        obj=res["result"];self.assertFalse(obj.get("isError",False),obj)
        d=obj.get("structuredContent");self.assertIsInstance(d,dict,res);self.assertIs(d.get("ok"),True,d)
        return d
    def bad(self,res):
        if "error" in res:return
        obj=res.get("result",{});d=obj.get("structuredContent",{})
        self.assertTrue(obj.get("isError") is True or d.get("ok") is False,res)
    def put(self,s,name,text,previous=None):
        args={"name":name,"text":text}
        if previous is not None:args["previous_sha256"]=previous
        d=self.good(s.tool("shio_note_put",args))
        self.assertEqual((d["name"],d["text"],d["sha256"]),(name,text,sha(text)))
        return d
    def note_file(self,n):return self.dir/"notes"/n
    def wait_session(self,path,note_count,notes):
        end=time.monotonic()+1.8
        while time.monotonic()<end:
            try:
                j=json.loads(path.read_text())
                if j.get("note_count")==note_count and j.get("notes")==notes:return j
            except (OSError,json.JSONDecodeError):pass
            time.sleep(.04)
        self.fail("actual rendered JSON not consistent with notes index")
    def test_init_list_notification_and_schema(self):
        s=self.start(False)
        self.bad(s.tool("shio_note_put",{"name":"early.txt","text":"must never execute"}))
        self.assertFalse(self.note_file("early.txt").exists())
        s.initialize()
        tools=s.rpc("tools/list",{})["result"]["tools"]
        names={x["name"] for x in tools}
        self.assertTrue({"shio_note_put","shio_note_get","shio_note_list","shio_run_task","shio_app_control",
                         "shio_system_summary","shio_service_status","shio_desktop_evidence"}<=names)
        cfg=json.loads(Path(ENTRY).resolve().with_name("config.json").read_text())
        has_touch=Path(cfg["observer"]).with_name("ylp_readiness.py").is_file()
        self.assertEqual("shio_ylp_readiness" in names,has_touch)
        for tool,args in (("shio_system_summary",{}),("shio_service_status",{"role":"system"}),
                          ("shio_desktop_evidence",{}),("shio_ylp_readiness",{"kind":"touch"})):
            if tool=="shio_ylp_readiness" and not has_touch:continue
            r=s.tool(tool,args);self.assertIn("result",r,r);self.assertNotIn("error",r,r)
        self.assertFalse(any(x in names for x in ("audit_pending","acknowledge_pending","acknowledge-reviewed","shell","exec")))
        s.notify("tools/call",{"name":"shio_note_put","arguments":{"name":"notify.txt","text":"must not execute"}})
        self.assertEqual(self.good(s.tool("shio_note_list",{}))["notes"],[])
        self.assertFalse(self.note_file("notify.txt").exists())
        # Malformed and oversized frames must be drained without effects.
        payload={"jsonrpc":"2.0","id":{},"method":"tools/call","params":{"name":"shio_note_put","arguments":{"name":"badid.txt","text":"no"}}}
        s.send(payload);self.bad(s.recv())
        raw=b'{"jsonrpc":"2.0","id":999,"id":1000,"method":"tools/call","params":{"name":"shio_note_put","arguments":{"name":"duplicate.txt","text":"no"}}}\n'
        s.p.stdin.write(raw);s.p.stdin.flush();self.bad(s.recv())
        big={"jsonrpc":"2.0","id":1001,"method":"tools/call","params":{"name":"shio_note_put","arguments":{"name":"big.txt","text":"a"*66000}}}
        s.send(big);self.bad(s.recv())
        self.assertEqual(self.good(s.tool("shio_note_list",{}))["notes"],[])
        for n in ("badid.txt","duplicate.txt","big.txt"):self.assertFalse(self.note_file(n).exists())
    def test_real_note_lifecycle_tasks_cas_privacy_reconnect(self):
        s=self.start()
        n="observed.md";old="beta\nalpha\nbeta\n";p=self.put(s,n,old)
        self.assertEqual(self.note_file(n).read_text(),old)
        self.assertEqual(self.note_file(n).stat().st_mode&0o777,0o600)
        get=self.good(s.tool("shio_note_get",{"name":n}));self.assertEqual(get["text"],old)
        self.bad(s.tool("shio_note_put",{"name":n,"text":"overwrite","previous_sha256":None}))
        self.bad(s.tool("shio_note_put",{"name":n,"text":"stale","previous_sha256":"0"*64}))
        self.assertEqual(self.note_file(n).read_text(),old)
        q=self.put(s,n,"red blue\nred\n",p["sha256"])
        self.assertEqual(self.note_file(n).read_text(),q["text"])
        self.bad(s.tool("shio_run_task",{"task":"sort-unique-lines","name":n,"sha256":p["sha256"]}))
        d=self.good(s.tool("shio_run_task",{"task":"sort-unique-lines","name":n,"sha256":q["sha256"]}))
        self.assertEqual(d["stdout"].splitlines(),["red","red blue"])
        d=self.good(s.tool("shio_run_task",{"task":"count-words","name":n,"sha256":q["sha256"]}))
        self.assertEqual(d["stdout"].strip(),"3")
        self.assertEqual(self.note_file(n).read_text(),q["text"])
        expected=[{"name":n,"sha256":q["sha256"],"bytes":len(q["text"].encode())}]
        self.assertEqual(self.good(s.tool("shio_note_list",{}))["notes"],expected)
        s.close();s=self.start()
        self.assertEqual(self.good(s.tool("shio_note_get",{"name":n}))["text"],q["text"])
        self.assertEqual(self.good(s.tool("shio_note_list",{}))["notes"],expected)
        trail=self.dir/"notes"/".audit.json"
        self.assertTrue(trail.is_file(),"expected real private audit")
        raw=trail.read_text()
        for value in (n,old,q["text"],q["sha256"],str(self.home)):self.assertNotIn(value,raw)
        obj=json.loads(raw);self.assertLessEqual(len(obj["records"]),128)
        for row in obj["records"]:self.assertEqual(set(row),{"action","phase","outcome","minute"})
    def test_invalid_paths_sizes_and_tasks(self):
        s=self.start()
        p=self.put(s,"good.txt","keep")
        outside=self.state/"outside.txt";outside.write_text("sentinel")
        for args in [
          {"name":"../outside.txt","text":"evil"},
          {"name":str(outside),"text":"evil"},
          {"name":".hidden.txt","text":"evil"},
          {"name":"hello.sh","text":"echo unsafe"},
          {"name":"many.txt","text":"a"*8193},
          {"name":"bad.txt","text":"x\u0000y"},
          {"name":"bad.txt","text":"x","unexpected":"field"}]:
            self.bad(s.tool("shio_note_put",args))
        self.bad(s.tool("shio_run_task",{"task":"shell","name":"good.txt","sha256":p["sha256"]}))
        self.bad(s.tool("shio_run_task",{"task":"count-words","name":"../outside.txt","sha256":sha("sentinel")}))
        self.bad(s.tool("shio_app_control",{"app":"arbitrary-app","verb":"start"}))
        self.assertEqual(outside.read_text(),"sentinel")
        self.assertEqual(self.note_file("good.txt").read_text(),"keep")
        self.assertEqual([x["name"] for x in self.good(s.tool("shio_note_list",{}))["notes"]],["good.txt"])
    def test_actual_preview_index_and_restart(self):
        s=self.start();p=self.put(s,"one.txt","one")
        expected=[{"name":"one.txt","sha256":p["sha256"],"bytes":3}]
        render=self.dir/"renders"/"session.txt"
        a=self.good(s.tool("shio_app_control",{"app":"notes-preview","verb":"start"}))
        self.assertEqual(a["state"],"running");self.assertEqual(a["preview"]["note_count"],1);self.assertEqual(a["preview"]["notes"],expected)
        j=self.wait_session(render,1,expected);self.assertIn("run_id",j)
        self.good(s.tool("shio_app_control",{"app":"notes-preview","verb":"status"}))
        # An actual edit during this same running worker must appear in the
        # real rendered index, with the same run_id, without restarting.
        p=self.put(s,"one.txt","new version",p["sha256"])
        expected=[{"name":"one.txt","sha256":p["sha256"],"bytes":len(p["text"].encode())}]
        changed=self.wait_session(render,1,expected);self.assertEqual(j["run_id"],changed["run_id"])
        b=self.good(s.tool("shio_app_control",{"app":"notes-preview","verb":"stop"}));self.assertEqual(b["state"],"stopped")
        q=self.put(s,"two.md","twice")
        expected.append({"name":"two.md","sha256":q["sha256"],"bytes":5})
        a=self.good(s.tool("shio_app_control",{"app":"notes-preview","verb":"start"}))
        self.assertEqual(a["preview"]["note_count"],2);self.assertEqual(a["preview"]["notes"],expected)
        jj=self.wait_session(render,2,expected);self.assertNotEqual(j["run_id"],jj["run_id"])
        s.close();s=self.start()
        self.assertEqual(self.good(s.tool("shio_note_list",{}))["notes"],expected)
        # The old instance belongs to the old server; it cannot be inherited.
        status=self.good(s.tool("shio_app_control",{"app":"notes-preview","verb":"status"}))
        self.assertEqual(status["state"],"stopped")
        self.good(s.tool("shio_app_control",{"app":"notes-preview","verb":"start"}))
        self.wait_session(render,2,expected)
        self.assertEqual(self.good(s.tool("shio_app_control",{"app":"notes-preview","verb":"stop"}))["state"],"stopped")
    def test_release_unit_mutation_denied_before_audit(self):
        s=self.start()
        # Real product RPC, no bus or mutation calls needed. Ensure the denial
        # neither creates an audit record nor strands an unfinished pre.
        trail=self.dir/"notes"/".audit.json"
        before=trail.read_bytes() if trail.exists() else None
        tools=s.rpc("tools/list",{})["result"]["tools"]
        control=next(d for d in tools if d["name"]=="shio_app_control")
        self.assertIn("only status",control["description"])
        self.assertEqual(control["inputSchema"]["allOf"][0]["then"]["properties"]["verb"]["const"],"status")
        for verb in ("start","stop"):
            r=s.tool("shio_app_control",{"app":"notes-user-service","verb":verb})
            self.bad(r)
            result=r["result"]["structuredContent"]
            self.assertEqual(result["reason"],"unit_provenance_unverified")
            self.assertFalse(result["ok"]);self.assertTrue(result["effect_not_started"])
            self.assertFalse(result["provenance_verified"]);self.assertIsNone(result["observed"])
            self.assertEqual(trail.read_bytes() if trail.exists() else None,before)
        # Rejected unit verbs do not disable audited ordinary preview/note use.
        self.put(s,"after-denial.txt","still works")
        self.assertEqual(self.good(s.tool("shio_note_get",{"name":"after-denial.txt"}))["text"],"still works")
    def test_user_service_without_existing_bus(self):
        if Path(f"/run/user/{os.getuid()}/bus").exists():self.skipTest("real owner bus exists; do not query this host service")
        s=self.start()
        r=s.tool("shio_app_control",{"app":"notes-user-service","verb":"status"})
        self.assertNotIn("error",r)
        obj=r["result"];d=obj["structuredContent"]
        self.assertIs(obj["isError"],True);self.assertIs(d["ok"],False)
        self.assertIn(d["outcome"],("unavailable","unknown"));self.assertIsNone(d["observed"]);self.assertIsNone(d["changed"])
    def test_operator_recovery_if_component_provided(self):
        # No mocked audit or MCP. Seed a real persisted pre via Store private API
        # in the same dedicated test workspace, after product stdio has ended.
        private=Path(ENTRY).resolve().with_name("store.py")
        if not private.is_file():self.skipTest("no installed private Store for restart fixture")
        spec=importlib.util.spec_from_file_location("actual_installed_store",private)
        mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod);Store=mod.Store
        s=self.start();p=self.put(s,"recover.txt","effect to inspect")
        busy=self.cli("inspect","recover.txt",check=False)
        self.assertNotEqual(busy.returncode,0,"owner CLI must not read during an active exclusive server")
        s.close()
        with Store(self.dir/"notes") as store:store.audit("write","pre","pending")
        before=self.note_file("recover.txt").read_text()
        cli=self.cli("audit-status");self.assertIn("pending",cli.stdout.lower())
        inspection=self.cli("inspect","recover.txt");self.assertIn(before,inspection.stdout)
        self.cli("acknowledge-reviewed","write")
        self.assertNotEqual(self.cli("acknowledge-reviewed","write",check=False).returncode,0)
        self.assertEqual(self.note_file("recover.txt").read_text(),before)
        obj=json.loads((self.dir/"notes"/".audit.json").read_text())
        self.assertEqual(obj["records"][-1]["outcome"],"reviewed_unknown")
        s=self.start();self.assertEqual(self.good(s.tool("shio_note_get",{"name":"recover.txt"}))["sha256"],p["sha256"])
if __name__=="__main__":unittest.main(verbosity=2)
