#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-only
# Check the effective YLP ARM64 profile for the standard EROFS image and native DRM.
set -euo pipefail
required=(
    ARM64_4K_PAGES ANDROID_BINDER_IPC_RUST MEMFD_CREATE
    NAMESPACES USER_NS PID_NS IPC_NS UTS_NS NET_NS CGROUPS MEMCG CGROUP_PIDS
    SECCOMP SECCOMP_FILTER PROC_FS SYSFS TMPFS UNIX98_PTYS
    BLK_DEV_LOOP EXT4_FS EROFS_FS EROFS_FS_ZIP FUSE_FS
    VETH NF_TABLES NF_TABLES_INET NF_TABLES_IPV4 NF_CONNTRACK NFT_CT
    NF_NAT NFT_NAT NFT_MASQ NF_NAT_MASQUERADE
    DRM_MSM DMA_SHARED_BUFFER SYNC_FILE DMABUF_HEAPS DMABUF_HEAPS_SYSTEM
)
for symbol in "${required[@]}"; do
    grep -Fxq "CONFIG_$symbol=y" "$1" || {
        echo "Droidloom profile requires CONFIG_$symbol=y" >&2
        exit 1
    }
done
