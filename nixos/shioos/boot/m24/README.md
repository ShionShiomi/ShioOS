# ShioOS M24 · 真实板级交叉编译 ELF 研究（非刷机包）

这次实际使用社区公开 YLP-W00 源码的原版 Nix shell、准备/测试/编译入口，成功链接真实 AArch64 U-Boot ELF，不是宿主模拟解析器。已验证公开补丁重放的69个摘要、公开 host fs_devread 对照测试，解析配置与公开参考 SHA 完全相等；官方 Nix 正式交叉工具链 GCC16.2.0 musl / Binutils2.46 / LLVM21.1.8；未使用备用 Debian 工具链。完整交叉构建实际运行一次，重复 debug-strip 产物逐字节一致。

本纯文本源码候选不包含 ELF 或任何其他二进制。历史研究曾得到一份经公开编译所得、已 debug-stripped 的实验 ELF（非部署候选）。原 ELF 4,803,456 字节，SHA826639767dbc4b08120e8a415e0d10a13e6c487823b74bf2bad5b140285dd99f；历史剥离副本 1,095,280 字节，SHA c54bc26f86771e0bb378ba590795be03031582b812e39c45247a288b4c78aa66。七个调试节去除；AArch64 ELF64 little-endian ET_DYN，入口和 flags 未变，9个分配节数据和唯一 549,528 字节 PT_LOAD 直接字节相同且头字段相同。剥离用固定官方 shell 的 `llvm-strip --strip-debug`。没有把原文件调试路径暴露出来，也未提供任何 `.bin`、完整固件、板级控制树、硬件卷或设备安装/授权材料。

**重要新限制**：即使公开 Kconfig 启用了通用 Android boot 解析器，其相关对象实际未被最终原始 ELF 链接保留，实际通用解析函数数量为0。所以 M23 的格式解析成功不能推断本 ELF 会加载 M22/M23 样本。配置 OF_BOARD/OF_SEPARATE、DEFAULT_DEVICE_TREE 空、OF_EMBED 不启用；该 ELF 目标没有实际生成 DTB，也没有匹配厂商控制树。GNU readelf 的 `.hash` section-link 元数据提示原 ELF 与剥离后均存在，不是剥离引入；未声称通用 Linux 用户空间 ABI、代码硬化或真实设备运行验证。上游裸机定制 ELF，不执行、不作为任何设备刷机产物。

## 普通开发机，只读校验

解压后 `sha256sum -c SHA256SUMS` 确认文件完整。已有经固定公开源码重建的精确研究副本时，`tools/check-delivered-elf.py` 可用一个本地文件参数直接检验固定副本、ELF类型、唯一 PT_LOAD 摘要和长度、9个分配节及无调试节，不运行目标。详细来源及许可在 `source/来源与许可.md`，实际记录在 `evidence/`，包括独立板级 linker/map/config审计、交叉构建结果和实际 strip 关系。另一个 `tools/verify_elf_copy.py` 需持有原始本轮公开构建产物与固定副本才可复验二者一致：缺原 ELF 就不能重新证明关系，只可检查现有副本的锁定摘要。

本轮没有运行 ELF、虚拟机及平板；厂商控制树、选择数据、固件、设备支持的交接、完整恢复仍未验证。不产生刷入、启动画面、物理地址或真机兼容性结论。
