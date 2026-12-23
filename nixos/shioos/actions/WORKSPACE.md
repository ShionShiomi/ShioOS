# M21：汐的本地项目工作区

这不是聊天模拟。汐通过本地 stdio MCP 操作你指定的一个普通用户目录，结果来自系统里的实际读写和进程。原 M20 的笔记、只读系统观察和自己的预览进程仍保留；不带新参数的 mcp 不开放项目目录，也不会启动监视器。

## 在已有 Linux 普通账户上安装和试用

在已应用 M21 补丁的本地源码根目录执行，不用 sudo：

    pkg=$(nix-build --no-out-link nixos/shioos/actions/native.nix --arg ownerUid "$(id -u)")
    SHIO_TEST_ENTRY="$pkg/bin/shioctl-actions" python3 -IB nixos/shioos/actions/tests/test_m21_stdio.py

在 ARM64 NixOS 上原样运行。支持使用 x86_64 Linux 构建机器出 ARM64 包：给同一 nix-build 命令追加 --argstr system aarch64-linux。默认锁在 Nixpkgs c555305170f8bdcc9d420912c04cdf3d6d61d08c；已存在本地 pin 时也可用 --arg nixpkgs /path/to/pin。软件包会记住 ownerUid；你的 UID 不等于示例的 1000 时按实机重建。Linux 需支持 openat2（内核 ≥ 5.6，并且未被宿主策略禁用）。未知或不可用时拒绝项目目录，不退化为不受约束的路径访问。

新建专门给汐的目录，例如：

    mkdir -m 700 "$HOME/ShioWorkspace"

把以下配置放进你使用的本地 MCP 客户端。示例里的软件包路径和工作区路径替换为你自己的**绝对路径**（不会展开 ~、$HOME 或通配符）：

    {
      "mcpServers": {
        "shio": {
          "command": "/nix/store/实际软件包路径/bin/shioctl-actions",
          "args": ["mcp-workspace", "/home/你的账户/ShioWorkspace", "create", "--watch"]
        }
      }
    }

把 create 换成 read，客户端就不能写入该项目目录；去掉 --watch 则不提供项目监视器。授权来自普通账户本人编辑本地启动配置，不存在供模型升级授权的接口。关掉客户端这条 stdio 会话即可撤销该次授权；包不会自己重连重跑。不要把 MCP stdio 入口转发为匿名远程服务，也不要把整个 home、敏感资料或非可信可执行项目当成这个专用目录。

## 能做的事

- 列出目录、创建子目录；读取 12 KiB 以内的 UTF-8 文本/数据并返回 SHA-256。支持中文文件名及 txt、md、csv、tsv、json、yaml、yml、toml、log。拒绝路径跳出、隐藏目录、符号链接、跨挂载、硬链接、设备、FIFO、可写给其他用户的对象及不可解析文本。符号链接等不出现在列表。列表最多检查 96 项；返回 complete=false 时不能按完整清单推断。
- 在 create 模式创建新文件或新目录，不能覆盖、删除或改权限。原子地建立新文件名；成功后读回 SHA。要修改已有资料，先读再生成新版本，由本人决定如何替换。每次会话最多新建 24 个文件、12 个子目录。
- shio_workspace_task 可以用固定 GNU sort 去重排序或 GNU wc 计行、词和字节，也能格式化 JSON、查找字面文本、复制资料。每项须指定刚读到的输入 SHA；create 模式可明确给出新的输出路径。真实子进程的退出状态随结果返回，不接受任意可执行文件、argv、shell 字符串、环境变量或其它账户。计词按 C locale，不等于中文分词。查找最多返回 24 项、每项前 180 个字符。
- 明确带 --watch 后，可启停本会话的包内项目监视器。它只扫项目的有界元数据，不运行文件里的指令、不开网络，也不显示 GUI。可读取实际文件/目录统计和随变化更新的版本；只有 ready=true 代表监视器已给出当前实例的真实观察。close/stop 只管理这个会话创建的进程，不操作任意 PID、系统服务或别人的应用。
- 审计只存动作类别、阶段、结果、时间，不存标题、文件内容或命令输出。outcome_unknown 表示可能做了部分写入，先本人检查项目与 shioctl-actions audit-status；看过后可用 shioctl-actions acknowledge-reviewed workspace.create（换成实际待审类别）确认由人继续，不会重放，也不证明成功。退出或撤销授权不删除已经创建的项目文件。

这是对模型的能力边界，不是用于隔离本机其他同 UID 程序的沙箱；专用目录应由本人管理，执行期间不要把它搬到别处。不包括任意应用安装、网络、Root、实机显示/触控或 Denial 窗口控制。该软件包不更新任何既有系统镜像。另有只读的旧入口，与新工作区能力相互独立。
