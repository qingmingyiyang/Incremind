# 共享项目与跨空间资料

[能力索引](../../COMPONENTS.md)

- 共享每日整理与人工移入（2026-11-06，T15.13）。共享每日整理沿服务器调度在当前所有者空间运行，写回共享候选前复核所有权和来源。`SharedDocumentFiling` 保存两侧空间和原操作编号，提交共享副本后标记原处。归属面板使用原操作编号查询和继续，保留整理稿、原件与附件。

- 对话分享到共享项目（2026-11-05，T15.15）：`SharedProjectConversationShare` 复用正式服务器快照和原引用选择，按当前写入资格读取目标权限修订及资料位置。原请求和回执指针按账号、目标空间、设备及原轮保存，恢复只核对同目标、同资料位置及同编号。已受理原件由共享资料库读取，项目操作记录显示原记住动作。

- 共享认识人工取代（2026-11-05，G09）：`SharedInsightMaintenance` 以候选和原认识的当前修订，在共享资料的同一写事务发布认识、审核取代关系并关闭旧有效期。复用 `InsightLinks` 原召回降权，旧正文和历史仍可读。提交结果未知时按原候选和目标修订读回实际发布、关系及有效期。
  `SharedSupersession` 从详情或逐条确认打开原 `FocusPanel`，让成员核对新旧正文后明确提交。未知结果保留原选择，同一设备、目标空间与共享资料范围内可以核对和重试。

- 共享认识人工合并（2026-11-05，T15.13）：`SharedInsightMerges` 复用 `RecognitionService.merge` 和 `RestructureProposalService`，由实际共享资料事务、成员和原修订决定写入。生效合并保留父认识历史与来源并集，待确认合并经人审核后产生新的待确认认识。原件与认识的私密资格参与合并，连续合并和备份沿同一私密上限。共享资料库复用原合并表单及审核预览，通过原操作编号核对未知结果。备份恢复保留已合并旧候选的正文和停止状态。

- 对话分享收件与归档（2026-11-05，T15.15）：`ConversationShareInbox` 复用个人资料库的原侧栏、`Row`、`FocusPanel` 及导航保护。只读快照、归档保留进度和本人原件按正式服务器证明展示。共享依据仅根据原分享及当前引用资格读取，合格时按正式共享项目与资料层级下钻。

- 共享任务个人成果读取（2026-11-05，G09）：`shared_task_outcome_read` 由原工作台路由读取当前设备已授权目标空间的任务。以真实共享逻辑归属、原生任务终态、交付操作和同出生文稿确认原交付正文，覆盖已保存文稿的完成和部分完成任务。成员资格变化后仍保留本人正文读取，来源链接、重做和用量各走原独立权限。

- 共享任务重做继承（2026-11-05，G09）：`shared_task_redo` 从原任务执行、完整原生声明、真实模型派发输入及来源证明读取重做依据，沿当前共享查询复验原件出生、正文、修订、成员资格和历史私密限制。新任务一次准入同时冻结 `shared-task-redo-v1`、原材料及当前约束；准备、发送和成果来源图读取同一声明。继承材料只保留来源及私密关系，不记为本轮新引用。原分工样例删除后沿真实执行输入恢复，个人任务保持原重做流程。原轮缺少完成或派发证明时拒绝受理，真实模型执行验收范围见任务记录。

- 共享文字干活（2026-11-05，G09）：正式范围提供 `can_do`，当前成员及只看成员可在个人执行空间运行内置文字任务。工作台复用原 `route@5` 分类、`TaskDo.with_source_query` 和一次材料准入，附件及外部执行者保持原拒绝。`shared_task_workbench` 在保存事务复验完整材料、约束及部分依赖；续写候选沿真实材料逻辑归属选择，任务完成样例从原任务 Root 取得来源事务。通用路由样例只外发当前已有完整消费证明的类型。无模型配置时保留真实分类失败，不创建完成成果。

- 共享干活界面（2026-11-05，G09）：`Workbench` 按正式 `can_do` 发送内置文字任务，沿原流式恢复、线程和回执。`useSharedTaskSubmission` 在发送前按调用账号、目标空间、设备与共享项目保存原请求与编号。未知结果读取 `task-commands`，服务端明确未受理时才可继续原请求，确认终止且没有生成任务时释放编号。正式受理固定原对话及轮次，已受理后仅按原身份回读，核对完成清除本机请求正文。`SharedHistoryReceipt` 复用只读 `TaskDivision` 和 `FocusPanel`，交付正文只读原轮次 `outcome` 入口。重做在原回执按编号、原轮和冻结修订读取 `task-commands`，核实未受理后才可继续原请求，已受理的新轮只加入实际原对话。个人成果编辑、样例维护及控制入口继续独立。

- 共享停止（2026-11-05，G09）：共享问答和内置干活使用现有 `ProductStops` 与停止回执。停止及真实关闭状态只核对本人已受理的原执行，成员退出后可回读关闭结果。原共享资料读写及新执行继续分别核对当前权限。

- 共享问答历史交付（2026-11-05，G09）：`SharedReceiptDelivery` 以实际原生归属和当前物理资料根决定历史、原编号回放和 SSE 终态的引用及上下文交付。失去资料访问资格后保留本人已提交正文、状态和用量，回执标记 `sources_available: false`。人到人分享预览和新发送按中央事务核对同一资料资格，仍可分享本人正文，已发送的静态快照保持原有语义。

- 共享记住界面（2026-11-05，G09）：`useSharedRemember` 复用固定命令记录和原工作台发送，按当前账号、目标空间、设备及共享项目隔离稳定键。未知提交沿正式 `remember-commands` 读取。服务端确认可恢复且原请求完全一致，或明确返回原命令未受理时，可以续接原正文。已接受回执沿原工作台线程、轮询及重试；`SharedHistoryReceipt` 使用实际进度和错误，只有正式 `sources_available` 与当前读取资格共同成立时打开共享资料。待确认认识沿原人工审核。模块检查用 `tools/check_shared_remember_ui.mjs`，实际页面由组合验收执行。

- 共享分工样例向量来源（2026-11-05，G09）：`shared_task_division_vectors.DivisionVectorProducer` 将真实样例整行、原生 TaskRoot 与 ORIGIN、当前完整来源和精确 embedding 批次绑定为 `task-division-text-v1`，复用 `SharedAuxiliaryTurn` 原 schema3 准入、模型归属和回执。准备对象沿原线程及发行生命周期；发送前后重新验证旧轮、样例和当前权限私密范围。`TaskDivisions.similar` 保留原向量缓存及评分，个人路径保持；共享路径按实际共享来源检查外发，不读取同编号个人项目的私密范围。真实服务器/Core/SQLite 检查 `test_shared_task_division_vectors.py` 覆盖原生 claim/reopen、完整 capsule 及权限私密拒绝，模型事件为零；实际 embedding 发送及 DO 完成仍由后续集成验收。

- 共享任务材料准入（2026-11-05，G09）：`shared_task_materials` 在原一次 `ProductAdmissionBundle` 中绑定 `shared-task-materials-v1`，逐材料保存实际 namespace、修订、完整 payload、文稿历史正文、原引用及 SQL 出生身份。发送和提交复用原 central→source→actor 资格事务，借入的 actor reader 必须属于实际 owner 和原 token；当前事务内的私密变更直接拒绝。`tests/memory_app/v2/test_shared_task_materials.py` 核对实际服务器工厂、原生 claim、材料正文和空间、私密修订及成员失权，保持零模型事件。共享任务编排与工具消费按各自实际集成结果验收。

- 来源图的材料空间（2026-11-05，G09）：`SourceGraph.snapshot(..., namespace=...)` 为已核验来源添加实际 namespace，材料身份同时包含空间、项目、种类和编号；既有个人节点保持原格式。严格图解析保留该空间，派生稿的来源闭包保留全部逐空间父节点；该字段只区分身份，资料 owner 和当前权限仍由原来源服务核验。

- 共享执行的个人材料 owner（2026-11-05，G09）：`BoundMaterialOrigins.actor` 以真实 `PersonalDestination` 的 namespace、数据库及资料入口表示当前共享任务在操作人空间的材料，逻辑项目取原共享 lease。`owner(project_id,namespace)` 精确选择共享资料、个人画像或个人任务材料；`_QualifiedCommitScope.reader_for` 只为该实际 owner 对象复用原 actor UOW。原 ORIGIN 载荷及旧个人材料合同保持，任务材料生产与发送消费者另按实际装配进度验收。

- 共享认识维护（2026-11-05，G09）：`SharedInsightMaintenance` 在正式共享资料路径提供正文与条件编辑、手动遗忘及恢复，复用 `RecognitionService.edit_candidate/revise` 和原 `set_preference`。请求逐次核验 namespace、当前写权限、authority、正文修订及独立偏好修订；只看成员拒绝写入。原 `SharedWriteRecords` 在同一事务记录实际操作人、认识历史及共享活动，存储容量沿共享项目所有者核算。`SharedLibrary` DTO 附加 `recall_preference_revision`，维护返回原正式认识 DTO；候选恢复只移除淡忘旁路，保持待确认状态。核验入口为 `tests/memory_app/v2/test_shared_insight_maintenance.py`。

- 共享资料读取快照（2026-11-05，G09）：`shared_library_projection.library_projection` 让四层列表、详情及全文在同一来源 SQLite 只读事务中复用原文稿与认识服务。借用绑定本线程和实际项目租约，SQLite 仅授权读取。返回前关闭借用与事务，独立重查成员、设备、项目修订和物理资料库及身份记录。文件与图片交付继续使用原逐次路径及句柄检查。

- 共享认识维护界面（2026-11-05，G09）：`sharedLibraryApi.edit/forget` 消费正式认识维护 PATCH/POST，提交当前 namespace、authority、认识修订与独立偏好修订。`sharedInsightMutation/sharedInsightEditorApi` 核对实际卡片和返回权限，直接采用已提交的写入结果，依据通过独立只读入口更新；适配器按原设备、目标空间及 namespace 拒绝失效后的请求续接。原 `LibraryInsightEditor` 继续处理正文、条件、409比较和导航保护。`SharedLibraryView` 按当前 `can_write/can_edit_insight` 显示动作，待确认候选恢复保留 pending，合并与移动能力保持原资格。实际编辑、刷新及遗忘恢复由组合浏览器验收，模块检查沿 `tools/check_shared_library_ui.mjs`。

- 共享备份管理界面（2026-11-05，G09）：`SharedBackupPanel` 沿原共享项目管理区提供当前项目备份、当前用户空间保留列表、ZIP 下载与恢复为新个人项目。`sharedBackupApi/Views` 核对原 `shared_backup_routes` 的固定备份和恢复 DTO；列表只读取保存时的名称与时间。管理员代办使用原授权传输目标，保留真实调用人和目标空间的分别归属。`sharedBackupCommands` 复用原逐编号 `sharedProjectCommands`，发送前保存完整请求，未知结果与批次继续保持原编号；`useRequestScope` 和设备身份共同拒绝迟到响应。下载沿 `downloadProductFile` 的身份及字节数核验。`tools/check_shared_backup_ui.mjs` 接收真实后端 DTO 文件，检查原命令存储与本次模块的 Vite OXC/PostCSS；页面实际验收由集中流程执行。

- 材料逻辑归属（2026-11-05，G09）：`v2.material_logical_scope.bind_material_scope_in_uow` 在原 SQLite 创建事务绑定实际 native ORIGIN、目标 owner、项目和出生 lineage，文稿及操作回执保持原 payload。`recognition.material_logical_scope.read_material_logical_scope/require_material_logical_scope` 从实际原生请求和不可变 admission 复验归属，支持任务稿、搜索原件及已提交确认产生的原件和整理稿。`bind_confirmed_materials_in_uow` 在原确认 SQL 提交中绑定已写入 JSON 的实际 incarnation、父原件出生及原文稿 INSERT lineage，保留 JSON 先写、SQL 后提交的顺序。恢复稿沿原父稿继承。中央文稿可见性、个人资料库及召回原件读取使用同一范围分类，相同编号的共享产出与个人项目分开。该证明只表示材料归属，当前成员许可和外发资格仍由原来源服务复验。核验入口 `tests/memory_app/v2/test_material_logical_scope.py`。

- 共享灵感输入（2026-11-05，G09）：`useSharedInspirations/sharedInspirationCommands/sharedIntakeApi` 复用原命令记录，按调用者、实际目标和设备的共享项目键保存固定请求，未知结果沿正式 command GET 核对，精确未受理后才允许原键重试。`SharedInspirationReceipts` 显示真实 DTO，并将人工审核链接送到共享资料库；不伪造工作台任务或流式事件。`Composer.allowedIntents` 可选限定当前范围的实际动作，个人默认模式保持，写权限与模型提问权限分别消费。`sharedInspirationCommands.test.jsx` 覆盖真实浏览器 Storage、能力和资格负控，页面操作及持久回读由组合验收执行。

- 共享资料库界面（2026-11-05，G09）：`Library` 按正式 `projectScopeKind` 挂载 `SharedLibraryView` 或原个人界面，共享读取不挂个人后台请求。`sharedLibraryApi` 使用正式共享路径，核对实际 namespace、对象归属和人审 authority；`InsightReviewQueue` 可注入 API 与编辑、移动、合并能力，个人默认保持。`LibraryOriginals` 共用原文、图片组及鉴权文件控件，共享音频只提供实际原音下载。`sharedLibraryAccess.test.jsx` 验证资格负控与范围隔离，`tools/check_shared_library_ui.mjs` 做改动模块 OXC 检查；实际页面和必要完整构建由组合流程执行。

- 共享原件全文（2026-11-05，G09）：`SharedLibrary.full_source` 复用原 `LibraryRead.full_source`，通过正式共享路径 `GET /api/v2/server/shared-projects/{project_id}/library/sources/{identity}/text` 返回真实原件正文、坐标类型、整理稿关联、当前 namespace 与权限。共享下载地址由服务返回，页面不复用个人原件路径。只看成员可以读取私密原件全文，非成员拒绝访问。`tools/check_shared_library.py` 检查实际服务器 HTTP、原文逐字一致、来源坐标和下载地址，以及原人审流程。

- 共享图片原件（2026-11-05，G09）：`SharedLibrary.images/image` 复用 `uploaded_images`、`group_entries` 与原识图结果读取器，正式路径为共享资料 `/sources/{identity}/images` 及 `/images/{ordinal}`。目录按真实组记录返回序号、文件名和下载地址，文件响应逐次复验当前来源资格；图片模型推断只取现有已确认文稿的原有证明。图片读取保持共享内容不变，只看成员可读，非成员拒绝。

- 共享文件出口（2026-11-05，G09）：`shared_library_files.SourceFile` 核验真实共享根、workspace、各级父目录和目标文件，拒绝链接、reparse 与越界；使用既有 NT 相对句柄或 POSIX nofollow 读取实际文件，目录及打开的文件身份在发送阶段继续复验。原件下载与图片文件共用 `SharedSourceResponse`，范围解析和 multipart 编排复用 Starlette，权限变化、文件替换及取消均保留关闭处理。`tools/check_shared_library.py` 使用真实 NTFS junction 检查目录、文件及已准备响应均拒绝根外内容，并保留真实原件和 Range 读取。

- 共享使用记录（2026-11-05，G09）：`SharedUsage` 经真实发行的共享查询核验来源对象和当前角色，使用原 `UsageService` 与 `SharedWriteRecords` 写入计数、传播、淡忘恢复及成员可见活动。公开 `POST /api/v2/usage/open` 接受显式 `scope_kind`，个人和共享同编号保持分离；只看成员读取真实私密资料时不修改共享计数。完成回答的引用统计核对原生完成事实，画像统计留在操作人空间，共享记录不包含个人问题及对话编号。`tools/check_shared_usage.py` 检查真实服务器 HTTP、SQLite 来源写入、只看成员不写入与非成员拒绝，检查模型尝试数量为零。

- 共享问答续接（2026-11-05，G09）：工作台 `continue` 从原生请求经原 dispatcher 恢复共享查询，原租约的调用人、设备、成员与来源资格用于继续执行和幂等恢复。两个原问答续接分支使用同一真实来源查询；完成写入先取得来源事务，再进入操作人的事务，最终核验共享约束与实际 actor reader。计数使用共享来源，个人历史读取和停止本人调用沿原执行空间。真实 HTTP 检查证明其他设备不能借个人 dispatcher 继续旧共享轮，且原生事件保持不变。

- 共享工作台范围（2026-11-05，G09）：`useSharedScopes/sharedScopeViews` 读取原服务器范围发现，完整保留当前成员资格、读写能力和本人历史线程。`ProjectSwitcher` 通过 `shared/lib/projectScope` 区分 `(scope_kind,id)`，原 AppRouter 将逻辑身份带入路由和输入草稿。`SharedWorkbenchHistory` 从正式范围内读取原个人线程，复用工作台只读回执与外部进度展示；`shared/lib/threadHistory` 将正式逻辑范围带入原线程查询，并核对详情及逐轮原生范围。共享发送和资料下钻按实际公开消费者接通情况启用。个人工作台的显式线程沿原 ID 直接读取，不替换为其他线程。

- 共享提问发送（2026-11-05，G09）：`Workbench` 按正式 `can_ask` 进入原 `PersonalWorkbench.send`，`workbenchScope.sharedAskRequest` 固定共享逻辑范围、ASK 和内置执行方式；原提交编号、SSE 与 GET 恢复继续使用，`threadHistory.readScopedTurn` 核对 started/done 的实际范围。`Composer` 的可选 `fixedIntent/allowFiles` 仅收紧共享 ASK 控件，两个生产调用方为 `Workbench` 和只读 `SharedWorkbenchHistory`，个人默认输入、附件、录音和动作选择保持。共享 stop/continue/steer 与资料下钻按实际公共合同分别启用。

- 共享读取事务（2026-11-05，G09）：`shared_auxiliary._QualifiedCommitScope` 保持真实中央写事务、共享根租约和来源读事务，按操作人的实际数据库绑定画像读取。`material_read_context` 仅传递同线程活动对象，普通读取保持原资格路径；借读前后仍执行完整权限与物理文件身份核验。`qualified_record_read` 复用原只读 SQLite 连接配置，使用新鲜只读句柄，不初始化数据库。正文、坐标、摘要及 SQL lineage 在这些原事务中完整重取，原生 claim、重复 claim、发送前后继续完整复验。验收入口 `tools/check_shared_query_factory.py` 同时检查两种实际 owner、错误数据库、过期与跨线程拒绝，以及全部发送内容来源与竞态。

- 共享向量与重排来源（2026-11-04，G09）：三个实际发送入口经 `shared_rendered_preparation` 按真实缓存缺失位置绑定认识正文、摘要、片段原坐标及共享来源身份；`material_origin_sql` 在原只读事务中复验完整正文与 SQL lineage，原生请求恢复继续使用同一证明。`SharedAuxiliaryTurn` 在操作人的个人空间保留原请求与回执。`WorkspaceQuery.local_reader` 保留实际 owner 和成员资格，并关闭三个发送入口。默认 `test_shared_query_factory.py` 在仓库 `work` 自建隔离目录检查真实 SQLite 缓存。完整服务器检查使用 `python tools/check_shared_query_factory.py --root <专属隔离父目录>`，保留全部来源、原生 claim 和失权断言；需要项目 `config/codex-hooks.toml` 指定的 Python 解释器及完整运行资产，当前 Windows 环境使用 `.venv/Scripts/python.exe`。`--profile` 只观察真实调用次数，`--profile-only` 只用于单份材料诊断，`--constraints-only` 仅检查共享规则消费与最终事务。完整提问、共享输入和其他共享消费者继续接入。

- 共享项目约束输入（2026-11-05，G09）：`SharedProjectConstraintInput` 复用 `ProjectConstraintInput` 的原生接纳、消息、预算和不可变输入记录合同，从当前共享来源事务冻结实际活动规则及空集合。操作者同编号个人规则保持独立；最终个人写事务通过已发行的共享查询及同一中央资格、共享根租约和来源读取事务复验，约束修订、正文、有效期和成员变化拒绝继续。模型执行恢复仍使用原设备及物理来源资格。公开共享提问入口随完整来源消费接通。

- 共享来源只读 owner（2026-11-05，G09）：`material_read_context.qualified_source_records` 将实际 `SharedMaterialOwner` 与原 `_QualifiedCommitScope` 的来源 UOW 绑定。`SourceEgressService` 和 `recognition_service` 的借读校验使用同一活动资格、线程和原连接，操作者连接及同数据库另开连接均拒绝。`material_origin_sql` 从同一来源事务复验正文和 lineage，个人画像使用实际个人资料 owner 与操作者读取事务。原生请求经 `WorkspaceQuery` 的来源 dispatcher 冻结共享材料，画像和回执分别归实际个人 owner；公开共享发送与历史消费者继续按同一来源合同接入。

- 服务器共享查询工厂（2026-11-04，G09）：`server_runtime` 在现有共享项目 registry 和真实用户应用建立时安装 `SharedQueryFactory` 与 `SharedOriginTurnStore`。来源查询保留独立共享资料 owner，模型、画像、执行和回执归实际操作人的个人应用；本机只读查询继续携带同一来源资格。发行记录使用同工厂的私有弱引用集合，128项LRU负责强引用缓存，活动输入在淘汰后继续复验原发行对象，弱引用随对象释放。缓存查询和已借读 reader 每次读取复验成员与物理资料根。验证：`tools/check_shared_query_factory.py` 的真实服务器生命周期、公开 HTTP 权限、私密和失权检查，以及 `test_shared_query_issuance.py` 的真实缓存淘汰、生命周期、正文、私密和失权检查，完整提问及其他共享入口继续接入。

- 共享范围与本人历史发现（2026-11-05，G09）：`v2.shared_scopes.SharedScopes` 通过当前成员资格与个人原生归属证明组合服务器共享范围。`GET /api/v2/server/shared-projects/scopes` 返回当前角色、读写许可及本人线程；退出成员仍可发现已有个人正文，来源读取与新轮模型许可独立复验。失权范围仅使用本人已保存的标识，不读取当前共享名称。读取复用 `frozen_public_turn_requests` 与 `native_source_snapshot`，不恢复旧执行许可、不修改原生记录。尚未接纳的真实任务按原保存请求、准备清单与身份辨认，保持当前范围及其他已验证历史可读，并不计入已接纳历史；多部分父行由实际问答和任务子行提供证明。真实检查为 `tools/check_shared_scopes.py`。

- 共享回答输入证明（2026-11-05，G09）：`model_material_coverage` 从实际不可变计划恢复选定资料，`PreparedMaterialInput` 只在真实发行的当前线程与准备范围内提供正文。原 `generate_answer` 显式保留 `material_proof`，真实模型调用标识与不可变 `input_ref` 共同绑定全部消息、SQL 身份及来源证明；每次发送前后重核当前许可。续接记录写入操作者空间。`shared_history` 读取完整 `NativeAnswerSnapshot`，本人旧正文与当前共享来源权限分别核验；旧执行请求仍核原设备。`tools/check_shared_query_factory.py --root <专属隔离父目录> --primary-only` 检查原生准备、真实成员撤销后的生产方法拒绝和跨设备历史读取，全部 HTTP 模型发送前终止。公开共享入口、辅助生成、搜索及部分输入消费者继续接入。

- 共享消息独立投影（2026-11-05，G09）：`PrimaryWireProjection` 使用冻结计划、实际完成的首模型输出及原生控制记录重建普通、提取和审核消息。规则系统块读取冻结声明；继承、续接和插话按实际不可变引用及接纳事件投影，完整消息逐值比较。替换材料正文及追加未覆盖消息在实际准备、生成入口均拒绝；真实 Core 插话采用与零发送拒绝已验证，公共插话装配及提供方成功流程按整合验收执行。

- 共享资料读取与人工审核（2026-11-05，G09）：`SharedLibrary` 复用 `LibraryRead`、`WorkspaceDomains`、`WorkspaceItems` 和 `WorkspaceReview`，在实际共享根读取四层资料与原件；人的读取保留私密资料，当前成员权限逐次核验。`shared_library_routes` 提供带空间标识的列表、下钻及原件地址。人工确认与丢弃复用 `RecognitionService` 和原 `SharedWriteRecords`，在同一来源事务记录真实审核人、CAS 和活动；只看成员不能写入。验证入口 `tools/check_shared_library.py` 执行真实领域服务及原件响应，服务器完整生命周期与公开HTTP随当前组合继续验收。

- 共享文字原件（2026-11-05，G09）：`SharedIntake.text` 复用原 `WorkspaceIntake.add_text`、`WorkspaceItems` 及 `SharedWriteRecords`，将原件、文本检索投影、出生记录、作者和命令结果在实际来源事务中提交。`POST /api/v2/server/shared-projects/{project_id}/intake/text` 使用 `Idempotency-Key`；本人通过 `GET .../intake/commands/{key}` 核对原结果，成员通过 `GET .../intake/items/{id}` 读取尚在处理的原件。容量使用原 `ServerJobScheduler.intake_many` 与有限持久化预算，来源归当前所有者、执行空间归实际操作人或已授权目标。验证入口 `tools/check_shared_intake.py` 覆盖真实服务器文字出生、恢复、只看权限和容量拒绝。

- 共享项目对话原件（2026-11-05，T15.15）：`ConversationShares.share_project` 按原对话修订和选中的引用生成快照。共享来源核对当前成员及原物理资料根，目标先从 `GET /api/v2/server/conversation-shares/projects/{id}` 取得实际范围和写入资格。`SharedIntake.conversation` 复用 `WorkspaceItems`、共享写事务及当前所有者容量，将对话原件、首个出生记录、原命令和操作者活动一起提交。命令回读使用原目标范围及设备，资料库从同一资料根展示和读取原件，整理复用现有权限与模型流程。验收入口为 `tools/check_conversation_shares.py --shared-project-only`。

- 共享工作台记住（2026-11-05，G09）：`SharedWorkbenchRemember` 把 `POST /api/v2/workbench/turns` 的共享文字记住绑定到原受理设备、实际目标空间、线程和共享原件命令，沿用原工作台回执。`GET /api/v2/workbench/remember-commands/{key}` 回读原提交；`POST /api/v2/workbench/turns/{id}/retry` 经当前成员写入资格恢复原件处理。整理成功后复用领域服务自动入库未核对稿并提出待审认识。对话只存于实际操作人或已授权目标空间，当前共享资格失效后保留历史并停止显示来源详情。真实隔离 HTTP 检查了原件提交、模型未配置时失败保存、原键回放、实际重试、权限拒绝和冷启动读取，模型外发为零；整理完成与入库后的待审流程等待有模型配置的实际验证。

- 共享文字认识提议（2026-11-05，G09）：`SharedIntake.inspiration` 复用 `RecognitionService.stage_experience/propose`，在同一来源事务记录实际成员的文字依据、待确认认识和命令出生。`POST .../intake/inspiration` 只接受文字，沿原命令恢复及有限容量合同；确认复用 `SharedLibrary.review`，保留实际审核人。`tools/check_shared_intake.py` 使用真实公开请求证明提议保持待确认、重复提交恢复、成员明确确认以及只看成员两种写入均拒绝。

- 共享输入命令归属（2026-11-05，G09）：文字原件和文字认识只写实际来源，容量由当前来源所有者预留；操作人的空间容量保留给实际写入个人空间的流程。命令身份绑定已授权的执行目标空间，保留原提交人归属；管理员代理写入后，目标本人通过同一命令读取原结果。已有命令按真实目标、来源空间和唯一原命令恢复，歧义拒绝。验证入口 `tools/check_shared_intake.py` 使用真实管理员代理、本人回读、普通跨目标拒绝及个人容量已满但来源有容量的请求。

- 共享文字整理（2026-11-05，G09）：`SharedOrganizeSource` 与 `SharedOrganizeFactory` 在原 `WorkspaceIntake.process` 接入实际来源读取及执行账号写入，保留原处理租约、G15 自动规则、来源 SQL 身份和唯一原生接纳。`POST .../intake/items/{id}/process` 接受 `expected_revision`，原件与整理稿写共享资料根，模型、原生事件和私有检查点保留在实际执行空间。模型输出绑定原生不可变结果及完成事件后，原领域服务提交共享整理稿。`tools/check_shared_organize.py` 已检查真实服务器接纳、当前未配置模型预算拒绝、只看权限、私密拒绝和刷新，真实模型尝试为零；输出与入库正向流程待实际模型验证。

- 共享整理稿人工核对（2026-11-05，G09）：`shared_intake_review` 在实际共享写入事务中复用 `WorkspaceReview`、`SQLiteDocumentRepository` 和 `RecognitionService`。整理结果先核来源出生、正文及已发布的真实模型结果标识，再沿原 `expected_revision` 保存整理稿、确认文稿或提待确认认识；提议和原件指针在同一事务提交。`PUT .../intake/items/{id}/draft` 与 `POST .../confirm`、`POST .../recognition` 保留当前成员权限、实际审核人和来源所有者容量；人的读取不依赖另一账号的私有回执。`tools/check_shared_intake_review.py` 已验证真实服务器只看成员拒绝、缺少整理结果拒绝、来源不变和刷新，模型尝试为零；输出、确认和提议正向流程待实际整理结果验证。

- 共享搜索原生事实读取（2026-11-05，G09）：`v2.search` 从实际 `query.receipt_records` 选择操作人原生数据库，经原 `native_source_connection` 和完整 `NativeAnswerSnapshot` 读取原请求、不可变输入、结果和事件；来源根不建立搜索执行数据库。原问题按真实父轮清单关联，派生查询按已完成的原生决策输入、结果及回执关联；未知声明字段拒绝。既有归属检查入口为 `tools/check_shared_search_owners.py`。

- 共享搜索来源消费（2026-11-05，G09）：`SharedSearchTurn` 沿原 `SharedAuxiliaryTurn` 在执行账号准备请求、调用搜索和保留回执，`search_input` 在原唯一来源声明中封装。实际来源及执行账号的 SQL 身份、私密、原生父轮和冻结规则在申领及发送前重核；`WorkspaceQuery.gap_materials` 沿真实活动父轮转交已发行的来源查询。首答的 `selection.search_fragments` 绑定原搜索输入、网址、完整片段和实际窗口，历史携带使用原完成事实及当前资料资格。原 `persist_cited` 只将实际引用片段写入执行账号，并在同一创建事务登记逻辑归属，后续确认复用原件出生旁路。当前证据限于登记 compose@1 的零模型准备、请求申领、领域出生及历史 SQL 修订拒绝；默认模型预算、真实网页结果、首答和存档正向流程仍待验证。

- 共享容量统计（2026-11-05，G09）：`SharedStorage` 把当前所有者的共享资料根交给原 `ServerJobScheduler.storage_bytes`，在中央读取事务和逐项目根租约内核对实际路径、空间绑定与目录链接，每个根只统计一次。`intake_many` 与同步转让共用按用户编号取得的容量锁；项目转让在原中央事务内检查接收方已有资料及转入根，容量不足保留原记录。当前项目所有者承担共享物理容量的规则待用户复核；执行和模型仍沿操作空间。真实 SQL、文件、目录链接、取消与公开接口检查分别见 `test_shared_storage.py` 和 `tools/check_shared_storage.py`。共同投喂接入时复用这组容量锁与有限预算。

- 管理员代理共享操作（2026-11-05，G09）：`PersonalDestination.validate_application` 在原目标应用中核对真实用户、空间、资料、模型连接与余额管理器。`SharedOriginAdmission` 和原生接纳保留真实管理员及设备，执行、画像、对话、回执和模型配置沿已授权目标空间；普通用户继续受原个人空间授权限制。个人历史按原完成事实的执行归属读取，旧管理员设备和共享成员权限分别影响恢复执行及当前来源读取。验证入口 `tools/check_shared_admin.py` 使用正常服务器、真实配对、原生空项目问答、公开历史与范围接口，检查错应用、错读取事务、错模型与计费绑定，以及失权后本人正文保留和旧执行拒绝；外部模型成功流程单独验收。

- 公开共享问答来源接入（2026-11-05，G09）：原工作台 ASK 根据实际共享登记与当前授权取得 `incoming_query`，原生接纳冻结共享来源及外发限制，个人保存事务与分工样例完成分别在原来源事务中复验。`RouteExampleOrigins.shared_origins_for` 读取实际原生来源，样例、模型选择和回执保持在实际执行空间。`tools/check_shared_public_ask.py` 验证原公开请求、空项目原生完成、共享来源声明、个人历史、样例来源、相同命令恢复和正常关闭，模型调用为零。非空模型、成员使用记录、自动路由与其他共享消费者完成集成后统一放行。

- 访问记录业务凭据（2026-11-03，G15）：`AdminAudit.request_scope` 在原服务器分发器绑定真实intent、设备、操作人和目标空间，`v2.audit_objects` 沿原文稿、项目及明确遗忘事务保存body-free凭据。`SettingsUsers` 单列HTTP状态和实际业务结果，展开对象才读取当前名称、权限及出生连续性；旧记录和未覆盖动作保留未知。`recall_preferences.set_preference` 的可选内部回调仅供明确领域入口使用，原调用默认保持。

- 共享原生记忆接入（2026-11-05，G14）：`SharedMcpContext` 固定装配在实际操作人应用，原七工具以 `scope_kind=shared` 选定共享资料，编号下钻与使用从真实交付恢复范围。`SharedExternalCatalog` 逐来源保留目录证明；单项目召回沿原 ORIGIN，材料引用带 namespace、修订与出生证明。原件和待确认认识沿共享来源写事务，显式幂等键关联操作人配额及回执；认识的外部依据在共享端只保留实际来源证明，人工审核打开已有共享资料库。只看成员可以读取和登记个人回执；来源使用由有写权限的成员写回。核验入口 `tools/check_shared_native_mcp.py`，远程 HTTPS 与真实客户端联通另验。

- 共享事务来源读取（2026-11-03，G09）：`shared_read_capability` 从实际共享事务发行短期只读能力，固定中央权限、用户、项目、数据库和线程，事务结束立即失效；`SharedOriginStore` 在原生首次claim内复验来源与当前成员资格。实际用户应用须在建立runtime前安装来源工厂，完整Query装配按任务记录继续。

- 共享消费计量（2026-11-04，G05）：`shared_metering` 的真实observation由 `server_model_balance` 同事务保存，`ServerModelSettings.AttemptRow` 经原消费接口读取。转写的 `usage_total_token`、`duration_ms` 和 `sentence_end_ms` 分别标注提供商token、音频毫秒数和末句结束毫秒数；缺失值显示未报告，明确零值保留。计价、结算和权限沿原owner。

- 共享提取准入（2026-11-05，G09）：`v2.shared_extraction.SharedExtraction` 复用原资料与认识服务执行明确确认的提取；`shared_extraction_routes` 在真实服务器提供选择预览、完整确认、分批继续、活动恢复、进度及个人副本读取。预览的 `Idempotency-Key` 与实际预览同事务保存，原编号在跨进程锁内恢复；`GET /api/v2/server/shared-projects/extraction-commands/{key}` 核对已受理或未受理，当前准备中的真实锁返回冲突。目标空间取当前服务器授权，不接受客户端指定 owner；`shared_extraction_admission` 绑定真实目标应用和原 `ServerJobScheduler.intake`，有限阶段在中央事务前预留，底层存储回调计入实际记录、自动 lineage 及 JSON 元数据。退出共享项目后个人副本仍可读取，继续读取共享预览仍检查当前成员。前端 `features/shared-projects/SharedExtraction` 在原管理入口提供完整预览、个人项目选择、整份清单确认、原批次继续与操作记录同步；`sharedExtractionJournal` 冻结原请求与批准清单，通过原客户端编号恢复首次预览，`sharedExtractionViews` 分别核对正式预览、个人进度及本人副本 DTO。验证入口为 `tools/check_shared_extraction.py`，实际页面验收范围见任务记录。

- 共享来源与辅助接纳（2026-11-03，G09）：`SharedAuxiliaryTurn` 将原个人辅助调用键及准备材料同事务保存，首次原生 claim 与来源 bundle 原子绑定，已接纳请求只从原生证明恢复。`material_origin_privacy` 分别使用实际共享来源及个人画像 owner，个人模型开关复用 `global_egress_allowed`，同名个人项目不代表共享私密范围。`ReadOnlyMaterialDocuments` 继承真实 SQLite 文稿仓储并保留逐次读取资格。完整 Query 与生成来源消费者按任务记录继续实施。

- 服务器共享模型（2026-10-24）：`v2.server_models.ServerModels` 维护中央用途配置、加密密钥、模型许可与价格，按账号分配独立或共享模式。`ServerModelAccess` 将用户目录、分配修订、配置修订和密钥代次绑定到实际模型选择，发送前重新核验；共享模式保留用户自己的外发与私密设置，公开投影始终只返回密钥状态。

- 外部任务共享模型（2026-10-24）：`v2.external_shared_gateway` 为已接受的外部任务提供独立 loopback 网关及短期凭据，中央密钥保留在服务器。每次真实请求复验原任务、设备、外发材料和模型绑定，并调用同一金额 owner；保留原发送与清理结果，关闭或结算失败不会报告成功。

### 依赖方向

- 工作台HTTP绑定显式构造各领域实例，共享同一记录仓储与必要锁；问答预览由Query实例独占，音频/生成/链接能力直接按需引用。

## v2 与 shared/ui（重构新增，执行者按任务登记）

- 共享自动路由（2026-11-05，G09）：`v2.shared_route.SharedRouteSource` 为原 `RouteService` 提供实际来源资格、私密校验和路由键空间；模型配置、原生执行与回执归操作人的既有空间。路由准备保留同一次准入的全部声明，接纳时使用原生准入；原共享问答样例重新核验真实完成事实、精确模型输入及当前来源外发资格。工作台当前接通单段共享问答，其余共享意图沿公开功能装配逐项启用。验证入口 `tools/check_shared_public_ask.py` 包含真实自动问答、准备、同编号空间隔离及私密拒绝；模型路由发送留集中验收。

- 整站服务器共享向量（2026-10-10）：`server_runtime.ServerContext` 固定共享模型根和 CPU/CUDA/auto 设备选择，`EmbeddingSettings(shared=True)` 复用同一编码 owner，用户模式、资料和缓存独立，资源管理继续由原权限检查控制。`UserApplicationPool.start_vector_indexes` 在共享加载完成后仅通知已存在、未关闭、未进入回收且选择本机的用户应用，沿原用户队列与配额补算，不创建闲置空间；索引任务纳入用户生命周期。用户应用关闭只结束自己的工作，宿主最终统一卸载共享权重。`tools/fetch_model.py --deployment server` 通过现有部署布局安装到 `<服务器根>/models`，默认电脑布局保持不变。部署入口见 [docs/server.md](../server.md)，真实 Linux、HTTPS、GPU 与多用户运行尚未验证。
