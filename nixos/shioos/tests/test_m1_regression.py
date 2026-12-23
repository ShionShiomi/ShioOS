import io
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import shioctl as s

def request(method, params=None, i=1):
    q = {"jsonrpc": "2.0", "id": i, "method": method}
    if params is not None: q["params"] = params
    return q

def init(server):
    ans = server.handle(request("initialize", {"protocolVersion": s.PROTOCOL, "capabilities": {},
                                               "clientInfo": {"name": "check", "version": "1"}}))
    assert ans["result"]["protocolVersion"] == s.PROTOCOL
    assert server.handle({"jsonrpc": "2.0", "method": "notifications/initialized"}) is None

def entry(*args, stdin=b"", env=None):
    return subprocess.run([sys.executable, "-I", "-B", str(ROOT / "shioctl.py"), *args],
                          input=stdin, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          timeout=15, check=False, env=env)


class Probes(unittest.TestCase):
    def test_memory_units_and_missing(self):
        self.assertEqual(s.memory("MemTotal: 8192 kB\nMemAvailable: 0 kB")["total_bytes"], 8388608)
        self.assertEqual(s.memory("MemTotal: 8192 kB\nMemAvailable: 0 kB")["available_bytes"], 0)
        self.assertIsNone(s.memory("MemFree: 128 kB")["available_bytes"])

    def test_memory_rejects_malformed(self):
        for v in ("-1 kB", "2 GB", "99999999999999999 kB"):
            self.assertIsNone(s.memory("MemTotal: " + v)["total_bytes"])
        self.assertIsNone(s.memory("MemTotal: 2 kB\nMemAvailable: 3 kB")["available_bytes"])

    def test_os_whitelist(self):
        out = s.os_id('NAME="sensitive"\nID=nixos\nVERSION_ID="26.11"\nPRIVATE=secret\n')
        self.assertEqual(out, {"id": "nixos", "version_id": "26.11"})
        self.assertEqual(s.os_id('ID="hi there"'), {"id":None, "version_id":None})

    def test_real_entrypoint_summary(self):
        q = entry("summary"); self.assertEqual(q.returncode,0,q.stderr)
        report = json.loads(q.stdout)
        self.assertEqual(report["scope"],"current-linux-view")
        self.assertEqual(set(report), {"scope","os","architecture","kernel_version","uptime_seconds","memory"})
        self.assertNotIn("hostname", report)

    def test_summary_unknowns(self):
        with mock.patch.object(s, "read_fixed", return_value=None), mock.patch.object(s.platform,"release",return_value="private"):
            q=s.system_summary()
        self.assertIsNone(q["kernel_version"]); self.assertIsNone(q["uptime_seconds"])
        self.assertEqual(q["memory"],{"total_bytes":None,"available_bytes":None})

    def test_active_inactive_absent_and_failed(self):
        for active in ("active", "inactive", "failed"):
            self.assertEqual(s.parse_unit(0,f"ActiveState={active}\nLoadState=loaded\n")["active"],active)
        self.assertEqual(s.parse_unit(4,"LoadState=not-found\nActiveState=inactive"),{"load":"not-found","active":None})

    def test_invalid_unit_evidence(self):
        for rc,out in ((1,"LoadState=loaded\nActiveState=active"),(0,"LoadState=loaded\nLoadState=loaded")):
            self.assertEqual(s.parse_unit(rc,out),{"load":"unknown","active":"unknown"})
        q = s.parse_unit(0, "LoadState=loaded\nActiveState=new-private-string")
        self.assertEqual(q["active"],"unknown")

    def test_host_manager_absent(self):
        with mock.patch.object(s.Path, "is_dir", return_value=False), mock.patch.object(s.subprocess, "run") as run:
            q=s.service("display")
            self.assertEqual((q["load"],q["active"],q["probe"]),("unknown","unknown","no-system-manager"))
            run.assert_not_called()

    def test_only_fixed_query_and_env(self):
        sample=subprocess.CompletedProcess([],0,b"LoadState=loaded\nActiveState=active\n")
        with mock.patch.object(s.Path,"is_dir",return_value=True), mock.patch.object(s.os.path,"isfile",return_value=True), \
             mock.patch.object(s.os,"access",return_value=True), mock.patch.object(s.subprocess,"run",return_value=sample) as run:
            q=s.service("network")
        a,k=run.call_args
        self.assertEqual(a[0],["/run/current-system/sw/bin/systemctl","--system","--no-ask-password","--no-pager","show",
                               "--property=LoadState","--property=ActiveState","--","NetworkManager.service"])
        self.assertEqual(k["env"],{"LC_ALL":"C","SYSTEMD_COLORS":"0"})
        self.assertEqual(k["stdin"],subprocess.DEVNULL);self.assertLess(k["timeout"],2)
        self.assertFalse(k.get("shell",False));self.assertEqual(q["active"],"active")

    def test_query_timeout(self):
        with mock.patch.object(s.Path,"is_dir",return_value=True), mock.patch.object(s.os.path,"isfile",return_value=True), \
             mock.patch.object(s.os,"access",return_value=True), mock.patch.object(s.subprocess,"run",side_effect=subprocess.TimeoutExpired("systemctl",1.5)):
            self.assertEqual(s.service("system")["probe"],"unavailable")

    def test_connector_aggregate_only(self):
        fake = [Path("/test/card0-DSI-1"),Path("/test/card0-HDMI-A-1"),Path("/test/renderD128")]
        with mock.patch.object(s.Path,"iterdir",return_value=iter(fake)), mock.patch.object(s,"read_fixed",side_effect=["connected\n",None]) as read:
            self.assertEqual(s.drm(),{"probe":"observed","readable":1,"connected":1,"unknown":1})
            self.assertTrue(all(str(c.args[0]).endswith("/status") for c in read.call_args_list))

    def test_drm_unavailable_not_zero(self):
        with mock.patch.object(s.Path,"iterdir",side_effect=PermissionError()):
            self.assertIsNone(s.drm()["connected"])

    def test_gui_nonclaim(self):
        q=entry("desktop"); self.assertEqual(q.returncode,0)
        self.assertIs(json.loads(q.stdout)["proves_rendering_or_touch"],False)


class Stdio(unittest.TestCase):
    def setUp(self):
        self.s=s.Server()

    def test_handshake(self):
        self.assertEqual(self.s.handle(request("tools/list"))["error"]["code"],-32002)
        init(self.s)
        self.assertEqual(self.s.handle(request("ping",i="p"))["id"],"p")
        self.assertEqual(len(self.s.handle(request("tools/list"))["result"]["tools"]),3)
        self.assertEqual(self.s.handle(request("initialize"))["error"]["code"],-32600)

    def test_version_negotiation(self):
        p={"protocolVersion":"2099-01-01","capabilities":{},"clientInfo":{"name":"test","version":"1"}}
        self.assertEqual(self.s.handle(request("initialize",p))["result"]["protocolVersion"],s.PROTOCOL)
        self.assertEqual(self.s.handle(request("tools/list"))["error"]["code"],-32002)

    def test_invalid_ids_and_unknown_method(self):
        for i in (True, None, [], {}, 1.5):
            self.assertEqual(self.s.handle(request("ping",i=i))["error"]["code"],-32600)
        self.assertEqual(self.s.handle(request("system.exec"))["error"]["code"],-32601)

    def test_no_privilege_from_environment(self):
        with mock.patch.dict(os.environ,{"SHIO_CONTROL":"1","SHIO_DESKTOP":"1","DBUS_SYSTEM_BUS_ADDRESS":"tcp:invalid"}):
            init(self.s)
            tools=self.s.handle(request("tools/list"))["result"]["tools"]
            self.assertTrue(all(t["annotations"]["readOnlyHint"] for t in tools)); self.assertEqual(len(tools),3)

    def test_rejected_args_never_dispatch(self):
        init(self.s)
        with mock.patch.object(s,"service") as run:
            for args in ({"role":"ssh.service"},{"role":"-t"},{"role":"/tmp/x"},{"role":"system","command":"status"},
                         {"role":["system"]},{},None):
                res=self.s.handle(request("tools/call",{"name":"shio_service_status","arguments":args}))
                self.assertEqual(res["error"]["code"],-32602)
            run.assert_not_called()

    def test_invalid_extra_and_unknown_tools(self):
        init(self.s)
        for obj in ({"name":"shio_system_summary","arguments":{"path":"/tmp/example"}},
                    {"name":"service_restart","arguments":{"role":"system"}},
                    {"name":"shio_desktop_evidence","arguments":[]},{"name":[]},{}, {"name":"shio_system_summary","junk":"x"}):
            q=self.s.handle(request("tools/call",obj));self.assertEqual(q["error"]["code"],-32602)

    def test_request_result_types(self):
        init(self.s)
        q=self.s.handle(request("tools/call",{"name":"shio_service_status", "arguments":{"role":"system"}}))
        self.assertFalse(q["result"]["isError"])
        self.assertEqual(json.loads(q["result"]["content"][0]["text"]),q["result"]["structuredContent"])

    def test_malformed_frames_recover(self):
        frames = [b"\xff", b"{",b'{"jsonrpc":"2.0","method":"ping","id":1,"id":2}',
                  b'{"jsonrpc":"2.0","method":"ping","id":NaN}',b"x"*(s.MAX_FRAME+100),b"["*3000+b"]"*3000]
        raw=b"\n".join(frames+[s.dump(request("ping",i=7)).encode()])+b"\n"
        out=io.BytesIO(); s.serve(io.BytesIO(raw),out)
        msgs=[json.loads(l) for l in out.getvalue().splitlines()]
        self.assertEqual([x["error"]["code"] for x in msgs[:-1]],[-32700]*len(frames))
        self.assertEqual(msgs[-1],{"jsonrpc":"2.0","id":7,"result":{}})

    def test_depth_bounds_ignore_json_strings(self):
        s.bounded_depth(s.dump({"x": '[{"' * 200 + "]\\\\"}).encode())
        with self.assertRaises(ValueError):
            s.bounded_depth(b"[" * 33 + b"]" * 33)

    def test_one_notification_has_no_response(self):
        out=io.BytesIO()
        s.serve(io.BytesIO(b'{"jsonrpc":"2.0","method":"notifications/cancelled","params":{}}\n'),out)
        self.assertEqual(out.getvalue(), b"")

    def test_user_facing_mcp_pipe(self):
        qs=[request("initialize",{"protocolVersion":s.PROTOCOL,"capabilities":{},"clientInfo":{"name":"probe","version":"1"}}),
            {"jsonrpc":"2.0","method":"notifications/initialized"},request("tools/list",i=2),
            request("tools/call",{"name":"shio_system_summary","arguments":{}},i=3)]
        p=entry("mcp",stdin=("\n".join(map(s.dump,qs))+"\n").encode())
        self.assertEqual(p.returncode,0);self.assertEqual(p.stderr,b"")
        a=[json.loads(line) for line in p.stdout.splitlines()]
        self.assertEqual([x["id"] for x in a],[1,2,3]);self.assertEqual(len(a[1]["result"]["tools"]),3)
        self.assertEqual(a[2]["result"]["structuredContent"]["scope"],"current-linux-view")

    def test_direct_cli_errors(self):
        for argv in (["service","unknown"],["exec","anything"],["summary","/etc/passwd"],[]):
            p=entry(*argv);self.assertEqual(p.returncode,2);self.assertEqual(p.stdout,b"")


if __name__ == "__main__":
    unittest.main()
