# ShioOS M22 · AOSP v4 离线格式研究（源代码候选）

本目录只包含固定公开输入的离线研究工具、源代码和五项格式校验摘要。没有任何镜像、设备备份、固件、签名材料、厂商数据或二进制。任何生成的 `.fixture` 文件仅供普通开发机上的格式分析，不是可引导或部署的设备镜像。工具不访问设备，不作签名、设备授权或部署检查。

## 固定公开依赖

- [AOSP Android 16 r4](https://android.googlesource.com/platform/system/tools/mkbootimg/+/refs/tags/android-16.0.0_r4)，精确提交 `954bc3ead5e679005fddf3484d247f2557b3c2c9`，[官方头格式](https://source.android.com/docs/core/architecture/bootloader/boot-image-header)。工具自行核验四个文件的 Git blob 和 SHA256；不复制上游仓库。
- [社区公开板级源码及集成说明](https://github.com/ydog0654/honor-ylp-linux/tree/911e9d3f1aacd0346c3b9f434fb3d64266c3364e)，[Linux v7.4 精确源码](https://github.com/torvalds/linux/tree/87b69755cfd30f028f8f8822a7f1ea88036f7d88)，[板级各目录原始许可](https://github.com/ydog0654/honor-ylp-linux/blob/911e9d3f1aacd0346c3b9f434fb3d64266c3364e/LICENSE.md)。源依赖由研究者合法取得；这里不分发板级代码、配置或补丁。
- [U-Boot e82ab63cb18f9abefde245ac9757e112749dcabf](https://github.com/u-boot/u-boot/tree/e82ab63cb18f9abefde245ac9757e112749dcabf)；主机局部解析对照只使用准确固定的两份上游源文件，不复制它们。无 vendor 配套时三个样本均被选定函数拒绝；这并不是启动测试。

## 原始输入与证据

`tools/` 为固定输入格式构建/只读检查/反例测试脚本。`source/initramfs/` 是原始独立最小实验源码，不包含任何设备初始化。`evidence/` 含官方格式往返、独立校验、4 项输入拒绝、15 项对照、局部宿主解析的历史实测记录；证据不能替代当前执行。固定输入哈希与大小由脚本及 evidence 报告记录。原始输入和样本均未随本目录提供，完整复验需要研究者已持有经哈希核对的公开源码构建输入及固定样本；未持有时不能声称端到端复验完成。可用 `sha256sum -c SHA256SUMS` 对本目录文本文件核验完整性。Python 3 源码可以使用 AST 作纯语法核查。

## 许可边界

现有源文件的 SPDX 声明原样保留；无声明的文件不在此追加授权。上游源码及其版权依各自文件声明与 [AOSP Apache-2.0](https://www.apache.org/licenses/LICENSE-2.0)、[Linux COPYING](https://github.com/torvalds/linux/blob/87b69755cfd30f028f8f8822a7f1ea88036f7d88/COPYING)、[U-Boot COPYING](https://github.com/u-boot/u-boot/blob/e82ab63cb18f9abefde245ac9757e112749dcabf/COPYING) 为准。此说明不授予第三方源代码或其他文件新的许可，也不声称整个目录具备统一授权。
