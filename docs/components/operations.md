# 部署、备份与维护

[能力索引](../../COMPONENTS.md)

- 同服务器对话分享界面（2026-11-05，T15.15）：`ConversationSharePreview` 共用本机复制、图片导出与正式成员预览，保留首次快照引用序号。`RemoteConversationShare` 按实际轮次范围读取快照、目录、已发送与撤回资格。`useConversationShareCommand` 沿账号、目标空间及设备保存原命令元数据，未知只读原编号，恢复沿原动作与修订。

- 备份表单同步（2026-11-03，G15）：`QuickSettings.onBackupScheduleChange` 沿 `SettingsPage` 与 `SettingsData` 通知原 `BackupScheduleSettings` 回读，保持组件身份及逐编号命令。`reconcileBackupSchedule` 供真实回读、已编辑草稿、待核编号和人工重新核对共用，冲突持续保留至明确核对；桌面数据区沿现有token保留72px滚动安全余量。

- 恢复维护租约（2026-11-03，G01）：`RuntimeRestorePreviews` 与 `DailyJobs.maintenance_lease` 共用真实维护准入，180秒预览和10秒收口条件来自 `restore_preview@1`。原完整资料指纹与CAS保留，重复确认互斥，取消、到期及迟到清理按持久操作事实结算，受理后由原恢复宿主接管。`Receipt.reminder` 消费同一事务的实际提醒DTO，历史读取当前状态并保留原Turn修订。

- 快捷约束与每周备份（2026-11-03，G15）：`parseQuickAddition` 解析明确项目名约束及有限每周计划；`QuickSettings` 使用原约束API和备份命令owner。约束提交前复用per-ID用户命令存储，恢复先读原ID，匹配才结算；备份保留完整时区、星期和月份日期。`sharedProjectCommands` 泛用存储合同保持，领域校验位于各自适配层。

- 完整运行根恢复（2026-11-03，G01）：`memory_app.runtime_recovery.prepare_runtime_recovery/adopt_prepared_runtime` 复用原备份自检、源资料修订核对和恢复操作租约，在固定管理目录保存准备目录、操作记录与旧资料副本，按持久 intent 逐项采用。`RuntimeRestoreHost` 管理网页请求准入、实际在途请求、每日任务、原生执行、登录线程、应用生命周期及日志资源，关闭原应用后采用并由真实工厂重新读库。`ServerRuntimeRestoreCoordinator` 将已授权执行与当前设备、账号修订一并持久化，只关闭目标空间准入，通过原控制及删除租约等待已受理任务结束，再退役、采用及重建真实 child；中央进度独立鉴权并留访问记录，其他空间继续运行。启动先核对原进程租约及固定管理路径，准备状态保留人工确认，已授权操作按记录续接，矛盾空间保持关闭。`SettingsData` 与 `localMemoryVaultApi` 共用稳定操作编号、独立状态读取和同操作恢复，仅在采用及运行就绪均确认后显示完成。

- 客户端服务器代理（2026-11-03，G03）：`v2.external_proxy_identity.ProxyDeviceHeaders/proxy_identity` 在原设备认证前分离 `X-Chriptmas-Device-Key` 与模型凭据，再沿原用户分发、`ServerMemoryLease` 和真实 child 资格处理。Claude 配置基地址为 `/api/v2/external-agent/proxy/claude`，Codex 为 `/api/v2/external-agent/proxy/codex/v1`；原 `external_proxy` 接收 `messages`、`responses` 与 `chat/completions`，保留私密、外发、项目修订、上下文交付及记录接点。设备密钥、空间目标和 Cookie 不进入上游白名单头，实际服务器请求要求 HTTPS；客户端指南由原连接元数据提供。

- 完整备份管理（2026-11-03，G12）：`memory_app.backup_archive.pack_backup_archive/unpack_backup_archive` 在独立目录处理真实备份及范围封装，复用原完整性验证和只读权威解析；输入快照与输出路径互斥。`v2.backup_transfers/backup_schedule/backup_routes` 沿实际空间、额度、接收锁及原每日维护任务完成传输与周期，`backup_archive@1/backup_schedule@1` 提供显式边界与日历计算。`BackupTransferControls/BackupScheduleSettings` 通过原数据接口及逐编号 `backupCommands` 恢复操作，更换文件须确认未受理取消，已接收流只回读真实状态。下载、导入、明确恢复及恢复后回读的整合factory验证通过，页面验收范围见任务记录。

- 服务器账号登录（2026-10-24）：`v2.server_accounts.ServerAccounts` 沿 `ServerUsers`、设备记录和原空间提供管理员直接创建账号、登录及重置密码，使用 Argon2id 验证值和有界验证并发。登录签发原设备凭据；重置密码撤销密码签发的设备，退出撤销当前设备。界面复用 `DeviceGate` 与设置用户区，管理员内容管理复用进入用户空间的原入口。

- 账号金额账本（2026-10-24）：`v2.server_model_balance.ServerModelBalances` 复用服务器记录事务，按真实发送尝试预留 CNY 金额，再按冻结单价及观察到的用量结算。金额使用十进制字符串；未知用量保留待核算，管理员可调整余额和记录人工核算。`attempts` 按用户、状态与稳定游标分页，待核算记录可独立查询。

- 打包依赖声明（2026-10-24）：`tools/scripts/verify-runtime-dependencies.py --compile-output` 在构建期复用 pip 的单文件解析器，按项目内普通本地文件展开包含图，保留版本、extras、条件标记及重复约束，拒绝链接、越界、循环、URL 和未支持选项。`stage-sidecar` 将三份实际声明、生成工具及 `runtime-requirements.txt` 纳入清单与缓存身份；`profile-sidecar` 的普通依赖核验仅使用平铺文件及 packaging，最终运行时无需 pip。构建解释器取 `CHRIPTMAS_BUILD_PYTHON` 或仓库 `.venv`。

### 2026-09-29 SQLite只读连接

- `SQLiteStructuredRecordStore._connect`按当前数据库实际schema只读检测；仅缺失schema时通过短初始化事务创建或迁移，并在获得锁后重检。每次连接不再重复写schema或扫描全部记录，不缓存路径就绪状态。首次WAL切换的BUSY有界重试，未知错误原样传播。业务服务仍应在短事务内使用`tx.read/list`，不要持写锁构造跨仓储展示投影。

### 2026-09-30 新旧审核的文档来源权威

- 原始JSON Source的当前物理状态未被当作这一SQLite历史链的新权威；跨存储物理删除传播需单独定义并验收。

## v2 与 shared/ui（重构新增，执行者按任务登记）

- T15.3设备：`v2.devices.DeviceRegistry`是配对/设备/presence/初始管理员的单一事务owner；`security.device_identity`叶提供真实request身份及当前资格，`device_auth.DeviceAuthenticationMiddleware/ServerDeviceAuth`覆盖HTTP/SSE/WS、有限bootstrap、Origin和确切loopback模型POST临时身份，设备身份不充当DesktopSession。

- T7.8 F2：create_vault_backup的sqlite_online=True供备份接口使用，对SQLite使用只读Connection.backup并固定读事务；离线迁移默认保留严格复制及源指纹契约，快照沿用既有manifest及验证/恢复；物理文件身份、文件集合及非SQLite内容漂移仍拒绝。VaultBackupRestoreError.reason_code提供backup_source_changed/backup_sqlite_busy/backup_sqlite_failed/backup_failed；备份接口仅在既有detail字段返回安全码，createMemorySnapshot复用responseJson解析，SettingsData复用Row显示。验证tests/rebuild/test_live_vault_backup.py、tests/rebuild/test_vault_backup_restore.py、tests/backend/integration/api/test_vault_transactional_restore_api.py及tests/frontend/settingsData.test.jsx。

- T7.9：storage_provider.vault_backup_restore.fingerprint_vault_restore_source仅用于恢复确认的源库逻辑身份，复用目录安全检查、SQLite只读快照与普通文件校验；不替代物理备份fingerprint_vault_root。prepare_vault_recovery的expected_source_fingerprint绑定确认计划，新operation记录restore-source-logical-v1，旧记录缺省physical-v1；adopt/rollback/recovery/replay复用算法分派。测试test_vault_restore_identity、test_vault_operational_recovery与test_vault_transactional_restore_api。

- 请求工作单元：`core.storage_provider.connection_scope.connection_scope/with_connection_scope` 按数据库与兼容仓储组独占租借连接，归还后可交给另一线程；跨线程仅等待 50ms，同线程嵌套及持租借等待子线程时允许独立连接，避免互等。归还回滚未完成事务并清理 `query_only`；`capture_connection_scope/create_scoped_task` 把生命周期延伸到内核执行、心跳、后台任务和最后计时落盘，最后一个所有者退出才关闭连接。问、记住、资料库列表、干活均接入；`begin()` 仍独立写事务，FULL、CAS 和实时授权保持不变。验证：`test_request_unit_of_work.py`、`test_request_unit_routes.py`、`test_answer_connection_scope.py`。

- 请求读集：`SQLiteStructuredRecordStore.read_batch` 按显式集合及 ID 批量读取，`None` 表示全集合，空元组不查询，大集合分批绑定参数；不改变普通 `read/list` 的实时语义。`v2.request_reads.DocumentReadSet` 只预读目标项目文档、当前修订正文和已确认原件，供问与资料库组装共用；记住入口预读项目、线程和选中原件，干活预读样例及选中轮次展示引用。授权、私密、来源完整性和模型发送复验始终使用原仓储，不使用读集。验证：`test_request_read_batch.py`、`test_request_read_paths.py`。

- T14.0 性能观测：`core.storage_provider.observability`提供请求ContextVar、线程安全连接/SQL计数及十段计时；SQLite trace只累计数字，原SQL与正文不落盘。`memory_app.v2.turn_timings.turn_timing`默认开启（CHRIPTMAS_TURN_TIMINGS=0关闭），事务CAS写v2_turn_timings，观测失败只记录安全日志；引用计数覆盖请求/执行任务/记住及干活后台生命周期，收藏夹子Turn独立归属。AITurnRunner执行池、完成回调和心跳通过租约绑定同一观测，清理完成后释放引用。TurnExecutionService从幂等领取到终态检查计数；资料库列表使用独立观测ID，重放不覆盖原Turn。`tools/perf_bench.py`用临时合成库及内存提供方运行真实应用组合，分档独立进程；本地耗时扣除提供方实际等待，首字与generation重叠单列。基准逐请求保存检查点，--resume保留完整档；HTTP/SSE失败与后台计时分别记录，未执行阶段标记缺测，中断中的请求不自动重放。用户2026-10-03取消基线生成要求，基准脚本及已有测量仅作历史工具，不作为验收门槛。验证：test_turn_timings、test_query_timings、test_timing_routes、test_perf_bench。

- T15.15 同服务器对话快照：`ConversationShares` 复用真实个人执行空间、原完成轮次与逻辑范围，`/api/v2/server/conversation-shares` 按原预览修订和选中的引用序号冻结问题、正文、标题及片段。任务正文从原生完成事实和原交付文稿读取。个人外部任务复用真实运行结果与回执，核对原交付操作及文稿首次出生。CommonMark 原节点位置保留字面代码和换行。收件、已发送、撤回、归档及命令核对沿原设备资格；管理员代办归已授权目标空间并留实际调用者审计。归档在接收者 `WorkspaceItems` 事务保存对话原件和出生凭证，再结算中央状态。原件目录与全文复用个人 `LibraryRead`，中央关联清理由原账号删除入口调用，接收者副本独立。共享引用读取复验当前资格和原生材料身份，仅返回受控正文及共享原件入口。`tools/check_conversation_shares.py` 验证真实完成空召回、两账号发送与接收、隔离、实际中央结算失败后的副本核对、撤回、原件目录及全文，以及管理员代办的命令归属和实际写入留痕。保留的 G06 Codex 交付以只读方式验证正文和错误空间拒绝。带真实模型引用、任务分享的服务器接口和浏览器界面单独验收。
