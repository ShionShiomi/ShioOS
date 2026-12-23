# M20：汐的第一组真正本地动作

想让汐处理独立的项目文件，而不只处理笔记，请见 [M21 项目工作区](WORKSPACE.md)。原入口和这组工具保持兼容。

M19 既有的系统、服务、显示观察仍可用。这个可选补丁另添五个 MCP 工具：在专属工作区写/读/列文本笔记、对指定版本运行打包好的进程、控制指定的普通用户应用。不是让模型生成命令给人复制，也不是让任意命令以 Root 运行。

| 接口 | 实际效果 |
|---|---|
| `shio_note_put/get/list` | 文件真正保存在 `$XDG_STATE_HOME/shio-actions/notes`（默认登录账户的 `~/.local/state/shio-actions/notes`）。首次只创建；更新必须提供前一版 SHA-256，避免覆盖另一版。 |
| `shio_run_task` | `sort-unique-lines` 与 `count-words` 在新进程执行 GNU sort/wc；文件名和版本需匹配，文本只经 stdin 输入。结果作为数据返回，写回要另发带版本的 put。计词按固定 C locale，不进行中文分词。 |
| `shio_app_control` | `notes-preview` 的 start/status/stop 控制本会话启动的真实用户态进程，并提供实际生成的索引。它是后台索引器，不是 GUI 窗口。MCP 会话关闭会回收它。另一目标 `notes-user-service` 只能观察指定名称的 **systemd 用户**单元；同名或运行状态都不能证明它是 ShioOS 的实现。对它的 start/stop 在访问总线前拒绝，配置单元也不自动启动；没有真实用户总线就报不可用。 |

**本地复现（普通 Linux 账户，不要 sudo）：**
在此仓库或已组装的 current 源码根目录运行：

```sh
python3 -IB nixos/shioos/actions/tests/run.py
```

上面的测试只使用临时目录与本地假数据，需 Python 3.10+、本地 GNU wc/sort 和 systemctl 可执行文件。机器有真实用户总线时，测试跳过涉及该总线的项，不会启动、停止或查询你的服务。可单独构建原生 Nix 包并从真实入口复验：

```sh
pkg=$(nix-build --no-out-link nixos/shioos/actions/native.nix --arg ownerUid "$(id -u)")
SHIO_TEST_ENTRY="$pkg/bin/shioctl-actions" python3 -IB nixos/shioos/actions/tests/test_m20_stdio.py
```

**ShioOS 集成：** 继续通过 `nixos/default.nix` 使用原参数，除非明确开启 `shioMcp = true; shioActions = true; shioActionUid = <已有普通账户的正整数 UID>;`。保留 `shioYlpReadiness = true` 时原有的第四个可选观察工具仍在。启用后 `/etc/shio/mcp.json` 的本地 stdio 启动项指向 `shioctl-actions mcp`。不会创建新用户、下载模型、设置代理、打开网络端口或自动执行任何 AI 任务。其他 UID、Root 和非零能力进程均被拒绝。旧的只读 `shioctl` 保持原样，关闭动作选项即退回原入口。回退不删除创建过的私有笔记。

**中断与检查：** 写入/执行前后只记录动作类别、结果和时间（分钟），不存正文、标题或命令输出。限额：单笔 8 KiB / 最多 32 笔 / 合计 128 KiB；最多 128 条审计记录，每分钟最多 120 条。调度仅允许固定单进程（输入/输出上限 16/32 KiB，任务 2 秒另有 1 秒启动准备），不接受自选程序、argv、环境变量、服务名或 PID。若动作中断、写入结果未知，重连不会重复操作。关闭 MCP 会话后，本人可 `shioctl-actions audit-status`，用 `shioctl-actions inspect NAME` 或其他适合该动作的本地观察核实结果；只有在**已自行检查且接受结果未定**时才运行 `shioctl-actions acknowledge-reviewed ACTION`。它只补一条 `reviewed_unknown`，不重做、不撤销，也不证明动作成功。此审计不是防本账户本人篡改的安全边界；入口也不是执行任意程序的沙箱。

尚未证明：平板上运行、ARM64 功能实测、Denial 窗口控制、模型常驻自治或整机 Root。这组动作在普通 Linux 用户环境实测，不能当作平板或 Denial 桌面验证。发布版刻意不提供 systemd 单元的启动、停止、启用或修改。
