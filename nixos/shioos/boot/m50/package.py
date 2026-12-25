#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
import argparse,hashlib,json,pathlib,zipfile
from pathlib import Path
def sha(p):
 with p.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()
def main():
 p=argparse.ArgumentParser();p.add_argument("release",type=Path);p.add_argument("userdata",type=Path);a=p.parse_args()
 r=a.release;u=json.loads((r/"userdata-manifest.json").read_text())
 assert sha(a.userdata)==u["sha256"] and a.userdata.stat().st_size==u["sparse_bytes"]
 paths={"boot.img":r/"boot.img","recovery_a.img":r/"recovery_a.img","userdata.img":a.userdata,"kernel.config":r/"kernel.config",
        "kernel-manifest.json":r/"kernel-manifest.json","recovery-manifest.json":r/"recovery-manifest.json",
        "userdata-manifest.json":r/"userdata-manifest.json","upstream-kernel-files.sha256":r/"upstream-kernel-files.sha256","BUSYBOX-COPYRIGHT":r/"BUSYBOX-COPYRIGHT"}
 report={"milestone":"M50","device":"HONOR YLP-W00 VB","upstream":"d66189d61f3025127b9cd5477b6e8d60dcfbd093","layout":{"boot.img":"boot_a","recovery_a.img":"recovery_a","userdata.img":"userdata"},
 "physical_boot_verified":False,"device_written":False,"private_dev19_loader":False,"private_firmware_included":False,"droidloom_included":False,
 "files":{n:{"bytes":f.stat().st_size,"sha256":sha(f)} for n,f in paths.items()}}
 (r/"manifest.json").write_text(json.dumps(report,indent=2,sort_keys=True)+"\n")
 paths["manifest.json"]=r/"manifest.json"
 (r/"README.txt").write_text("""ShioOS M50 — YLP-W00 VB 单系统完整安装候选
按上游 2026-12-25 公开三分区启动布局：
boot.img：Android v4 ARMd + 公共端口派生 U-Boot，目标 boot_a。
recovery_a.img：64 MiB ext4 四件套，目标 recovery_a。新 7.4 内核、板 DTB、
gzip initramfs（含同版模块）和 cmdline；对应 U-Boot 选择记录全部重新绑定。
userdata.img：Android sparse 传输格式，展开为 YLP-ROOTFS ext4，含 Denial、
AI actions 和本次真实内核模块。并非 Android super。会覆盖 Android 用户数据。
单个 sparse 成员大于设备 768 MiB 下载上限，必须由支持 AOSP sparse 重分段的
客户端完整传输，不能直接按字节切片。
公开 U-Boot 不是作者的私有 DEV19；公开基础设备树保留继承帧缓冲，
缺少作者日用原生显示/无线/音频私有固件与配置，Droidloom 未集成。
仅完成离线构建、内容/文件系统/绑定校验，没有真机启动或刷写验证。
因设备此前刷回原厂仍进 fastboot，不要在没有可验证恢复路径且数据传输不稳定时继续刷写。
保留 ABL、EFISP、Gunyah、GPT、boot_b、recovery_b 和其他分区；不改变安全策略。
""",encoding="utf-8")
 paths["README.txt"]=r/"README.txt"
 sums=r/"SHA256SUMS";sums.write_text("".join(sha(f)+"  "+n+"\n" for n,f in sorted(paths.items())))
 paths["SHA256SUMS"]=sums
 result=r/"ShioOS-M50-YLP-W00-COMPLETE-INSTALL-CANDIDATE.zip"
 with zipfile.ZipFile(result,"x",compression=zipfile.ZIP_DEFLATED,compresslevel=6,allowZip64=True) as z:
  for n,f in paths.items():z.write(f,n)
 with zipfile.ZipFile(result) as z:
  assert set(z.namelist())==set(paths)
  for n,f in paths.items():
   assert z.getinfo(n).file_size==f.stat().st_size
   with z.open(n) as s:assert hashlib.file_digest(s,"sha256").hexdigest()==sha(f),n
 print("PACKAGE",result,result.stat().st_size,sha(result))
if __name__=="__main__":main()
