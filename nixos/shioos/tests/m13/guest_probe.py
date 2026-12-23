"""M13's ordinary headless readback. No writes or network from this process."""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys

UID=15008
PROTOCOL="2025-11-25"
NAMES={"shio_system_summary","shio_service_status","shio_desktop_evidence"}
LOCK_HASH="705665eb21ab76af993c12c31c7b3afbc66975cf1a962286700dcea753f0c90f"


def need(value,code):
    if not value:
        raise ValueError(code)


def requests():
    return [
        dict(method="initialize",id=1,params={"protocolVersion":PROTOCOL,"capabilities":{},
             "clientInfo":{"name":"m13-boot-proof","version":"1"}}),
        dict(method="notifications/initialized"),
        dict(method="tools/list",id=2),
        dict(method="tools/call",id=3,params={"name":"shio_system_summary"}),
        dict(method="tools/call",id=4,params={"name":"shio_service_status","arguments":{"role":"system"}}),
        dict(method="tools/call",id=5,params={"name":"shio_desktop_evidence"}),
    ]


def validate(msg):
    need([m.get("id") for m in msg]==[1,2,3,4,5] and all(m.get("jsonrpc")=="2.0" for m in msg),"mcp order")
    need(msg[0]["result"]["protocolVersion"]==PROTOCOL,"mcp protocol")
    ts=msg[1]["result"]["tools"]
    need(len(ts)==3 and {t["name"] for t in ts}==NAMES and
         all(t["annotations"]["readOnlyHint"] is True and t["annotations"]["destructiveHint"] is False for t in ts),
         "mcp scope")
    values=[]
    for m in msg[2:]:
        r=m["result"]
        need(r["isError"] is False and r["structuredContent"]==json.loads(r["content"][0]["text"]),
             "invalid MCP response")
        values.append(r["structuredContent"])
    a,b,c=values
    need(a["architecture"]=="aarch64" and a["kernel_version"]=="6.18.68" and a["os"]["id"]=="nixos","system reply")
    need(b["unit"]=="multi-user.target" and b["active"]=="active" and b["probe"]=="observed","unit reply")
    need(c["display_manager"]["load"]=="not-found" and c["proves_rendering_or_touch"] is False,"desktop reply")
    return dict(mcp_protocol=PROTOCOL,mcp_tools=sorted(NAMES),mcp_tool_calls=3,
                os_id="nixos",kernel_version=a["kernel_version"],multi_user_active=True,
                display_manager="not-found",graphics_runtime_tested=False)


def efi_entry(path=Path("/sys/firmware/efi/efivars/"
                        "LoaderEntrySelected-4a67b082-0a4c-41cf-b6c7-440b29bb8c4f")):
    # Read only the standardized public BLS entry ID in this VM; not arbitrary variables.
    with path.open("rb") as f:
        data=f.read(1025)
    need(4<len(data)<=1024 and len(data)%2==0,"invalid EFI entry length")
    value=data[4:].decode("utf-16-le").rstrip("\x00")
    need(value=="shioos-test.conf","wrong boot manager entry")
    return value


def main():
    need(os.getuid()==os.geteuid()==os.getgid()==os.getegid()==UID and
         set(os.getgroups())<={UID},"uid or groups")
    p=dict(line.split(":",1) for line in Path("/proc/self/status").read_text().splitlines() if ":" in line)
    fields=("CapEff","CapPrm","CapBnd","CapInh","CapAmb")
    need(p["NoNewPrivs"].strip()=="1" and all(int(p[x].strip(),16)==0 for x in fields),"capability policy")
    lock=Path("/mnt/shio-m13/board-lock.json").read_bytes()
    need(hashlib.sha256(lock).hexdigest()==LOCK_HASH,"wrong lock")
    names={Path(n).stem.replace("-","_") for n in json.loads(lock)["modules"]}
    need(len(names)==36,"lock names")
    loaded={x.split()[0] for x in Path("/proc/modules").read_text().splitlines() if x}
    need(not names&loaded,"matching board module live")
    for x in (Path("/etc/shio/board-modules"),Path("/run/booted-system/kernel-modules"),
              Path("/lib/modules/7.4.0-ylp-preview")):
        need(not x.exists() and not x.is_symlink(),"not the default stage2")
    server=json.loads(Path("/etc/shio/mcp.json").read_text())["mcpServers"]["shio"]
    cmd=server["command"]
    need(re.fullmatch(r"/nix/store/[a-z0-9]{32}-shioctl-0\.2\.0/bin/shioctl",cmd) and
         Path(cmd).resolve(strict=True)==Path("/run/current-system/sw/bin/shioctl").resolve(strict=True) and
         server["args"]==["mcp"],"not installed MCP entry")
    wire="".join(json.dumps(dict(x,jsonrpc="2.0"))+"\n" for x in requests())
    r=subprocess.run([cmd,"mcp"],input=wire,text=True,capture_output=True,check=True,timeout=30)
    need(not r.stderr and len(r.stdout)<32768,"mcp transport")
    result=validate([json.loads(x) for x in r.stdout.splitlines()])
    print("M13_MCP="+json.dumps(dict(result,uid=UID,cap_eff=0,cap_prm=0,cap_bnd=0,no_new_privs=True,
          board_names_checked=36,board_named_modules_active=0,board_data_tree_present=False),
          sort_keys=True,separators=(",",":")),flush=True)


if __name__=="__main__":
    if sys.argv[1:]==["--efi-entry"] and os.getuid()==0:
        print("M13_EFI_ENTRY="+efi_entry(),flush=True)
    else:
        need(len(sys.argv)==1,"bad probe mode")
        main()
