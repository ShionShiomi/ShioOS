# ShioOS M12｜实机前置检查（只读，不是安装器）

**这个工具不需要 root，也不负责连接设备或改变启动模式。** 它把屏幕/对端的现场观察、Android 的自报值、外部配套的来源和适用范围分开。完成采集并不等于可以刷机。

## 先离线用，不需要平板

在本目录运行（Python 3.9+，只用标准库；Windows 可将 `python3` 换成 `py -3`）：

```sh
python3 -IB preflight.py --notes examples/notes-template.json
python3 -IB preflight.py --contract
```

第一条用空模板显示缺项。可传入自己的脱敏设置页手工记录。`--contract` 显示固定公开产物摘要、六类配套各自的认可来源和验收条件。默认输出中文；`--json` 输出机器可读结果。评估退出码 **3 = HOLD**（正常生成报告，**不能据此刷机**）；**2 = 输入无效**；仅显示合同/帮助时为 0。输出到屏幕，不创建文件，不打开资料索引提到的内容，不联网。原始日志、设备列表、图片、固件不是输入。“未验证”不等于“不支持”。

## 可选：已有平板的普通 Android shell 时

只在正常运行的 Android、已经授权的普通 shell 中使用。如果终端开在手机上，先确认它连到平板，不是手机或 PRoot/其他容器。不需开新服务、登录 root 或切换模式。

1. 作为文本打开 `collect-android.sh`，将单独一行的 `(` 到最后一个 `)` **整段**粘贴到已有 Android shell。若脚本早已放到可读目录，也可以用 `sh collect-android.sh`。工具不会建立 ADB 连接，也不在平板写文件。终端若不支持多行粘贴，直接跳过，沿用手工记录即可。
2. 成功时，只复制 **`schema=shioos.android-public.v1` 到 `end=ok`** 这 11 行，保存在自己电脑的小文件，如 `capture.txt`。不连终端提示符、设备列表或其他页面一起复制；不用上传。
3. 在电脑上比对：
   ```sh
   python3 -IB preflight.py --capture capture.txt --notes examples/notes-template.json
   ```
   若要留存，添加 `--json` 后自行将标准输出保存到新的本地文件。采集也接受相同字段的 JSON 对象（值都是字符串）。重复键、额外字段、截断、超过 16 KiB 的输入都被拒绝。看不到有效 Android API 级别则不会生成半份报告。若构建号不同，先看记录日期和系统是否更新，不推断用户设备来历。

### 仅查询这些信息

8 个具名 `getprop`：`ro.product.model`、`ro.product.manufacturer`、`ro.build.version.release`、`ro.build.version.sdk`、`ro.build.display.id`、`ro.build.version.security_patch`、`ro.bootmode`、`sys.usb.state`；另有 `uname -r` 一次。不枚举全量属性，不读设备节点、分区、日志、账号、识别码、密钥、指纹、校准或锁定状态，不执行重启、刷写、恢复或联网命令。

- 型号只保留 `YLP-W00 / other / unknown`；厂商只保留 `HONOR / other / unknown`。营销名称和相似后缀不会冒充精确型号。确认为零售型号仍不能确认 **VB 板次**。
- `ro.build.display.id` 不一定等于 MagicOS 设置页构建号；不认识的格式返回 `unknown`，可另外记设置页的值。内核仅保留 `主.次.补丁[-android主版本-KMI代次]`，不保留源码哈希、构建标识等后缀。即便两处相同，也不是固件原厂真实性认证。
- 系统 USB 功能出现 ADB，**不证明 USB/Wi-Fi 具体传输、主机授权、fastbootd 或 bootloader 可连接**。`ro.bootmode` 也只是 Android 上下文提示。Recovery、安全模式、用户空间 fastbootd、真正 bootloader 界面和升级模式分别记账；“照片辨识”是人工观察，不是脚本见到现场。看到开机提示或某模式没有被终端识别，不证明也不否认临时 Linux 或完整恢复能力。
- 系统拒绝公开字段时保留 `unknown`；不要改权限、导出底层数据或为了填字段换模式。

## 配套资料登记，不传实际资产

`--references examples/no-references.json` 接受自己选择的本地登记表；只用固定类别。可选附**公开说明文件**的 64 位小写十六进制 SHA-256 作索引。不要提供 URL、路径、个人/设备编号、签名材料、原始固件或校准文件。工具不获取或认证文档；`declared-not-authenticated` 不算通过。

格式示意（**虚构**，不是已经取得的材料）：

```json
{"schema":"shioos.reference-register.v1","items":{
  "stage1":{"authority":"authorized-integrator","model":"YLP-W00","revision":"VB","stock_build":"unknown","board_kernel":"7.4.0-ylp-preview","stage2_target":"ShioOS-B"}
}}
```

每项填写 `authority`（`manufacturer / authorized-integrator / other / unknown`）、`model`（`YLP-W00 / other / unknown`）、`revision`（`VB / other / unknown`）、`stock_build`（适用的完整公开构建号或 `unknown`）。`board_revision` 和 `composed_linux_dt` 只有在**发布者明确说明**不依赖 Android 构建时可填 `explicitly-independent`。`composed_linux_dt`、`stage1` 另有 `board_kernel`；`stage1` 还核对 `stage2_target`。不匹配的型号、分支、板次、内核或 stage 2 不会补齐条件。即使有文档索引和本人报告，也不自动认证来源或验收结果。

| 还需独立确认 | 需要核对的具体条件 | 不能当成它的证据 |
|---|---|---|
| `board_revision` 当前实物板次 | 厂商或获授权方对本硬件配置的 VB 映射 | 零售型号、容量、同款宣传图 |
| `composed_linux_dt` 最终 Linux 组合 DT | 匹配 VB、板级 Linux 7.4 及硬件组合的完整配置 | 基础 DTB、引导器自身 DT、分辨率 |
| `board_firmware` 固件与校准配套 | 厂商或授权方说明对应板次/原厂分支的配套范围和使用权 | 同芯片其它机型的文件、向用户索取校准 |
| `stage1` 早期环境 | 板级内核/存储的交接，`YLP-ROOTFS` 与 B 的特定系统代次 | 普通 ext4 或通用 QEMU 夹具 |
| `official_temporary_boot` 非持久 Linux 启动 | **厂商**支持对应型号、板次、原厂构建的临时启动说明；实机结果另计 | fastbootd、开机提示、Android 可以 ADB |
| `official_factory_recovery` 完整原厂恢复 | **厂商**对应型号/版本的完整原厂恢复说明、合法配套及另行核实的恢复条件 | 进过 Recovery、升级或仅恢复出厂设置 |

不要为了填表重装系统或试验保护机制。即便六项都填写，结论仍是 **HOLD，需要独立核实**。板级内核启动/真实根卷、物理显示/触摸、GPU、休眠/唤醒和恢复是后面的真机验收，不是本工具的测试。

依据：[板级集成边界](https://github.com/ydog0654/honor-ylp-linux/blob/32b89a3705814aaebb60d6f061794daf8e3a3e02/docs/integration.md)、[上游单台 VB 记录](https://github.com/ydog0654/honor-ylp-linux/blob/32b89a3705814aaebb60d6f061794daf8e3a3e02/docs/hardware.md)、[AOSP Build 字段](https://android.googlesource.com/platform/frameworks/base/+/main/core/java/android/os/Build.java)、[Android 平台/API 级别](https://developer.android.com/guide/topics/manifest/uses-sdk-element)、[AOSP 用户空间 fastbootd](https://source.android.com/docs/core/architecture/bootloader/fastbootd)。

开发复验：`python3 -IB test_preflight.py`。需要 POSIX 测试主机、`sh` 和 `grep`；双 shell 对照需要 dash 与 bash。测试替身提供限定的属性和内核，不连设备。Windows 可使用离线核对器，并不代表其原生终端具备 POSIX 测试环境。

完整项目树的单入口：`sh nixos/shioos/device-preflight/verify-integrated-source.sh`（普通 Linux 构建机，需原测试使用的 host 工具）。它同时运行旧夹具、离线板级和新核对器回归。若有可信本地 mksh 和 Toybox，`python3 -IB test_preflight.py --shell-pair /路径/mksh /路径/toybox` 可再用实际 mksh + Toybox grep/printf 对照 12 类模拟输入；仍不代表在荣耀实机跑过。
