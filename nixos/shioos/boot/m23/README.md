# ShioOS M23 · vendor boot v4 离线格式对照（不是启动或刷机包）

本轮在普通开发机上仅验证通用文件格式。该样本不是厂商原始文件或设备部署候选，不包含厂商私有固件、驱动校准、签名、授权材料或可用设备物理地址。没有使用设备、模拟启动、修改设备、测试屏幕，不能据此判断真实启动是否成功。

本源码候选目录不包含任何二进制。历史离线研究生成过一种 `samples/vendor-companion.v4.fixture` 文件。其 SHA256=`f1a74913be59b00c7ab0963978f5a1d3a81c77906211c1fc7e399694199d720b`，131072 字节，以 `VNDRBOOT` 为通用格式魔数。公开 Linux 基础 DTB 118518 字节、1 个仅含只读文字标记的 512 字节 inert newc CPIO，后者没有 init 或任何可执行程序。AOSP v4 页长 4096、头长 2128、表项 108、条目 1；没有 bootconfig，没有 vendor 命令行、产品名称。地址字段和 board_id 的零值只是未指定格式占位，不表示任何设备可用兼容性或实际位置。

M22 三种样本、公开 Image 与独立最小 CPIO 已单独核查；本包不重复携带这些字节。既有样本仅按各自固定哈希作为通用格式对照。真实板次、完整厂商组合 DT、早期配套固件、物理内存映射、受支持的交接与恢复仍未验证。

## 固定公开来源与许可证

- [AOSP Android 16 r4](https://android.googlesource.com/platform/system/tools/mkbootimg/+/refs/tags/android-16.0.0_r4)，精确提交 `954bc3ead5e679005fddf3484d247f2557b3c2c9`；[头部格式文档](https://source.android.com/docs/core/architecture/bootloader/boot-image-header)；[AOSP Apache-2.0](https://www.apache.org/licenses/LICENSE-2.0)。直接引用固定官方文件，不复制其完整源仓库。
- [社区公开板级源码](https://github.com/ydog0654/honor-ylp-linux/tree/911e9d3f1aacd0346c3b9f434fb3d64266c3364e)、[Linux v7.4 精确源码](https://github.com/torvalds/linux/tree/87b69755cfd30f028f8f8822a7f1ea88036f7d88)、[板级按目录许可](https://github.com/ydog0654/honor-ylp-linux/blob/911e9d3f1aacd0346c3b9f434fb3d64266c3364e/LICENSE.md)、[Linux COPYING](https://github.com/torvalds/linux/blob/87b69755cfd30f028f8f8822a7f1ea88036f7d88/COPYING)。公开基础 DTB 不等同真实组合 DT，未包含板级补丁、专有固件。
- [社区板级锁定 U-Boot](https://github.com/u-boot/u-boot/tree/e82ab63cb18f9abefde245ac9757e112749dcabf)、[其 COPY­ING](https://github.com/u-boot/u-boot/blob/e82ab63cb18f9abefde245ac9757e112749dcabf/COPYING)。局部宿主检验不能代替完整真实设备启动。上游许可保留，不追加任何其他文件许可。

先在普通开发机执行 `sha256sum -c SHA256SUMS`，仅确认包内文件未变动。

## 四项实际验收

1. `python3 -IB tools/check-sample.py`：在研究者已有固定样本时只读核对其内容、独立 CPIO 标记和公开 DTB 摘要，全部逐项对比既有实测 JSON，不提取文件；没有样本就不能运行该步骤。
2. AOSP 固定官方 pack/unpack 真实往返结果与重复构建完全一致。19 项字节错误/实际构建拒绝反例通过。
3. 在普通主机用 GCC 编译固定 U-Boot 公开源码的若干原样函数，配对真实 selected parser `android_image_get_data` 成功：combined 的 vendor 512 + generic 2048 = 2560 字节，共一个原有 generic init；split-kernel 只含 512 字节 vendor marker，没有 generic。DTB 字节与公开输入匹配，文件偏移 8192。此测试只在受控宿主内存比对，不保存合并数据；**在本项双配对试验中，单独的 split-ramdisk 样本未传给两参数接口，未合并或完成真实 split boot chain。** 两个 bootconfig 写入辅助函数为不可执行的中止桩且未触发。缺 vendor 或错误 magic 的两个真实反例均拒绝；仅改变 payload 可被头部解析器接受但独立固定哈希拒绝。解析成功不证明设备接收、授权或安全启动。

详细测试报告见 `evidence/`；以下是历史实测证据，不是本目录的重新运行结果。完整复验仍需外部固定公开源码、准确固定样本与前一轮实际输入，见 `开发机复验.md`。

4. 追加独立宿主 readback：使用同一真实固定解析及复制函数，显式选取 split-ramdisk header 作为两参数入口的第一个参数。它包含 generic 2048、vendor 512、kernel 0；和先前 combined 路径实际宿主缓冲区的 2560 字节逐字节一致，均只有一个 generic init。该证明不表示三文件被自动接收，不表示任何真实板级 selector、配置、授权、启动链或物理映射得到验证。没有导出合并缓冲。历史证据 `evidence/split-readback.json`。
