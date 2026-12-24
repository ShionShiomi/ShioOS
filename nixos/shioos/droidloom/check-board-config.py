#!/usr/bin/env python3
"""Check actual final board kernel .config, not a loose fragment."""
import argparse,json,re,hashlib
from pathlib import Path
p=argparse.ArgumentParser()
p.add_argument("config",type=Path)
args=p.parse_args()
data=args.config.read_bytes()
c={}
for line in data.decode().splitlines():
    if m:=re.fullmatch(r"CONFIG_([A-Z0-9_]+)=(.*)",line):c[m.group(1)]=m.group(2)
    elif m:=re.fullmatch(r"# CONFIG_([A-Z0-9_]+) is not set",line):c[m.group(1)]="n"
required=["RUST","ANDROID_BINDER_IPC_RUST","BLK_DEV","BLK_DEV_LOOP","EROFS_FS","EROFS_FS_ZIP","MEMCG","BLK_CGROUP","CGROUP_PIDS","USER_NS","PID_NS","IPC_NS","UTS_NS","NET_NS","SECCOMP_FILTER","VETH","NF_TABLES","DMA_SHARED_BUFFER","SYNC_FILE","DRM_MSM","EXT4_FS"]
recommended=["DMABUF_HEAPS","DMABUF_HEAPS_SYSTEM","PSI"]
vals={f"CONFIG_{k}":c.get(k,"not-present") for k in required+recommended+["ANDROID_BINDER_DEVICES","RUSTC_VERSION","HAVE_RUST"]}
missing=[k for k in required if c.get(k) not in ("y","m")]
out={"config_sha256":hashlib.sha256(data).hexdigest(),"required_config_missing":missing,"recommended_missing":[k for k in recommended if c.get(k) not in ("y","m")],"symbols":vals,"compile_time_config_only":True}
print(json.dumps(out,indent=2))
raise SystemExit(2 if missing else 0)
