# 从公开资料复现

## 只测 AI 的本地动作
运行仓库首页的普通用户测试即可；不依赖已有平板、不要求桌面、不需 NixOS 作为宿主。Nix 的原生入口只构建小型动作软件包，可在合适的普通 Linux 环境里测真实安装布局。它不下发、安装或持久运行一个推理模型。

## 恢复含板级工程的完整目录
这个仓库直接收录项目实现、构建和测试程序，而非供应商源码/历史数据的拷贝。上游原始板级端另作固定依赖；下面的组装工具不联网，不改原仓库，不初始化 Git，不执行生成的脚本。需要 Linux、Python 3 和 Git；目标必须是不存在的目录，位于输入和任何 Git checkout 之外。
```sh
# 已有包含 c6bf51e 全部原始 Git 对象的普通完整 clone 时可跳过这行。
git clone https://github.com/ShionShiomi/honor-ylp-linux.git /path/to/original
work=$(mktemp -d)
python3 -IB tools/materialize.py --base /path/to/original --edition m19 --out "$work/m19"
python3 -IB tools/materialize.py --base /path/to/original --edition current --out "$work/current"
```
工具只读取固定提交的 Git 对象，忽略原 checkout 的未提交文件，验证原树及最终树，成功才生成目标。 `m19` 是已验收 M19 的精确源码树；`current` 是可选动作和公开版保护都已合入的完整源码树，不是已交付的 M19 二进制。组装目录里的 `.github` 只重建原始版本资料；组装操作或本公开仓库都不会运行那些工作流。

**回归：**
```sh
python3 -IB tools/test_materialize.py
sh "$work/current/nixos/shioos/tests/run.sh"
python3 -IB "$work/current/nixos/shioos/actions/tests/run.py"
```

**构建 ARM64 stage 2：** 需固定 Nixpkgs、可构建 ARM64 的 Nix builder，以及 Denial/Flutter 发行输入；可从固定上游发行下载，或通过既有参数提供哈希匹配的本地缓存。
```sh
nix-build "$work/m19/nixos" -A rootfs --no-out-link \
  --arg shioMcp true --arg shioYlpReadiness true --arg shioDenial true
```
**这一条不带板级数据**。若要选 B 用户空间，必须另提供满足 [M16 模块契约](../nixos/shioos/board-integration/m16-module-contract.json) 的公开构建目录（含 `lib/modules/7.4.0-ylp-preview` 的 36 个模块及匹配索引），在同一命令额外设置 `--arg shioM16ModuleData /absolute/path/to/module-data-root`。 [板级配对工具](../nixos/shioos/board-integration/) 和 [M19 验证/持久构建工具](../nixos/shioos/tests/m19/) 在源码中；本仓库不含模块二进制、板级设备树二进制、内核、固件、EFI 安装、boot/分区或校准材料。不要把通用虚拟机用户空间当作平板安装盘。

要在 *下一次* current 构建中启用动作，使用 `shioMcp=true` 的同时再提供 `--arg shioActions true --arg shioActionUid <现有普通用户数字UID>`。默认仍保留原观察接口；开启此参数不会给现有 M19 根盘添加内容。公开版不接受外部命令行、任意路径或未经核实的用户单元启动/停止。

**可选历史 M19 EFI 回放修正：** [m19-efi-replay.patch](../reproduction/m19-efi-replay.patch) 只扩充通用来宾测试日志的精确允许格式，让离线测试能识别 EFI 附加的标准 initrd 路径。它是独立于 M19 产品树的测试改动，不改变内核、系统盘或硬件支持。在新的 M19 测试目录（而不是原 checkout）用 `git apply --no-index --check /absolute/path/to/reproduction/m19-efi-replay.patch` 验证，随后可 `git apply --no-index` 同一路径。测试时未携带原始日志、设备数据或截图。

## 版本判读
历史 B 根盘与后来从同一 Nix 代次恢复出的 ext4 文件不是同一字节流。`docs/versions.json` 列出两个 SHA-256：恢复件的 Nix 系统内容 NAR 摘要与历史代次一致，但**不能**把原盘的 EFI/桌面运行记录直接当作新 ext4 的运行记录。真实显示、触控、启动和恢复路径不在本源码验收范围。
