# 接入 Claude Code、Codex 与 DeepSeek Harness

三种客户端通过版本化插件接入，支持两个方向：它们调用 Incremind 的记忆工具；你在工作台把干活交给它们，结果保存为草稿。设置入口是 **设置 · 连接 · 外部 agent**。

插件固定登记在项目代码中，分别管理启用状态、客户端身份和运行器版本。客户端卡片分别显示记忆接入与应用执行器的任务能力，列出运行版本、凭据和隔离条件。连接说明默认可见，复制结果按真实剪贴板返回显示，客户端连接仍需实际调用验证。刷新状态只回读应用启动时的登记与当前设置；安装或更新执行器后需要重启应用。

客户端开关保存后会重新读取插件状态；遇到并发修改时，页面显示当前保存值，核对后可以再次修改。每日上限的草稿在设置变化或修订冲突后保留，点击重新核对后再保存。代理接入中的记录对话开关直接保存到对应客户端的真实配置。

## 它们来问你的记忆：MCP 记忆服务

先启动 Incremind 后端，打开外部 agent 外发开关和对应客户端开关。运行客户端的电脑需要本项目的 Python 环境及 MCP 依赖。设置页提供 Claude Code、Codex 的添加命令，使用固定脚本入口，形如：

```bash
claude mcp add --transport stdio chriptmas-memory --env CHRIPTMAS_MCP_BACKEND_URL=http://127.0.0.1:8001 -- <Python绝对路径> -I <仓库绝对路径>/src/backend/memory_app/mcp.py
```

Codex 使用设置页的 `codex mcp add` 命令。连接服务器时，在页面选择客户端电脑使用的 PowerShell 或 sh，填写该电脑的 Python 和 `mcp.py` 绝对路径，再复制生成的命令。路径和终端选择只保存在当前页面内存中。`-I` 保持 Python 隔离模式，不依赖 `PYTHONPATH`。

DeepSeek Harness 使用同一页面提供的配置片段。它是一个 JSON 数组，也是有效的 YAML：把数组中的插入项合并到所用 profile 的 `cordis.patch.yml`，启用官方 `@deepseek-ai/dsh-mcp-client`，再启动该 profile。保留已有配置，避免覆盖整个文件。配置中的 `failOnStartupError: true` 会让连接失败明确报错。

三种客户端都通过 stdio 启动这个小进程，再由它访问后端，不直接打开数据库。DeepSeek 的真实握手身份 `dsh-mcp-client` 会被记为 `deepseek-harness`。

### 连接服务器上的记忆

客户端仍在本机启动 MCP 脚本，把 `CHRIPTMAS_MCP_BACKEND_URL` 设为服务器的 HTTPS 根地址，并在启动客户端的进程环境中提供既有设备钥匙 `CHRIPTMAS_DEVICE_KEY`。地址不能带账号、密码、查询参数或额外路径。钥匙只经 Bearer 请求头发送，不写入复制出来的配置。可在设备设置里单独作废对应设备。

桥接进程验证 TLS，关闭重定向和环境代理。本机 HTTP 仅接受 `127.0.0.1` 或 `::1`。

服务器形态还提供原生 Streamable HTTP `/mcp`。同一连接页的原生远程记忆区域显示实际 HTTPS 地址；管理员保存服务器根地址后，可以创建具备所选权限的30天独立钥匙。钥匙只显示一次，在客户端本机设置 `CHRIPTMAS_MCP_DEVICE_KEY` 后复制页面生成的配置。作废钥匙按当前设备修订执行，原设备钥匙及个人登录文件保持原位。桌面形态明确显示需要服务器模式。

ChatGPT 使用独立的 OAuth 开关。在页面登记 ChatGPT 配置页给出的完整回调地址，复制生成的 Client ID，并使用同一 `/mcp` 地址。登录本应用后选择范围并授权，MCP权限包含召回、记住原件、提出待确认认识和登记使用编号。个人空间的实际接口及资格检查已验证；真实公网客户端、账号授权和共享项目组合按各自运行条件验收。

DeepSeek Harness 发布版会过滤父环境中带 `KEY` 的变量。页面分别提供 JSON 配置和 YAML 鉴权引用：先合并 JSON 配置，再把固定引用合并到 `cordis.patch.yml` 的 `memory-mcp.config.env`，保留原地址和四个模型密钥空覆盖。变量值由启动进程提供，文件只保存引用。这沿用[官方 MCP 环境配置](https://github.com/deepseek-ai/deepseek-harness/blob/dsh-v0.1.5-rc.1/packages/mcp/mcp-client/README.md)。

```yaml
CHRIPTMAS_DEVICE_KEY: !!js process.env.CHRIPTMAS_DEVICE_KEY
```

Codex 还需将 `CHRIPTMAS_DEVICE_KEY` 加入 `mcp_servers.chriptmas-memory.env_vars`。管理员进入其他用户空间并明确选择访问所选空间后，才另设 `CHRIPTMAS_MCP_TARGET_USER`；页面提供对应目标，Harness 同时提供固定目标引用，Codex 将该变量加入同一 `env_vars`。服务器本机派活的专用 profile 自动传递当前已鉴权目标。

复制快照用于本机应用中的 Claude Code 和 Codex，生成过程遵循外发开关、私密判断与逐次回执，时间来自真实生成结果。服务器记忆接入与 DeepSeek Harness 使用上面的 MCP 指南。

| 工具 | 做什么 | 会写入吗 |
|---|---|---|
| `projects` | 列出可用的项目和一句概览（不含私密项目） | 否 |
| `recall` | 按记忆阶梯召回，返回带编号的条目 | 否 |
| `methods` | 按情境找该用的方法 | 否 |
| `read` | 下钻某个编号的原文证据 | 否 |
| `remember` | 作为原件入库，标"未核对"，记下来源客户端 | 原件 |
| `propose_insight` | 提一条待确认的认识 | 待确认认识 |
| `report_use` | 回报用到了哪些编号 | 使用记录 |

外部 agent 只能**提议**：可以记住原件、提待确认认识，不能确认、修改或遗忘认识。交给它们的内容算外发，私密内容不交，每次都写回执。

## 你派活给它们：外部执行者

在工作台输入框里输入 `/` 选执行者一项（或输入 `@`），可临时选择 Claude Code、Codex 或 DeepSeek Harness，选中的执行者显示在输入框下方的发送范围一行。只列出已安装、启用且通过当前准入的执行者，默认仍为内置。提交前会重新检查；执行失败会显示失败原因。

Windows 本机自动发现 Codex `0.156.1`、Claude Code `2.1.257` 及后续 `2.1` 补丁版；本轮已核对官方原生 [Claude Code `2.1.316`](https://github.com/anthropics/claude-code/releases/tag/v2.1.316) 的隔离 MCP 接入。运行器须有可发现的原生可执行文件，其路径及上层目录须为本机实体路径，符号链接或 junction 会被拒绝。安装后重启 Incremind，让可信启动装配重新发现版本。

DeepSeek 的可选运行包装在本机数据根下的独立目录。默认数据根为 `runtime` 时，在仓库根目录执行：

```powershell
.\.venv\Scripts\python.exe -m pip install --target .\runtime\external_executor_runtimes\deepseek-harness-0.1.5rc1 -r requirements-external-agents.txt
```

当前 DeepSeek 适配器核验的是 `deepseek-harness-runtime-bin==0.1.5rc1`，原生版本 `0.1.5-rc.1`，使用该发布版的 SDK JSON-RPC。它复用 **设置 · 模型 · 生成** 中官方 `https://api.deepseek.com` 或 `/v1` 的 OpenAI 兼容配置与密钥。

如果启动时指定了其他数据根，把命令中的 `runtime` 换成该目录；安装到普通虚拟环境不会被这个独立运行包入口发现。完成后重启应用。

Claude Code 与 Codex 的本机派活使用受控 API 密钥：在启动 Incremind 的进程环境中分别设置 `ANTHROPIC_API_KEY`、`CODEX_API_KEY`，然后重启应用。宿主只挑选这两项并按执行者分别传入，不读取已有登录文件。Codex 的非交互 API 覆盖变量须使用 `CODEX_API_KEY`。变量约定见 [Codex 非交互认证](https://learn.chatgpt.com/docs/non-interactive-mode#authenticate-in-automation) 和 [Claude Code 环境变量](https://code.claude.com/docs/en/env-vars)。密钥不写进任务目录、连接配置或回执；MCP 子进程不接收模型密钥。设置页的凭据已配置表示存在受控输入，账号是否有效仍由实际运行结果决定。

生成配置使用官方 `https://api.openai.com/v1`、API方式和 `gpt-6.1-terra` 时，本机受管 Codex 将同一模型与地址冻结到任务交接中。模型配置改变后，旧准备任务须重新准备。模型凭据仍由启动进程的 `CODEX_API_KEY` 提供。任务使用独立目录、临时认证存储和 Responses SSE，客户端请求及流重试均关闭；已有个人 Codex 登录文件保持原位。

可信启动环境中的代理与证书配置只交给受管 Codex 主进程，MCP 子进程明确清除这些配置及模型密钥。工作台可展开实际步骤，区分已完成、失败和取消；步骤总数未报告时显示未知。外部用量显示客户端实际报告的输入和输出，费用缺少明确依据时显示未知。成功结果保存为新草稿，应用重启后可读取原步骤、用量和文稿。

DeepSeek 运行包包含原生程序及闭合 Node 依赖，无需另装系统 Node。安装包与独立命令的使用方式见 [官方发布版运行包说明](https://github.com/deepseek-ai/deepseek-harness/blob/dsh-v0.1.5-rc.1/python/sdk-runtime/README.md)。

### Linux 服务器上的 DeepSeek Harness

服务器只开放 DeepSeek Harness 派活。运行包固定安装在 `/opt/chriptmas/external_executor_runtimes/deepseek-harness-0.1.5rc1`，版本同上；还需安装非 SUID 的 `bubblewrap`。2026-10-13 的服务器安装使用 bubblewrap `0.6.1`。

应用服务须以普通用户运行，使用 root 维护的实体 Python 环境；解释器、依赖及上层目录不能由服务用户写入，可信挂载内容不能允许组或其他用户写入。普通 venv 的解释器链接不满足要求，应使用 `venv --copies` 并检查其基础 Python 环境；基础 Python、依赖和任务所需最小源码均以可信只读方式挂载。用户 namespace 必须实际可用；启动装配会运行原生探测并确认进程域关闭，任一检查失败就保持不可用。

通过 systemd override 切换解释器时，只替换原 `ExecStart` 中的解释器路径，保留原 ASGI 模块、监听地址、端口和其他全部启动参数，以及原数据根、环境与权限配置。

每个任务进入独立的用户、挂载与 PID namespace，只挂载可信只读依赖和当前任务的可写目录。正式用户资料、其他用户空间及服务器主密钥不挂入任务；网络用于调用官方 DeepSeek 和本机已鉴权记忆接口。模型和密钥取自操作用户现有的生成配置，不读取其他用户配置。专用 YAML profile 仅用两个固定环境引用在内存中传递设备钥匙与目标用户，文件不保存凭据明文，四个模型密钥不传给 MCP。

原生任务启动前重验同一设备、目标用户、模型密钥修订、外发开关及资料私密状态；失效即停止。取消、超时和正常退出均由原进程 owner 确认整个 PID 域关闭，再结束原运行槽。服务器 Claude Code 与 Codex 派活保持不可用。

每个任务使用独立目录和冻结的交接内容，通过原任务内核、外发回执与运行槽执行。当前工作台提供工作目录档位，关闭命令执行；DeepSeek 的专用 profile 仅装配模型、SDK 与本项目 MCP，不加载文件系统、Shell、子 agent、会话日志上传或遥测插件。它可在执行中调用上面的七个记忆工具，最终文字只新建草稿。

外部选择只用于干活。明确的问、记住以及带附件的输入仍走已有流程；继续编辑已有文档使用内置流程。服务器未通过上述隔离检查时不开放外部派活，服务器上的记忆访问可单独使用。

工作台提供停止按钮，运行器沿原内核取消令牌、超时和关闭管理结束整个进程树，确认真实关闭后才显示已停止；外部任务停止后不提供继续。应用中断后只核对原任务的真实结果并结束回执，不自动再次执行；清理结果无法确认时保留原运行槽，避免重复副作用。

### 验证范围

2026-11-02 官方原生 Claude Code `2.1.316` 在独立配置目录中通过 MCP 发现七个工具；原生客户端未使用账号凭据或调用模型。`remember` 的公开 schema 声明与服务端严格参数校验分离，公开声明去除顶层 `oneOf`，服务端保留原校验。

另以 Python MCP SDK 经真实 stdio、HTTP 和 SQLite 链路调用 `remember`，合法文字写入一份待整理且未核对的原件，回执标记 `client=claude`；同时提供或同时缺少文字与链接、空文字、私密项目和关闭外发均被拒绝。这是独立 SDK 验证，模型调用为 0；真实账号付费派活与远程 HTTPS 链路仍待验证。

最终完成 12 组连接页与 4 组模型提示的桌面手机明暗 DOM 检查。连接页含首次导航的 181 个 HTTP 响应没有 HTTP、控制台或网络失败，4 次预期导航取消单列；模型提示检查没有越界或异常。全模块静态核对已逐入口检查处理函数、API 与领域服务，当前入口均有真实操作或页面状态变化。

本轮在隔离数据中完成以下真实 HTTP 与界面交互，模型调用为 0：

- 模型接入在设置页和首次使用首页遇到 HTTP 409 时保留草稿及密钥，读取当前配置，重新核对后保存并清空密钥。用途参数变化也保留草稿；验收期间生成与外发始终关闭。
- 生成用途的服务商接入表单对本机地址和远程 HTTP 地址显示提示、停用保存，并在按 Enter 时保持模型配置请求为 0；密钥草稿保留。换为官方 HTTPS 地址后，真实配置保存完成并清空密钥。尚无方式修订的旧配置可在首次选择 API 时恢复既有默认本机备用地址，保存后表单可编辑。38 个目标地址的前端判断与原后端校验一致，三项模式边界与三个模块定向编译通过；这些检查验证配置存取和恢复，真实模型调用为 0。
- 三客户端共六次插件开关保存后，API 回读与界面状态一致；插件独立修订和客户端配置修订继续有效。真实并发修改返回 409 后，页面重新读取并发结果，可以再次保存。每日上限通过设置变化、重新核对、保存及冲突后再次保存的五项交互。
- 两个记录对话开关均以真实 PATCH 保存，界面跟随实际返回状态；验收后已通过界面恢复初始偏好。Claude Code 与 Codex 的快照均由真实 POST 生成，包含已人工确认的合成方法；客户端、项目、轮次、标记与生成时间一致，切换客户端会清除旧时间。
- Claude Code、Codex、DeepSeek Harness 配置、连接说明及代理地址的五个复制入口均调用原生 `clipboard.writeText` 并在返回后显示已复制。两份快照也完成原生写入；剪贴板读取权限未授予，字节回读未验证。
- 前端用户空间事件会清除旧页面、每日上限草稿和复制状态，返回设置后重新读取当前配置。服务器跨用户切换仍待单独验收。

最终只读核对 11/11 通过，模型尝试为 0；偏好与模型配置已恢复，隔离配置不含真实密钥。完整构建仍待自动门禁放行；真实账号付费派活与远程 HTTPS 链路仍待验证。

Windows 原生运行器、完整应用界面及桌面手机明暗检查使用隔离数据和合成模型响应。2026-10-13 已在 Linux 服务器隔离空间复用现有 `deepseek-flash` 密钥完成真实派活：官方 Harness 成功经鉴权 MCP 取得当前项目，再由原 Kernel 保存可打开的未核对草稿。29 项检查通过，包括工具成功正文及输出 schema、幂等、跨用户隔离、模型密钥和设备钥匙不落任务文件或回执；QA 凭据和设备已清理。

2026-10-13 的两次真实任务累计输入 4017、输出 1226 tokens，原始记录与用量保留。适配源码已发布并同步到服务器，正式启用须满足上述运行环境和隔离准入；Claude Code、Codex 真实账号和手机公网派活仍需按各自环境验收。

同日另以普通服务用户、root 维护的新实体 Python 和正式源码，在相同隔离限制下完成官方原生版本 `0.1.5-rc.1` 探测及 `setsid` 派生进程取消复验；原进程 owner、namespace 和进程树全部关闭。该项未使用密钥、模型调用为 0，与上述真实模型派活的 29 项验收分别记录。

### 设计参考

本轮参考 [DeepSeek SuperAgent 固定版本说明](https://github.com/deepseek-ai/dsh-superagent-prototype/blob/6337fc823ce20251c8de8085948165c81aaa701e/README.md) 的研究原型，借鉴缺失条件、状态刷新和实际交付检查。该原型以 DSH Session 承载工作，声明依赖 `^0.2.1-alpha.2`。实验 Claude/Codex `subagent_oar` 属于 `dsh-v0.2.2-alpha.2`，候选发布版为 `dsh-v0.2.1-rc.5`，各自单独评估；本项目生产运行包继续固定为 `0.1.5rc1`。

## 方法导出为 skill

资料库里已生效、带适用条件的方法认识可以导出成 [Agent Skills](https://agentskills.io/specification) 格式（`SKILL.md`）。草稿里核对触发条件、步骤和来源编号，审阅后下载 zip，或写入你选定的已有文件夹。导出不会改动认识；来源认识变了，skill 会标"需更新"。

解压后把整个 `<name>` 文件夹放到客户端的位置：

| 客户端 | 当前项目 | 自己的全部项目 |
|---|---|---|
| Claude Code | `.claude/skills/<name>/` | `~/.claude/skills/<name>/` |
| Codex | `.agents/skills/<name>/` | `~/.agents/skills/<name>/` |

位置依据 [Claude Code](https://code.claude.com/docs/en/skills) 和 [Codex](https://learn.chatgpt.com/docs/build-skills) 的官方说明。导出不会安装客户端，也不会自动写入这些目录。

### Windows 电脑端同步

在设置的连接分组展开同步，生成配对码并复制命令。在仓库目录执行：

```powershell
apps\sync\incremind-sync.cmd pair --server https://memory.example.com --code <配对码>
apps\sync\incremind-sync.cmd run
apps\sync\incremind-sync.cmd status
```

配对地址与浏览器访问入口相同。同步程序使用仓库 `.venv` 的 Python，只在 Windows 保存设备钥匙，沿用 DPAPI 加密。配置和运行状态位于 `%APPDATA%\Incremind\sync\`，状态只包含时间、结果、数量和原因码。设备在设置中作废后失去访问权限。

配对保存成功后读取一次清单，登记该电脑的同步程序，此时上次同步时间仍为空。登记暂时失败会返回 `registration: pending` 和非零退出码，已保存的设备配置继续有效，执行 `run` 可以重试。此步骤不写入技能文件或使用计数。

Codex 同步到 `$CODEX_HOME/skills`，未设置时为 `~/.codex/skills`。Claude Code 同步到 `~/.claude/skills`，显式设置 `CLAUDE_CONFIG_DIR` 时随配置目录迁移。配对时保存实际绝对路径，之后调整目录需要重新配对。同步程序只向各客户端的一处目录写入。

`run` 读取已明确发布的方法并回报写入、冲突和移除结果。新目录使用 `incremind-*` 名称和 `.incremind-managed` 标记，手写同名目录保留并回报冲突。已审阅的非前缀草稿需要明确接管后才能同步。撤回或关闭一边外发开关，会在下一次成功同步时移除对应的管理目录；已接管的手写目录只移除标记。服务器失联或清单无效时保留现有目录，退出码为非零。目录内的重解析点会阻止替换或删除。

需要周期运行时执行 `apps\sync\incremind-sync.cmd install`，为当前 Windows 用户登记每 30 分钟和登录时的任务，使用 `pythonw.exe`。`uninstall` 核对任务命令属于当前仓库后删除这两个任务。自动化验收只检查生成的命令，真实任务登记和实际 Codex、Claude Code 会话载入留在设备试用验收。

### 发布与同步格式核查

核查日期为 2026-11-18，本机 Codex CLI 为 0.156.1。服务器发布只由明确的发布或更新动作触发，确认认识仅保存确认事实。发布、更新、撤回各保存一条回执，两边共同发布时仍对应一个用户动作。同步清单每次重查两边的外发开关与来源私密，内容更新需再次明确发布。

| 客户端 | 用户技能目录与配置 | 载入时刻 |
|---|---|---|
| Codex | 当前官方用户目录为 `$HOME/.agents/skills/<name>/`。`$CODEX_HOME/skills/<name>/` 仍受兼容支持；显式设置 `CODEX_HOME` 时该兼容目录随之改变，`$HOME/.agents/skills` 仍独立存在 | 先载入技能名称、描述及路径，选用后读取正文；当前客户端可检测技能变化 |
| Claude Code | `~/.claude/skills/<name>/`；设置 `CLAUDE_CONFIG_DIR` 时，skills 随整个配置目录迁移。`--add-dir` 还能提供额外目录内的 `.claude/skills` | 启动时载入名称及描述，选用后读取正文；现有目录支持监听，新建顶层技能目录可用 `/reload-skills` 刷新 |

两边均生成 YAML frontmatter 的 `name` 和 `description`，使用标准 JSON 序列化器输出 YAML 支持的流式映射，以保护冒号、引号和换行等内容，校验时由既有 PyYAML 解析。发布的可移植口径沿用 [Agent Skills 规范](https://agentskills.io/specification)：名称不超过 64 个字符，使用小写 ASCII 字母、数字和单个连字符，目录与名称一致；描述非空且不超过 1024 个字符。本产品把条件连接为单行并限制在 200 个字符内。默认名称严格使用 `incremind-` 加认识编号去掉非字母数字后的前 8 位；明确审阅的草稿保留其名称。同目标的名称碰撞返回冲突，已有发布内容保持原样。

Codex 0.156.1 的实际读取器校验名称最多 64 个字符及描述非空，描述没有读取器级长度上限；官方技能编写校验器使用 1024 个字符上限。Claude Code 当前文档允许省略 frontmatter 并推导名称和描述，没有声明将 64 与 1024 作为运行时拒绝阈值，因此这里采用跨客户端编写规范。两边均可以按描述自动匹配；已经进入会话的正文保留在会话中，更新文件后是否采用新版仍需在实际客户端验收。

Codex 的兼容目录证据来自官方 0.156.1 源码：[技能根目录](https://github.com/openai/codex/blob/rust-v0.156.1/codex-rs/ext/skills/src/host_roots.rs)、[CODEX_HOME 配置读取](https://github.com/openai/codex/blob/rust-v0.156.1/codex-rs/config/src/loader/local.rs)、[用户配置目录推导](https://github.com/openai/codex/blob/rust-v0.156.1/codex-rs/config/src/state.rs)。源码明确把 `$CODEX_HOME/skills` 保留为兼容目录。按路径去重的[技能合并实现](https://github.com/openai/codex/blob/rust-v0.156.1/codex-rs/ext/skills/src/loader/host_merge.rs)不会把不同目录的同名技能合并为一个；本产品同步时应避免同时安装两份同名副本。字段证据见[实际解析器](https://github.com/openai/codex/blob/rust-v0.156.1/codex-rs/skills/src/parser.rs)与[官方编写校验器](https://github.com/openai/skills/blob/main/skills/.system/skill-creator/scripts/quick_validate.py)。Claude 配置迁移依据[官方配置目录说明](https://code.claude.com/docs/en/claude-directory)，技能发现与刷新依据[官方技能说明](https://code.claude.com/docs/en/skills)。

### 本机使用记录

设置连接分组中的读取使用记录默认关闭。打开后，同步程序增量扫描配对时保存的客户端目录，只上传本产品已发布且本机标记有效的技能事件。安装同步程序的压缩记录依赖：

```powershell
.\.venv\Scripts\python.exe -m pip install -r apps\sync\requirements.txt
```

核查日期为 2026-11-19。解析白名单为 Codex CLI 0.156.1、0.170.0 和 Claude Code 2.1.327。其他版本及未识别的结构仅在本机记为未知。Claude Code 的两类斜线调用记录已经用同版本官方 Windows 客户端在隔离目录核对。

| 客户端 | 读取位置 | 能确认的事件 |
|---|---|---|
| Codex | `$CODEX_HOME/sessions/YYYY/MM/DD/rollout-<日期时间>-<会话UUID>.jsonl`，以及 `archived_sessions`；支持 `.jsonl.zst` 和带恢复 UUID 的官方文件名 | `session_meta.payload.cli_version` 为白名单版本；`response_item` 中 `namespace=skills`、`name=read` 的调用与相同 `call_id` 的原生读取结果配对。仅接收省略 resource、第一页的读取，结果必须唯一指向本产品管理目录 |
| Claude Code | `$CLAUDE_CONFIG_DIR/projects/<项目目录>/<会话UUID>.jsonl`，以及会话的 `subagents/agent-<id>.jsonl` | 2.1.327 的终端或 `--print` 斜线调用。会话中的命令记录和原生展开记录必须同会话、同提示编号，后者的父记录指向前者。展开记录开头的实际技能目录必须精确对应当前同步清单与有效管理标记。仅有 Skill 工具名及结果的记录按来源未知处理 |

Codex 的未设置目录为 `~/.codex`，Claude Code 为 `~/.claude`。扫描拒绝重解析点，使用标准 JSON 解析器和 python-zstandard 解压器。Codex 的读取结构依据 [0.156.1 read.rs](https://github.com/openai/codex/blob/rust-v0.156.1/codex-rs/ext/skills/src/tools/read.rs)、[0.170.0 read.rs](https://github.com/openai/codex/blob/rust-v0.170.0/codex-rs/ext/skills/src/tools/read.rs) 及[协议序列化](https://github.com/openai/codex/blob/rust-v0.170.0/codex-rs/protocol/src/models.rs)。0.170.0 的 installations 仅支持唯一 executor 位置，多位置或截断结果保持未知。显式 resource 的主文件身份不足时保持未知。读取结果的 success 不会写进该协议的记录，确认依据是完整的原生读取结果结构。

Claude Code 的官方技能生命周期把 `/技能名` 和自动调用均视为调用。2.1.327 的实际会话在载入正文时生成带 `isMeta` 和 `turnCompanion` 的展开记录。已匹配的外部目录归为其他技能。仅有自动 Skill 工具名和成功结果时，缺少可核对的实际位置，仍保留本机未知计数。[官方技能说明](https://code.claude.com/docs/en/skills#skill-content-lifecycle) · [Skill 工具标识](https://github.com/anthropics/claude-code/blob/v2.1.327/mods/sec-default/hooks/skill-row/is-skill-row.ts)

聊天文字中的技能名、模型输出的命令、普通文件读取、技能列表和压缩时重新附加的正文均不计数。跨增量读取等待后半条记录时，暂存调用编号、时间、必要的技能名及用于关联的提示编号和入口类型。检测到的事件表示技能正文已载入当前会话。

上传事件严格只有 `name`、`time`、`target`。服务端按三字段去重，按事件时间回看发布、更新与撤回回执，确定当时的来源认识。当前同名技能不会承接另一份历史技能的事件。正文、参数、工具输出和本机会话路径均不上传，也不写入本机读取位置文件。

`%APPDATA%\Incremind\sync\cursors.json` 保存文件身份、大小、修改时间、已读字节位置、已识别版本及待配对调用的最小元数据。压缩文件使用解压后的读取位置；文件身份、大小和修改时间未变时直接跳过。未结束的最后一行留到文件增长后继续读取。文件替换或截断后重新读取，服务端去重保证重试不重复增强。

每批最多上传 120 个事件，全部取得有效服务端回执后才保存本轮读取位置。中间失败保留原位置，下一轮重新发送已处理的部分并由服务器去重。当次文件回报成功后，读取当前配对设备的 last_sync_at，核对它已经改变，以实际提交事务的服务时间作为已达到的下界。旧心跳和其他设备的时间均不能确认本轮事件。晚于该时间的事件仅以三字段留在本机，下一次同步再核对；缺少有效时间时明确失败并保留原位置。关闭读取开关时不扫描会话、不上传事件、不生成或推进读取位置文件。
