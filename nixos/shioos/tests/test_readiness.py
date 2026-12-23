"""Synthetic sysfs + gate/stdio tests. No device interactions except fixed CLI smoke."""
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

SOURCE = Path(os.environ["SHIO_M4_SOURCE"]).resolve()


def module(name):
    spec = importlib.util.spec_from_file_location(name, SOURCE / f"{name}.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


s = module("shioctl")
ylp = module("ylp_readiness")


def mcp_messages(name, args):
    return [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize",
         "params": {"protocolVersion": "2025-11-25", "capabilities": {},
                    "clientInfo": {"name": "m4-test", "version": "1"}}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
         "params": {"name": name, "arguments": args}},
    ]


def launch(path, command, frames=()):
    call = subprocess.run([sys.executable, "-IB", str(path), *command],
                          input=b"".join((json.dumps(q)+"\n").encode() for q in frames),
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=12, check=False)
    return call, [json.loads(line) for line in call.stdout.splitlines()]


class Readiness(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root = Path(t.name) / "sys"
        self.root.mkdir()

    def mkdir(self, name):
        result = self.root / name
        result.mkdir(parents=True, exist_ok=True)
        return result

    def link(self, path, target):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.symlink_to(target)

    def touch_fixture(self, instance="spi0.0"):
        spi = self.mkdir(f"devices/platform/{instance}")
        self.link(self.root / f"bus/spi/devices/{instance}", spi)
        self.link(spi / "of_node", self.mkdir(ylp.TOUCH_NODE))
        self.link(spi / "driver", self.mkdir(ylp.TOUCH_DRIVER))
        return spi

    def sensor_fixture(self, state="running"):
        rp = self.mkdir("devices/platform/remoteproc0")
        self.link(self.root/"class/remoteproc/remoteproc0", rp)
        (rp/"firmware").write_text(ylp.SENSOR_FW_NAME+"\n")
        (rp/"state").write_text(state+"\n")
        ch = self.mkdir("devices/platform/remoteproc0/rpmsg0")
        self.link(self.root/"bus/rpmsg/devices/rpmsg0", ch)
        self.link(ch/"of_node", self.mkdir(ylp.CHANNEL_NODE))
        (ch/"name").write_text(ylp.CHANNEL_NAME+"\n")
        bank = self.mkdir("devices/platform/remoteproc0/rpmsg0/bank4")
        self.link(bank/"driver", self.mkdir(ylp.SENSOR_DRIVER))
        self.link(bank/"of_node", self.mkdir(ylp.CHANNEL_NODE+"/compute-cb@4"))
        return rp, ch, bank

    def usb_fixture(self, state):
        port = self.mkdir("devices/platform/a600000.usb")
        self.link(self.root/"class/udc/a600000.usb", port)
        (port / "state").write_text(state + "\n")
        return port

    def test_absent_is_not_observed(self):
        for kind in ylp.KINDS:
            self.assertEqual(ylp.snapshot(kind,self.root),ylp.result(kind,"not-observed"))

    def test_touch_registered_is_not_streaming_or_event_proof(self):
        spi = self.touch_fixture()
        p = self.mkdir(str(spi.relative_to(self.root)/"input/input0"))
        (p/"name").write_text(ylp.TOUCH_NAME+"\n")
        os.mkfifo(spi/"rearm_status")
        self.assertEqual(ylp.snapshot("touch",self.root), ylp.result(
            "touch", "input-registered-observed",touch_stream_checked=False))

    def test_touch_checks_real_device_and_driver(self):
        spi = self.touch_fixture()
        (spi/"driver").unlink()
        self.link(spi/"driver",self.mkdir("bus/spi/drivers/other"))
        self.assertEqual(ylp.snapshot("touch",self.root)["observation"],"device-observed")
        (spi/"of_node").unlink()
        self.assertEqual(ylp.snapshot("touch",self.root)["observation"],"not-observed")

    def test_multiple_touch_matches_do_not_pass(self):
        self.touch_fixture("spi8.0")
        self.touch_fixture("spi9.0")
        self.assertEqual(ylp.snapshot("touch",self.root)["observation"],"ambiguous")

    def test_sensor_matching_bank_but_no_samples(self):
        _,_,bank=self.sensor_fixture()
        self.assertEqual(ylp.snapshot("sensors", self.root), ylp.result(
            "sensors", "compute-bank-observed", bound_compute_banks=1,
            secure_channel_checked=False))
        (bank/"driver").unlink()
        self.assertEqual(ylp.snapshot("sensors", self.root)["observation"], "channel-observed")

    def test_sensor_offline_is_not_ready(self):
        self.sensor_fixture("offline")
        self.assertEqual(ylp.snapshot("sensors",self.root)["observation"],
                         "processor-observed-not-running")

    def test_usb_only_cached_state_no_marker_or_power_query(self):
        self.usb_fixture("configured")
        before={str(p) for p in self.root.rglob("*")}
        seen=[]
        original=os.open
        def audited(path, flags, *args, **kwargs):
            seen.append((str(path),flags))
            return original(path, flags,*args,**kwargs)
        with patch.object(ylp.os,"open",side_effect=audited):
            out=ylp.snapshot("usb",self.root)
        self.assertEqual([Path(p).name for p,_ in seen], ["state"])
        self.assertTrue(all((flags & os.O_ACCMODE)==os.O_RDONLY for _,flags in seen))
        self.assertEqual(before,{str(p) for p in self.root.rglob("*")})
        self.assertEqual(out,ylp.result("usb","gadget-configured-observed",
                                       controller_state="configured",host_network_checked=False))

    def test_unknown_attributes_are_not_echoed(self):
        port=self.usb_fixture("private value")
        self.assertEqual(ylp.snapshot("usb",self.root),ylp.result("usb","unavailable"))
        (port/"state").write_bytes(b"x"*1024)
        self.assertEqual(ylp.snapshot("usb",self.root),ylp.result("usb","unavailable"))

    def test_refuse_outside_sysfs_and_symlink_attributes(self):
        port=self.usb_fixture("configured")
        (port/"state").unlink()
        p=self.root.parent/"sentinel"
        p.write_text("configured")
        self.link(port/"state",p)
        self.assertEqual(ylp.snapshot("usb",self.root)["observation"],"unavailable")
        (self.root/"class/udc/a600000.usb").unlink()
        outside=self.root.parent/"foreign"
        outside.mkdir()
        (outside/"state").write_text("configured")
        self.link(self.root/"class/udc/a600000.usb",outside)
        self.assertEqual(ylp.snapshot("usb",self.root)["observation"],"unavailable")

    def test_bounded_enumeration_and_missing_attribute(self):
        for i in range(ylp.LIMIT+1):
            self.mkdir(f"bus/spi/devices/other{i}")
        self.assertEqual(ylp.snapshot("touch",self.root)["observation"],"unavailable")
        (self.usb_fixture("configured")/"state").unlink()
        self.assertEqual(ylp.snapshot("usb",self.root)["observation"],"unavailable")

    def test_sensor_cloned_channel_is_not_unique(self):
        rp, _, _=self.sensor_fixture()
        ch=self.mkdir(str(rp.relative_to(self.root)/"clone"))
        self.link(self.root/"bus/rpmsg/devices/clone",ch)
        self.link(ch/"of_node",self.root/ylp.CHANNEL_NODE)
        (ch/"name").write_text(ylp.CHANNEL_NAME)
        self.assertEqual(ylp.snapshot("sensors", self.root)["observation"],"ambiguous")


class EntryAndGate(unittest.TestCase):
    def test_stdio_selected_one_kind_and_read_only_tool_meta(self):
        call,res=launch(SOURCE/"shioctl.py",["mcp"],mcp_messages(s.YLP_NAME,{"kind":"usb"}))
        self.assertEqual(call.returncode,0,call.stderr)
        tools={t["name"]:t for t in res[1]["result"]["tools"]}
        self.assertEqual(len(tools),4)
        self.assertIs(tools[s.YLP_NAME]["annotations"]["readOnlyHint"],True)
        self.assertIs(tools[s.YLP_NAME]["inputSchema"]["additionalProperties"],False)
        out=res[2]["result"]["structuredContent"]
        self.assertEqual((out["scope"],out["kind"],out["proves_end_to_end"]),
                         (s.YLP_SCOPE,"usb",False))

    def test_production_entry_without_bundled_helper_rejects_the_tool(self):
        with tempfile.TemporaryDirectory() as d:
            f=Path(d)/"shioctl.py"
            shutil.copyfile(SOURCE/"shioctl.py",f)
            _,res=launch(f,["mcp"],mcp_messages(s.YLP_NAME,{"kind":"touch"}))
            self.assertEqual(len(res[1]["result"]["tools"]),3)
            self.assertEqual(res[2]["error"]["code"],-32602)
            call,_=launch(f,["readiness","touch"])
            self.assertEqual(call.returncode,2)

    def test_schema_rejects_multi_scope_and_extra_parameters_before_probe(self):
        helper=SOURCE/"ylp_readiness.py"
        with patch.object(s,"readiness") as probe:
            for args in ({},{ "kind":"all"},{"kind":["touch"]},{"kind":"usb","path":"/tmp"},
                         {"kind":{"usb":True}}, {"kind":"touch","timeout":10}):
                with self.assertRaises(s.Fault):
                    s.invoke(s.YLP_NAME,args,helper)
            probe.assert_not_called()

    def test_child_timeout_is_unknown_not_success(self):
        with patch.object(s.subprocess,"run",side_effect=subprocess.TimeoutExpired(["fixed"],2.5)) as run:
            report=s.readiness(SOURCE/"ylp_readiness.py","sensors")
        self.assertEqual(report,ylp.result("sensors","unavailable"))
        args,kwargs=run.call_args
        self.assertEqual(args[0][-1],"sensors")
        self.assertEqual(kwargs["stdin"],subprocess.DEVNULL)
        self.assertEqual(kwargs["env"],{"LC_ALL":"C"})

    def test_direct_cli_rejects_path_and_accepts_known_scope(self):
        call, res = launch(SOURCE/"shioctl.py",["readiness","touch"])
        self.assertEqual(call.returncode,0,call.stderr)
        self.assertEqual(res[0]["kind"],"touch")
        call,_=launch(SOURCE/"ylp_readiness.py",["usb","/tmp"])
        self.assertEqual(call.returncode,2)


if __name__ == "__main__":
    unittest.main()
