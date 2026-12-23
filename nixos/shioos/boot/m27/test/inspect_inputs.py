#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Read regular files only; verify pinned kernel, config and NixOS stage-2 evidence."""
import argparse,hashlib,json,os,struct,subprocess,uuid
from pathlib import Path
ROOT_SHA="bd109962c9414b141e9cbf3739cd73aaf01fe752e5653c771d2079ee156a023b"
TOP="/nix/store/03g549wxqi07rd96r4xv4gy2qd2m342j-nixos-system-ylp-w00-27.05pre-git"
CONFIG="BLK_DEV_INITRD RD_GZIP BINFMT_ELF BINFMT_SCRIPT DEVTMPFS SYSFS PROC_FS TMPFS BLOCK EFI_PARTITION SCSI BLK_DEV_SD SCSI_UFSHCD SCSI_UFSHCD_PLATFORM SCSI_UFS_QCOM PHY_QCOM_QMP_UFS QCOM_COMMAND_DB QCOM_RPMH QCOM_CLK_RPMH REGULATOR_QCOM_RPMH INTERCONNECT_QCOM_KAANAPALI EXT4_FS OVERLAY_FS".split()
def chk(ok,msg):
    if not ok:raise ValueError(msg)
def sha(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def main():
    a=argparse.ArgumentParser();a.add_argument("Image",type=Path);a.add_argument("kernel_config",type=Path);a.add_argument("root_ext4",type=Path);a.add_argument("--debugfs",default="debugfs");v=a.parse_args()
    for p in (v.Image,v.kernel_config,v.root_ext4):chk(p.is_file() and not p.is_symlink(),"regular file only")
    chk(sha(v.Image)=="908c7685cd500997293eb199104ae9091a9ec19c3a0a2523ff7f82b7da638bcc","wrong YLP 7.4 Image")
    chk(sha(v.kernel_config)=="fed5e82ec33e7a823e5ff982d082a87bc2c1eea9d07dc7b4785c471db9034914","wrong board kernel config")
    cfg=v.kernel_config.read_text().splitlines()
    chk(all("CONFIG_"+k+"=y" in cfg for k in CONFIG),"required feature not built in")
    chk(v.root_ext4.stat().st_size==2677014528 and sha(v.root_ext4)==ROOT_SHA,"wrong M26")
    with v.root_ext4.open("rb") as f:f.seek(1024);sb=f.read(2048)
    uid=str(uuid.UUID(bytes=sb[104:120]));label=sb[120:136].split(b'\0')[0].decode()
    chk(sb[56:58]==b'\x53\xef' and uid=="44444444-4444-4444-8888-888888888888" and label=="YLP-ROOTFS","wrong root geometry")
    def read(p):
        return subprocess.run([v.debugfs,"-R","cat "+p,str(v.root_ext4)],check=True,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL).stdout
    init=read(TOP+"/init");ws=read("/opt/shioos/workspace-example.json")
    chk(hashlib.sha256(init).hexdigest()=="fef51411cbafd8256be6cc0cd4e759c90755627653bd7a324bad4c09167d3366","wrong stage2 init")
    chk(hashlib.sha256(ws).hexdigest()=="c4ff68063483d1943426eeb6bfb3b24d6f3d88ed1c7d3263dda06ff7d59d7c3e","wrong workspace identity")
    fstab=[l for l in read("/nix/store/5zgfb4xbbj6b9frl9ih6l60530qb7lyh-etc-fstab").decode().splitlines() if l.strip() and not l.strip().startswith("#")]
    chk(len(fstab)==1 and fstab[0].split()==["/dev/disk/by-label/YLP-ROOTFS","/","ext4","x-initrd.mount","0","1"],"unexpected generated mount/swap record")
    print(json.dumps({"board_config_sha256":sha(v.kernel_config),"board_image_sha256":sha(v.Image),"built_in":CONFIG,"root_uuid":uid,"root_label":label,"root_raw_sha256":ROOT_SHA,"stage2_init_bytes":len(init),"init_sha256":hashlib.sha256(init).hexdigest(),"m21_marker_sha256":hashlib.sha256(ws).hexdigest(),"generated_fstab_records":fstab,"other_disks_or_swap_in_fstab":False,"board_validated":False},indent=2))
if __name__=="__main__":main()
