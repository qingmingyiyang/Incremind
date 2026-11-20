# 领域基础与公共入口

[能力索引](../../COMPONENTS.md)

- 统一提醒管理（2026-11-04，G08）：`v2.reminder_center.ReminderCenter` 编排原 `ReminderService` 与冻结的 `CompanionReminderService`，以 `/api/v2/reminder-center` 展示当前项目提醒和本用户旧全局提醒。`prepare/apply/read_operation/resume/abandon` 通过操作与逻辑提醒旁路记录固定请求、目标编号、原状态及实际效果；项目提醒沿原 CAS，旧计划改期通过取消及替代保留时区、提前量与计划次数，部分处理后显式确认当前修订再继续同一计划。`CompanionReminders` 复用这些入口，未知先回读，完整放弃与已有真实效果分别投影；列表读取错误独立保存，成功刷新只清理列表错误，输入及操作错误继续保留。

- 手动提醒送达（2026-11-03，G08）：生产 `ReminderService` 明确选择 `remind@1`；`NudgeService.deliver_reminders` 在原每日调度器的 60 秒检查中沿 `nudge@1`、原预约、渲染与完成记录只消费用户定时提醒，私密项目继续过滤，提醒文本不调用模型。`useReminderNotices` 只读取真实已送达记录，`DeliveredReminders` 在伙伴各模式共用，原反馈接口记录打开；`Shell` 的提醒圆点与既有任务状态分别保留。自动日期、城市策略的当前选择保持。

## 已有基础

| 能力 | 权威入口 | 调用及边界 |
| --- | --- | --- |
| 产品壳、导航、项目与主题 | `src/frontend/src/shared/ui/Shell.jsx`、`AppRouter.jsx` | 工作台、资料库、设置共用唯一壳；伙伴页只从头像进入；旧链接由 AppRouter 映射到当前页面并保留项目 |
| 视觉变量与组件规范 | `src/frontend/src/styles.css`、`DESIGN.md` | DESIGN §2 的暖纸配色、字体与圆角 token 是唯一来源；旧 `--cr-*` 映射到新 token，Tailwind 引用同一来源；全局键盘焦点环为朱红 2px |
| 正式Document与修订 | `src/core/document_engine/` | 经repository读取/修改；正文为blocks，禁止另写假定顶层content的正式文档解析 |
| 来源和发布可见性 | `src/backend/shared/document_visibility.py` | 共享文档检索遵循确认、发布、待审核来源资格，不以存在文件代替可见性；memory_app 原路径只显式重新导出 |
| 证据窗口 | `src/core/search_and_recall/evidence_windows.py` | 搜索与问答复用同一原文偏移和预算；query_terms 公开既有加权词项，_terms 保留同一函数别名；不可用无坐标摘要替代证据 |
| SQLite事务及乐观修订 | `src/core/storage_provider/sqlite_uow.py` | 修改经短事务与expected_revision；不得并行绕过统一存储写同一对象 |
| 任务失败安全诊断 | `backend.shared.runtime_logging.log_task_failure` | 复用原运行日志，只记录真实异常类型、进度或投影阶段、本仓函数位置及固定原因码；异常正文、参数和源文件路径不进入消息。TaskDo 在原生执行已结束时将投影异常收敛为失败，并结束失败或取消的持久流；实际草稿操作保留原幂等校验。 |
| 视频分段 | `src/backend/video_summary/generation/prompts/summary.py` 的`chunk_segments` | 工作台继续复用继承实现；证据、授权和阶段预算由调用方负责 |
| 模型网关 | `src/backend/shared/llm/litellm_gateway.py` | 工作台配置通过model_config适配；保持实际出网前授权校验 |
| 纯消息与用量辅助 | `src/backend/shared/llm/message_metadata.py` | 消息包装、输入估算、用量归一化由编排与网关复用；无模型网关或网络依赖；原网关重导出同一函数以保持调用兼容。T11.7工作树实现，尚未合入。 |
| 模型协议能力 | `src/backend/shared/llm/model_capabilities.py` | `ModelCapabilities` 与 `resolve_model_capabilities` 为既有网关声明结构化模式、角色、token 字段、流式用量和推理等级；DeepSeek 精确主机按 Chat Completions 协议适配，未知端点保留原有有界探测，不从模型名推断代理能力。无新持久化字段；验证：`tests/backend/unit/llm/test_model_capabilities.py` |
| 带用量的结构化生成 | `LiteLLMCompletionGateway.complete_structured_with_usage`、`ModelConfiguration.complete_structured`、`memory_app.structured_generation.generate_structured` | 问答和短认识复用 AskOutput/InsightOutput，原引用上界与认识长度规则留在领域；生产配置保留实际出网前后守卫及原用量元数据，格式降级有界、不重试无效业务输出。旧文本适配器输出也经同一校验；验证：`tests/memory_app/v2/test_structured_generation.py` |
| 流式结构化生成 | `LiteLLMCompletionGateway.stream_structured_with_usage`、`ModelConfiguration.complete_stream`、`shared.llm.json_mode.PartialJSONField` | 复用能力声明、token 预算和完整输出契约，部分 JSON 只解码回答字段，持续复验来源/配置，正常 stop 与最终校验通过才返回完整对象及用量；关闭提供方流，不自动重发。验证：`tests/memory_app/v2/test_workbench_stream.py` |
| 回合执行与交付 | `memory_app.v2.turn_execution.TurnExecutionService`、`memory_app.v2.workbench_transport`、`v2.workbench_stream.read_turn_stream` | 同一业务编排由 JSON/SSE 共用；旁路 CAS 幂等、断流分离、完成原子保存与回读。交付层负责 RFC Accept 协商、started/delta/done/error、合并队列与心跳。前端保留请求键并续读已接受轮次；无流记录的干活通过原 GET 核对项目、线程与冻结执行后观察，仅接受零游标，不创建任务或序号。验证：既有流式用例及真实外部完成任务的断线重连 HTTP 回读。 |

## 公共能力调用入口

| 能力 | 入口 | 当前调用方与约束 |
| --- | --- | --- |
| 安全浏览器存储 | `src/frontend/src/shared/lib/browserStorage.js` | `browserStorage()`安全获取存储；`readStoredJson`区分不可用/损坏；`writeStoredJson`、`removeStoredItem`返回成功与否。工作台、文档编辑器和撤销入口复用；缓存失败不能使内存编辑失败，不能把读取异常当作可删除的损坏记录 |
| 隐私与外发提示 | `src/frontend/src/shared/lib/privacyMessages.js` | 设置和资料库共用用途说明；工作台 API 与回执共用受限错误映射，保留错误代码和请求项目以跳转对应设置；不修改授权或私密状态 |
| 会话与请求代次 | `src/frontend/src/shared/lib/useRequestScope.js` | 工作台和归档页共用。render捕获`gate.scope`；请求用`issue(channel, scope)`，每个await后以`isCurrent(token)`验证，副作用落地也需验证；`invalidate(channel)`取消旧回包资格。卸载与StrictMode旧token失效。草稿revision、授权和字段编辑版本仍由业务管理 |
| 资料库归档 | `features/library/Library.jsx`、`features/rebuild/libraryOverviewApi.js` | 当前资料库复用归档列表、归档与恢复 API，项目会话隔离由当前页面负责 |
| 正式文档正文 | `core.document_engine.document_block_text(document)` | Overview全文检索读取当前blocks；不读取旧revision，不假定顶层content |
| 资料库单项序列化 | `core.product_core.serialize_library_overview_item(item)` | 总览与分页搜索共享字段契约；不要构造虚拟总览再拆items |
| 修订级认识提取 | `backend.memory_app.document_recognition.extract_document_candidate(...)` | 旧资料审核、工作台确认材料共用；新候选保留完整正文作为可编辑初稿，同修订幂等并保留已有候选修改，新修订保留旧候选和已发布历史。重试比较遵循RecognitionService既有首尾空白规范化；原Document及修订不变。消费预算仍由各上下文入口判断 |
| 模型成果证据依赖 | `backend.recognition.artifact_dependencies.read_artifact_dependencies(reader, scope, payload)` | RecognitionService生命周期与SourceEgress共用；核验成果task/document/context_packet身份并读取冻结根引用，返回根、packet与依赖修订。只读，不授予外发许可、不写失效状态；不把parent_ids谱系、正文提及或命名惯例当证据边。调用方分别核验当前资格或外发权限，删除集合不能直接复用为失效集合 |
| 单条资料私密与来源复验 | `backend.memory_app.source_egress.SourceEgressService`、`SourcePrivacyInputError` | 只接受空列表（私密）或全部三用途；旧记录仅空列表私密，不迁移。派生关系与冻结成果只继承私密，保留来源身份/修订/闭包和发送前后快照复验；输入异常由source-policies PUT映射400，其他来源/CAS错误保持原处理。检索与设置列表复用同一权威 |
| 工作台投入与处理 | `backend.memory_app.workspace_intake.WorkspaceIntake` | HTTP绑定传入解析后的body；负责获取、处理、租约续期和结果落盘，音频/生成/链接分别调用所属模块；远端投入复用 v2/privacy 按实际用途检查全局设置与私密项目，领取租约前拒绝、发送前复查，回执保存 global_setting 与 generation/mode 修订 |
| 可选材料分析与正文证明 | `v2.material_analysis.run_analysis/read_document_analysis/read_document_analysis_sources`、`v2.source_sections.analysis_body_for_item` | organize@2先计划，容量足够发送全文+重点段；material2超容量接统一文本准备，正文与独立评论不混合。主claim证据限定重点段，时间锚按实际完整原件坐标核验。发布沿原确认事务，独立来源owner只读重建生成/区段证明；缺真实容量、撤源、配置变化或压缩无法保真均失败。material1及旧organize1保持 |
| 文本上下文准备与回查 | `v2.context_preparation.prepare_context/read_context`、`ContextPreparationInput/ContextSpan` | caller提供真实净输入/输出容量、不可压缩任务条件与重点原文、可压缩来源范围、reader/guard/合法Turn adapter；不越过隐私、修订或回执边界。map/reduce/focus完整提示词逐次计量，保留完整结构及省略目录，回查按来源/坐标去重。material2已接；WorkspaceQuery.ask_budget继续动态召回，insight_generation._prepare_material_input继续实际aux预检。它们若需语义压缩，应显式适配并注册新caller版本，不静默改变compose30/extract6 |
| 整理稿层提取 | `backend.memory_app.v2.layers.summary_of` / `facts_of` | 摘要返回正文与原始 Unicode 半开坐标，兼容旧标题后首段及 CRLF；事实返回关键事实列表正文，原件证据继续取 draft/source_refs，不混用坐标 |
| v2 自动入库与核对 | `v2.auto_confirm.process_and_confirm`、`v2.layers.is_verified/mark_verified` | 复用已装配投入与确认领域；重入不重复模型/文档，场景通过旁路继承；核对用独立 v2_verifications 或历史 user_edit 推导，不改工作项。确认中断按原冻结操作恢复，v1 process 仍只到 ready |
| 工作台审核与入库 | `backend.memory_app.workspace_review.WorkspaceReview` | 草稿乐观修订、确认入库及认识提取；复用WorkspaceConfirmation、LegacyIntakeReview和修订级提取服务 |
| 工作台搜索与问答 | `backend.memory_app.workspace_query.WorkspaceQuery` | 搜索可见性、预览冻结、逐次授权、消费与回执；每应用实例独占有界预览表和锁，不能提升为进程全局 |
| 工作台逐层重排 | `backend.memory_app.v2.reranking.layer_reranker` | `WorkspaceQuery._prepare_ask` 注入 `ladder`，复用 `configured_adapter`、`HttpReranker`、`embedding_request(..., purpose='rerank')` 回执。默认 `rerank@2` 按实际成本准备有限评分片段，输入独立限制6000，不固定前12条；送评编号全部具有有限分数后按原排名40%/模型排名60%融合，未送评保留原序。Turn 冻结版本，调用前后核对来源、私密、遗忘、场景及片段坐标；首个失败关闭本轮余层，未配置与只读路径零调用。旧 `rerank@1` 固定候选数为历史版本；真实效果及边界见 `docs/rag-pilot.md` |
| 工作台记录操作 | `backend.memory_app.workspace_items.WorkspaceItems` | 记录创建/查询/状态修改，复用ProcessingLease的所有权检查；其他服务显式传入同实例 |
| 认识 Turn 能力装配 | `backend.memory_app.turn_installation.install_recognition_turn_capability(registry, session_store, application_state)` | memory_app 在应用 state 注入安装器，api 只调用注入入口；注册共用工具的远端与本机能力，保留 authority 的终态投影和 routing 返回值。验证：`tests/memory_app/v2/test_turn_installation.py`、`tests/memory_app/test_turn_integration.py` |
| 认识上下文修订校验与时钟 | `backend.memory_app.packet_verification._verify_packet_current`、`_now` | app 与 Turn 安装器共用；逐条验证认识仍获授权且 revision 一致，保持 app 原名导入兼容；模块导入不初始化 ASGI 应用 |
| 工作台生成与音频能力 | `workspace_generation.py`、`workspace_audio.py`、`workspace_links.py` | 原分段/证据、音频转写检查点和安全链接获取的实际归属；媒体适配器直接调用audio，不能反向导入workspace路由 |
| 公众号正文提取 | `workspace_links._WechatArticleText` | 仅 mp.weixin.qq.com 提取 #js_content，复用 _HTMLText 脚本/样式过滤；缺失或空正文拒绝，原 DNS 固定 IP、内网/重定向等安全规则保持。离线夹具真实 HTML 摘录并标注来源，真实文章验收经用户豁免，实时抓取仍受微信验证阻碍 |
| 产品API领域路由 | `src/backend/api/routes/product/__init__.py` | 只组合领域router并保留重叠路径顺序；新代码直接导入documents、memory_import、memory_export、settings等实际owner。rebuild.py仅保留显式兼容导出，外部/api/rebuild路径保持 |
| 产品HTTP/仓储/文档权限 | `src/backend/api/routes/product/http.py`、`repositories.py`、`document_visibility.py` | 仅放跨领域实际复用的输入输出、构造与权限能力；业务handler归领域，不往通用模块堆积 |
| 精确条件读取 | `SQLiteStructuredRecordStore.list_matching(collection, **fields)` | 工作台查询、发布资格、租约恢复；参数为顶层字符串字段，SQL绑定值，不接受自由SQL |
| 桌面请求会话 | `apps/desktop-electron/src/desktop-session.cjs` 的`currentSessionForRequest` | 文件、PDF、语音、视觉、LineMap、资产导入；每次请求取新secret，校验实例/origin，不能缓存旧凭据 |

## 登记与验证

### 依赖方向

- 静态导入收集：`tools.python_imports.collect_package_imports(path, source_root, package)` 返回目标包的导入行与模块名，供结构体检和反向依赖预算共用。仅依赖标准库，按 Python 源码编码解析 AST，覆盖父包、相对及多别名导入和嵌套作用域；目标子树的 `from` 保留基模块名。非法源码或相对层级越界直接报错，动态导入与运行时属性不在范围内。验证：`tests/tools/test_python_imports.py`、`tests/tools/test_structure_audit.py`、`tests/backend/architecture/test_reverse_dependency_budget.py`。

每个完成的公共能力在此登记实际入口、调用者和使用限制；实施进度与验收结果统一记录在`notes/task.md`、`notes/architecture-reviews.md`，不另设并行执行计划。

### 2026-09-30 新旧审核的文档来源权威

认识长稿的 HTTP 编辑、审核和 Markdown 修改共享 `memory_app.app._recognition_body_limit`，声明长度与流式读取使用同一预算。预算按领域 `MAX_CONTENT_CHARS` 及 JSON 转义上界计算并保留元数据空间，正文仍经原领域校验；其他 API 维持原请求上限。此能力只决定入口载荷大小，不参与业务路由或来源授权。

## v2 与 shared/ui（重构新增，执行者按任务登记）

| 能力 | 入口 | 调用方与约束 |
| --- | --- | --- |
| 私密范围与外发开关 | `backend.memory_app.v2.privacy.is_private_project/set_private_project/privacy_revision/egress_allowed` | v2 共用入口；项目状态存于 `v2_private_scopes`，计数存于 `v2_privacy_state/default`，同事务 CAS 写入。取消私密保留 false 记录以维持修订单调增长；全局开关读取模型 public 配置，ASR 使用 enabled。SourceEgress 复用项目判断与计数校验，原来源 payload 不变。验证：`tests/memory_app/v2/test_privacy.py` |
| 私密事务联动 | `backend.memory_app.v2.privacy.set_private_project_in_transaction` | 项目 PATCH 在自己的事务内复用私密写入，项目、私密范围和计数一并提交或回滚；外部单独设置仍使用 set_private_project。验证：`tests/memory_app/v2/test_projects.py` 的过期写入与事务回滚测试 |
| v2 与工作区装配 | `backend.memory_app.workspace.WorkspaceDomains`、`backend.memory_app.v2.install_v2_routes` | install_workspace_routes 返回六个已构造的领域实例，app 保存于 state.workspace_domains 并传给 v2；v2 仅在 default 文档 namespace 安装，其余记录日志跳过，不重复构造工作区服务。验证：`tests/memory_app/v2/test_projects.py`、`tests/memory_app/test_workspace.py`、`tests/memory_app/test_workspace_confirmation.py` |
| 项目与场景旁路 | `backend.memory_app.v2.projects.install_project_routes/assign_scene/scene_of` | 项目 GET 幂等发现旧记录并确保 inbox/me；POST/PATCH 遵循项目契约与 CAS。场景用 `v2_scene_assignments_<object_type>/{object_id}` 兼容安全 ID，scene_of 返回 `{project_id, scene}` 或 None；assign_scene 的 if_absent=True 在同一事务内仅补缺失归属，保留已有人工选择及旁路修订；四类对象隔离，原对象修订不变。验证：`tests/memory_app/v2/test_projects.py` |
| 范围标签与意图 | `backend.memory_app.v2.intent.parse_scope_tag/route_intent` | 行首或行尾范围标签解析为项目名称、场景、清理后的正文；兼容 LF/CRLF。文件/链接、灵感、干活、问依次匹配，无命中返回 remember；前端手动选择的保持规则由 Composer 管理。验证：`tests/memory_app/v2/test_intent.py` |

| 暖纸共享组件 | `src/frontend/src/shared/ui/index.js` | 导出 DESIGN §7 的 18 个组件；Shell/ProjectSwitcher/Tray、Composer/Receipt/InsightChip、LayerBadges/LadderTrace/FocusPanel/SourceDraftView、StatusDot/ProgressDots/LayerTabs/FilterBar/Row/Breadcrumb/Switch/Icon，另有 S2 的 Button 四种可点样子。调用方持有项目、任务、输入和领域状态，组件只展示与回调；统一使用 styles.css token 和 lucide-react。手机全屏面板按用户 A 裁决覆盖托盘并在关闭后恢复，FocusPanel 支持 Escape、焦点约束与返回。验证：`tests/frontend/shared/ui/` |
| 原文选句与高亮 | `shared/ui/sourceEvidence.jsx` 的 `selectedSourceEvidence/SourceHighlight` | SourceDraftView 复用 DOM 范围和逐字正文校验；坐标有效时精确定位重复片段，旧无坐标输入保留首个匹配。只生成证据坐标与展示，不写业务状态或发请求。验证：`tests/frontend/shared/ui/sourceEvidence.test.jsx` |
| 编辑冲突展示 | `shared/ui/DraftConflictView.jsx` 的 `compact` | SourceDraftView、DocumentMarkdownEditor 与 Library 的认识编辑共用少字三方展示；调用方持有原基线、本地字段、当前版本与明确选择，选择后另行保存。认识正文和条件沿原字符串字段展示，关闭或切换使旧读取失效。验证：既有冲突组件用例及真实文档、认识双页面 CAS 与选择后保存。 |
| 按块排版编辑 | `shared/ui/RichMarkdownEditor.jsx`、`richMarkdown.js` | 一个ProseMirror内核做块内编辑，原字符串及分隔符保留，只序列化实际改块；CRLF/CR/LF坐标对齐。未知语法原样阅读或源码，待办只编辑文字，唯一可见事实才定位。复用Icon/token，三入口共用；验证：22篇样本及richMarkdown/editor测试。 |
| 文档编辑会话 | `shared/ui/DocumentMarkdownEditor.jsx`、`WorkbenchDraftPanel.jsx`、`WorkbenchOutcomePanel.jsx` | 工作台整理稿、资料库与成果共用既有 PATCH/expected_revision 及 DraftConflictView 三快照；按用户、目标空间、项目和文稿恢复浏览器未保存正文与原始基线，成功保存按对应内容清除。调用方持有真实 document/readonly/scope，评论继续核对正文与修订。SourceDraftView 的 renderedEditor({locateFact}) 显式替代右列；验证：真实 HTTP/CAS、跨面板和跨页面、浏览器重开、冲突选择及等待中新编辑保持。 |

| 进度托盘读模型 | `backend.memory_app.v2.jobs.install_job_routes` | `/api/v2/jobs` 按项目汇总 workspace_items、recognition_tasks 和 v2 干活回执；复用待确认来源、get_task_status/task_receipt纯读状态，按保存检查点显示进度，完成任务保留24小时；关联任务去重、线程/项目漂移拒绝。目标为工作台thread/turn或真实document，无文档旧任务落整理稿列表，原记录不修改。`v2.external_watch` 通过旁路记录观察外部进展序号，连续 5 分钟无进展时投影 `idle_minutes`。验证：`tests/memory_app/v2/test_jobs.py`、`test_workbench_remember.py` |
| 唯一应用路由与项目控制 | `src/frontend/src/AppRouter.jsx`、`App.jsx` 的 `AppContent` | 新 Shell 统一项目、导航、头像与托盘；兼容所有旧视图，项目来自 v2/projects 并安全读写 hash/localStorage，轮询处理中 1.5s/其余 15s、取消过期请求。旧无项目 pending_memory 保留全局入口，临时展示状态不持久化为项目。AppContent 复用旧页面分派与权限门禁，pet 初始窗口归属保持。验证：`tests/frontend/appRouter.test.jsx`、`webEntry.test.jsx` |
| 认识任务深链 | `RecognitionWorkbench` 的 `embedded/initialTaskId` | 新壳隐藏旧项目选择，按项目与完整 hash 重建编辑会话；托盘原始 recognition task ID 复用 loadTask 与 acceptTask 进入结果窗及进度轮询，不冒充旧 TaskDetail 的 task_ref。独立旧页面默认入口保留。验证：`tests/frontend/appRouterPages.test.jsx` |

- T5.2 伙伴与待办：v2.todos.TodoService复用LibraryRead可见性与layers.todos_of，/api/v2/todos提供当前待办及事务CAS完成/恢复，状态只在v2_todo_state、不改整理稿；v2.stats.record_activity提供失败不影响主操作的旁路事件，week_stats按北京时间半开周统计；CompanionPage复用companionApi聊聊/专注和shared/ui，安排与回顾用v2接口，旧面板深链保留。验证test_todos.py、test_stats.py、companionPage.test.jsx、companionApi.test.js与appRouter.test.jsx。
