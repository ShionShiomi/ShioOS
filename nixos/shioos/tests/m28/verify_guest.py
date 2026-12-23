#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Actual packaged MCP stdio acceptance, run only in the disposable ARM64 VM."""
import hashlib,json,os,platform,subprocess,time
from pathlib import Path
exe="/mnt/shio-layer/pkg/bin/shioctl-actions"
project=Path(os.environ["HOME"])/"project"
assert hashlib.sha256((Path(exe).resolve().parent/"processes.py").read_bytes()).hexdigest()=="03c9b3899a445d4a3b500b57a552c0fa59d9cab3a8e23dae6ab2b5f106f39f2c"
def check(ok,msg):
    if not ok:raise RuntimeError(msg)
def sha(s):return hashlib.sha256(s.encode()).hexdigest()
check(os.getuid()==os.geteuid()==1000 and platform.machine()=="aarch64","wrong caller")
status=dict(l.split(":",1) for l in Path("/proc/self/status").read_text().splitlines() if ":" in l)
check(all(int(status[n],16)==0 for n in ("CapEff","CapPrm","CapAmb","CapBnd")) and int(status["NoNewPrivs"])==1,"privilege mismatch")
def start(args):
    p=subprocess.Popen([exe,*args],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True)
    return p
def request(p,i,name,args):
    r={"jsonrpc":"2.0","method":name,"params":args}
    if i is not None:r["id"]=i
    p.stdin.write(json.dumps(r)+"\n");p.stdin.flush()
    if i is None:return
    answer=json.loads(p.stdout.readline());check(answer["id"]==i,"id mismatch")
    return answer
def init(p):
    r=request(p,1,"initialize",{"protocolVersion":"2025-11-25","capabilities":{},"clientInfo":{"name":"layer-check","version":"1"}})
    check(r["result"]["serverInfo"]["name"]=="shioctl-actions","wrong MCP")
    request(p,None,"notifications/initialized",{})
def call(p,i,n,args,ok=True):
    r=request(p,i,"tools/call",{"name":"shio_workspace_"+n,"arguments":args})
    if not ok:
        check("error" in r or r["result"].get("isError"),"expected rejection");return
    obj=r["result"]["structuredContent"];check(obj.get("ok") is True,(n,obj));return obj
def stop(p):
    p.stdin.close();check(p.wait(timeout=8)==0,"unclean stdio close")
def watch(p,count):
    t=time.monotonic()+8
    while time.monotonic()<t:
        v=call(p,40,"watch",{"verb":"status"})
        if v.get("ready") and v["snapshot"]["files_observed"]==count:return v["snapshot"]
        time.sleep(.1)
    raise RuntimeError("watcher did not publish the observed file count")
# The first fixed executable in this freshly booted VM is GNU sort (no watcher yet).
fresh=project/"cold.tsv"; fresh.write_text("d\nc\nd\n")
p=start(["mcp-workspace",str(project),"read"]);init(p)
for i in range(4):
    for task,expected in (("sort-unique-lines","c\nd\n"),("count-text",None)):
        before=time.monotonic()
        b=call(p,21,"task",{"task":task,"path":fresh.name,"sha256":sha("d\nc\nd\n")})
        check(b["returncode"]==0 and (b["stdout"]==expected if expected else b["counts"]=={"newline_count":3,"word_count":3,"bytes":6}),"actual ARM GNU result")
        print("SHIO_FIXED_TIMING",i,task,round((time.monotonic()-before)*1000),flush=True)
stop(p)
fresh.unlink()
p=start(["mcp"]);init(p);tools=request(p,2,"tools/list",{})["result"]["tools"]
check(not any(x["name"].startswith("shio_workspace_") for x in tools),"unexpected default grant");stop(p)
p=start(["mcp-workspace",str(project),"read"]);init(p)
call(p,3,"create",{"path":"no.txt","text":"no"},False);check(not (project/"no.txt").exists(),"read wrote");stop(p)
p=start(["mcp-workspace",str(project),"create","--watch"]);init(p)
call(p,4,"watch",{"verb":"start"}); first=watch(p,0)
src="pear\napple green\npear\n";sorted_text="apple green\npear\n"
a=call(p,5,"create",{"path":"source.tsv","text":src})
check(a["sha256"]==sha(src) and (project/"source.tsv").read_text()==src,"create readback")
b=call(p,6,"task",{"task":"sort-unique-lines","path":"source.tsv","sha256":a["sha256"],"output_path":"unique.tsv"})
check(b["returncode"]==0 and b["output"]["sha256"]==sha(sorted_text) and (project/"unique.tsv").read_text()==sorted_text,"ARM GNU sort")
counts=call(p,7,"task",{"task":"count-text","path":"source.tsv","sha256":a["sha256"]})
check(counts["returncode"]==0 and counts["counts"]=={"newline_count":3,"word_count":4,"bytes":len(src)},"ARM GNU wc")
call(p,8,"create",{"path":"source.tsv","text":"overwrite"},False)
call(p,9,"create",{"path":"../escape.txt","text":"escape"},False)
check(not (project.parent/"escape.txt").exists() and (project/"source.tsv").read_text()==src,"boundary failed")
second=watch(p,2)
check(first["run_id"]==second["run_id"] and first["metadata_revision"]!=second["metadata_revision"],"watcher stale")
check(call(p,10,"watch",{"verb":"stop"})["state"]=="stopped","watch stop")
stop(p)
print("SHIO_LAYER_PROBE="+json.dumps({"architecture":platform.machine(),"uid":os.getuid(),"caps":0,"default_grant":False,"retained_denial":True,"sort":sorted_text,"counts":counts["counts"],"files_seen":second["files_observed"],"watcher_revision_changed":True,"read_denied_write":True,"overwrite_denied":True,"path_escape_denied":True},sort_keys=True,ensure_ascii=True),flush=True)
