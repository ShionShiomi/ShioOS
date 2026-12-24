# M41 — YLP-W00 单系统原生 ShioOS 安装候选

真实 M33 板级 Linux 7.4 + 新的永久根文件系统 init_boot + 完整 M28 NixOS / Denial / AI 动作接口。与 M38 的纯 RAM、M35 的只读 RAM overlay 不同，M41 拟以独占 userdata 的 ext4 持久根盘启动，安装会丢失 Android 用户数据。用户已选择单系统且报告全分区备份；不等于恢复通路已验证。

**三件套、不是已在荣耀验证的刷机包。** 不包含 OEM 固件或原厂分区备份；保留 vendor_boot、dtbo、super、metadata、recovery、vbmeta 和其余固件的原有内容。不开启签名/验证绕过，不执行擦除、分区重建或刷写。若 bootloader 拒绝未签名镜像、物理 UFS 未初始化、保留的 vendor ramdisk 与该内核不兼容或启动参数没有正确交接，真机仍无法启动。现有 Dioxamine USB 批量传输故障未解决。不要把候选误认为已可安全直接刷入。

## 组件
- boot.img：Android v4 kernel-only 布局，M33 exact kernel，自有启动标记与禁用 GPT/fstab 自动挂载参数。
- init_boot.img：Android v4 generic ramdisk，新的永久根入口。只认 GPT PARTNAME=userdata、唯一设备、实际 484997857280 B 和 M28 ext4 UUID、代次文件。先只读核验，再挂载该唯一的根文件系统为读写；不格式化，也不自动扩大文件系统。
- userdata.img：Android sparse v1.0，完整展开等于原始 M28 的 2,677,014,528 B ext4，而非普通 Android 文件。仅 RAW / 明示零 FILL；独立解码回读 SHA-256 与原盘完全一致。仅初始约 2.49 GiB，后续可在正常 Linux 启动且有恢复条件后扩大 ext4。它不是整个 UFS 磁盘的 GPT 镜像。
- 任何位置都不能用普通单次下载大小限制代替正确的 sparse 拆分支持。若 manifest 的 within_single_usb_download=false，手机端工具不能简单一次发送此镜像；必须有支持该设备的可靠完整安装传输路径。不能把它任意分割后连续写入。

## 复现
```
python3 build.py --m38 owner-M38.zip --root owner-M28.ext4 --busybox verified-arm64-busybox --debugfs debugfs --out new-output
```
Python3、liblz4、debugfs。使用已锁定 M33/M38/M28、BusyBox。只生成主机文件，不接触任何设备。AOSP 公开格式：[boot v4](https://source.android.com/docs/core/architecture/bootloader/boot-image-header)、[sparse v1](https://android.googlesource.com/platform/system/core/+/refs/heads/main/libsparse/sparse_format.h)。构建时仅检查输出结构、容量、解码数据完整性，不做新 VM 或真机测试。

新代码 MIT；原 Linux/AOSP/Debian/Nix 包的许可不变。私有镜像含 BusyBox [对应源](https://sources.debian.org/src/busybox/1%3A1.37.0-6/) 与 [glibc 对应源](https://sources.debian.org/src/glibc/2.41-12%2Bdeb13u4/)，M28 原始依赖许可见原私有发布。不得将私有完整镜像公开分发。
