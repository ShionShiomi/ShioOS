#!/usr/bin/env python3
"""Actual ARM64 Kbuild object tests; never execute a bootloader or a board image."""
import json,pathlib,runpy,struct,subprocess,sys,zipfile
if len(sys.argv)!=4:raise SystemExit("usage: test-arm64.py QEMU_ADAPTER_EXECUTABLE OWNER_BACKUP_ZIP PUBLIC_DTB")
p=pathlib.Path(__file__).parent;m=runpy.run_path(str(p/"test-stock.py"));board=m["readp"](sys.argv[3])
with zipfile.ZipFile(sys.argv[2]) as z:trees,_=m["dtbs"](z)
out=[]
for tree in trees+[board,b"not a tree",board[:30]]:
    r=subprocess.run(["qemu-aarch64",str(pathlib.Path(sys.argv[1]).resolve())],input=struct.pack("<II",len(tree),len(board))+tree+board,capture_output=True,check=True,timeout=15)
    code=struct.unpack("<i",r.stdout)[0];assert code<0;out.append(code)
assert len(trees)==8
print(json.dumps({"scope":"unmodified AArch64 Kbuild composer and libfdt objects, user-mode memory only","stock_base_results":out[:8],"public_base_and_malformed_results":out[8:],"results_all_rejected":True},indent=2))
