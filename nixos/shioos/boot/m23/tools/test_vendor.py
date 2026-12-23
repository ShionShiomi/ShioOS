#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Offline exact companion positive and meaningful malformed byte negatives."""
import argparse,json
from pathlib import Path
import struct,subprocess,sys,tempfile
import importlib.util
spec=importlib.util.spec_from_file_location('m23_vendor',Path(__file__).resolve().with_name('build_vendor.py'))
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for arg in ("official","base-dtb","m22-directory","fixture","fragment"):
        p.add_argument("--"+arg,required=True,type=Path)
    a=p.parse_args()
    d=m.read_local(a.base_dtb,m.DTB_LEN);v=m.read_local(a.fixture,m.VENDOR_LEN);f=m.read_local(a.fragment,m.FRAGMENT_LEN)
    assert m.digest(v)==m.VENDOR_HASH and m.digest(f)==m.FRAGMENT_HASH
    report=m.inspect_vendor(v,d,f)
    assert report["table"]["entries"]==1 and report["bootconfig_bytes"]==0
    for name,(n,h,k,r) in m.M22.items():
        raw=m.read_local(a.m22_directory/name,n);assert m.digest(raw)==h
        m.inspect_m22(raw,k,r)
    def flip(b,offset):
        z=bytearray(b);z[offset]^=1;return bytes(z)
    cases=[
        ("magic changed",flip(v,0)),("header version changed",flip(v,8)),
        ("placeholder load-address changed",flip(v,16)),("vendor command metadata changed",flip(v,28)),
        ("bootconfig declaration changed",flip(v,2124)),("fragment data changed",flip(v,4096+150)),
        ("fragment padding changed",flip(v,4096+512)),("embedded DTB changed",flip(v,8192+1000)),
        ("table relative offset changed",flip(v,126976+4)),("table type changed",flip(v,126976+8)),
        ("table name changed",flip(v,126976+12)),("board_id changed",flip(v,126976+44)),
        ("table padding changed",flip(v,126976+108)),("truncated archive",v[:-1]),
        ("appended byte",v+b"\0"),
    ]
    passed=[]
    for name,b in cases:
        try:m.inspect_vendor(b,d,f)
        except (ValueError,struct.error):passed.append(name)
        else:raise AssertionError(name)
    for name,b in (("fragment pathname altered",flip(f,110)),("fragment file mode altered",flip(f,20)),
                   ("fragment trailing nonzero",flip(f,len(f)-1))):
        try:m.inspect_fragment(b)
        except (ValueError,struct.error):passed.append(name)
        else:raise AssertionError(name)
    with tempfile.TemporaryDirectory(prefix="m23-reject-") as tmp:
        o=Path(tmp);bad=o/"dtb";bad.write_bytes(flip(d,1000));out=o/"new"
        cmd=[sys.executable,"-IB",str(Path(__file__).resolve().with_name("build_vendor.py")),
             "--official",str(a.official),"--base-dtb",str(bad),
             "--m22-directory",str(a.m22_directory),"--out",str(out)]
        proc=subprocess.run(cmd,capture_output=True,text=True,timeout=15)
        assert proc.returncode==2 and not out.exists() and not proc.stdout
        passed.append("actual builder refuses altered public DTB before output")
    print(json.dumps({"positive":"exact public companion + three fixed M22 roles","negative_cases_passed":passed,
                      "negative_count":len(passed),"device_access":False},indent=2))
if __name__=="__main__":main()
