# M19 根盘内的 M21 工作区接口（ARM64 stage 2）

这是完整的、可单独保存的 **ext4 根文件系统**。原有 M19 NixOS 代次、Denial、原只读 MCP 和板级只读模块数据保持不变。这里新增实际的 M21 固定 UID 1000 本地动作软件包、它的 Nix 路径注册与 GC 根、稳定入口和自愿启用的配置示例。没有修改分区表、引导器、设备树或恢复路径，也没有新增自启动服务、账号、密钥、网络入口或全权 shell。**不是 YLP-W00 的 boot.img，不可刷入或在 Dioxamine 的「启动镜像」里选择。**

## 让已授权的本地客户端使用

在根盘运行的 Linux 系统内，用 UID 1000 的普通本地账户创建一个自己拥有的私有空目录，例如 `mkdir -m700 "$HOME/ShioWorkspace"`。将 `/opt/shioos/workspace-example.json` 复制到本地 MCP 客户端配置，并把 `/home/OWNER/ShioWorkspace` 换成该目录的真实绝对路径；不要传整个 home。入口是 `/opt/shioos/bin/shioctl-actions`。示例默认不启监视器；要只读，把 `create` 改成 `read`。不要用 root 运行。这个测试盘不配发可登录密码，也不替使用者创建登录账户。

## 重建

在能执行 Nix 的普通 Linux 主机上运行。输入为同一所有人已有的私有 M19 测试交付 `ShioOS-M19-ARM64-QEMU-stage2-B-rebuild-2625a838e814.ext4.zst`、ShioOS 固定源码提交 `dd0242336f3aab7bb55e50f047f8651656a237ab` 以及其 `native.nix` 锁定的 Nixpkgs `c555305170f8bdcc9d420912c04cdf3d6d61d08c`。本次试验用 Nix 2.24.11、e2fsprogs 1.47.4。宿主需要 Python 3.11+、zstd、debugfs、e2fsck、nix-store；不需要挂载 loop 设备或 sudo。请给临时目录和输出预留至少 3 GB。

```sh
# 在 ShioOS 固定公开提交的源码树中，使用锁定的 Nixpkgs。
pkg=$(nix-build --no-out-link nixos/shioos/actions/native.nix \
  --argstr system aarch64-linux --arg ownerUid 1000)
test "$pkg" = /nix/store/g8328fclyk901l32mmgay6nanap02d99-shioctl-actions-0.2.0
# 下面脚本位于本说明同目录。务必给新输出名，不要传设备节点。
python3 -IB build.py --base-zst /path/to/M19.ext4.zst --output /path/to/shio-stage2.ext4
zstd -T2 -7 -c /path/to/shio-stage2.ext4 > /path/to/shio-stage2.ext4.zst
```

使用已经有的相同 Nixpkgs 源码可在上面 nix-build 加 `--arg nixpkgs /path/to/pin`。构建会校验实际 ARM64 软件包的 NAR 内容，核实 81 个运行路径中所需的另外 80 个已在基盘注册，拒绝修改任何旧 store 对象。构建后逐文件验证新增包和文件模式、读回配置和注册内容，并做只读完整 ext4 检查。这里是基盘加独立软件包，不并入原 NixOS generation 的 `systemPackages`；无需更换原默认 MCP 配置。生成结果仅保存在新文件，不会覆盖输入。若基盘/软件版本校验失败，不能跳过检查。

## 来宾验证（不是平板测试）

```sh
python3 -IB verify_vm.py --root /path/to/shio-stage2.ext4 \
  --kernel /path/to/official-6.18.68-Image --initrd /path/to/official-matching-initrd
```

测试使用上游通用 ARM64 NixOS 安装介质所带的标准内核和 initrd（固定 SHA），QEMU 4 核 TCG / 2304 MiB，无网络、无显示，根盘只挂到快照。用例通过另一个只读小卷送入，不是根盘产品内容。测试要求真正切换根盘、普通 UID 且能力集为零、调用盘上入口、写入后从文件系统读回、GNU 命令真实执行及监视器看到同一项目的变化，不以日志里「启动成功」代替这些结果。它不验证 Denial 画面、平板设备驱动、真实模型调用或物理启动。公开工程源码沿用仓库的逐文件许可；大镜像只作同一所有人的私有测试交付，不另作公开分发。

## 本次实测结论：读写成功，完整验收尚未通过

本盘已从通用 ARM64 内核和原配 initrd 切换到 M19 NixOS stage 2，使用只读快照。普通 UID 1000、零能力集的 M21 入口完成 MCP 握手及工具清单；默认不开放工作区，read 授权实际拒绝写入，create 授权在用户 home 下创建文件，调用方从磁盘读回并核对 SHA。监视器已经启动并报告该项目的初始空快照。

下一笔 `sort-unique-lines` 调用返回 `spawn_failed`，因此本次**完整验收为失败**。没有证据把原因限定为某个资源限额或超时。后续 GNU wc、监视器变化及显式停止未在本次运行到；不能把此前宿主/单包测试代替这里的结果。上面的 `verify_vm.py` 保留完整通过要求，不能因已有部分成功就返回 0。已去除身份信息的具体结果在 `evidence.json`。未在此盘重试桌面显示；无网络虚拟机中原系统防火墙单元报告内核不支持 nft。没有触碰平板，也不声称本盘能启动平板。
