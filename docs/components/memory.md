# 记忆领域与资料库

[能力索引](../../COMPONENTS.md)

- 检索字段与角度（2026-11-06，M2–M7）。`v2.indexer.FieldQuery` 统一读取原文字段、分块、向量及材料角度投影。`WorkspaceQuery` 继续复验当前资料权限，再用版本化规则完成排序。情境包与项目角度分别复用既有模型请求和纠偏入口，资料修订与隐私变化参与复验。

- 逐部分纠正与原件来源（2026-11-05，G10）：`RouteCorrections` 安装到原工作台，`RouteExamples` 经 `route@5` 将最多三份有实际来源资格的样例送入冻结输入。`RouteCorrectionPanel`、`routeCorrectionApi/Journal` 复用原 `FocusPanel`、`Row` 与用户空间存储；`GroupedRememberReceipt` 使用原原件回执和重试。`RouteOriginalBinding` 在原件出生事务保存实际父轮、子轮、输入与lineage，`product_snapshot` 只读原生来源，复用结果保留原执行身份。`SourceEgressService(actual_records, reader=...)` 和 `recognition_service(..., source_owner=actual_records)` 保留实际owner及同库活动读事务，供缓存失效、召回、目录、归档、提炼、MCP提议与人工确认共用。个人来源与普通服务器Audited owner已验证；共享来源、动态审批及实际提供方范围按任务记录登记。

- 资料库人工合并（2026-11-03，G15）：`LibraryMerges` 沿原 `RestructureProposalService.capture/save/review` 保存合并预览，采用后输出仍为pending；`InsightMergeReview` 供逐条审核和详情共用，真实目标下钻、逐编号回读与未受理取消沿原owner。`recognition_service(..., source_owner=actualrecords)` 在同一实际事务借读源资格，默认调用保持；完整来源、CAS与人工批准的整合范围见任务记录。

- 资料库资格与计数（2026-11-03，G15）：`LibraryRead` 提供认识实际归属、namespace、can_write和can_edit_insight；`reviewInsightAccess` 对详情与409回读作相同校验，`libraryNeighbors` 按实际来源处理同名对象。`reviewShortcuts` 保留输入、组合输入、修饰键、对话框及忙碌限制；`read_usage_count` 从原计数与事件读取可核使用次数，不将初始化或传播显示为使用。`compareDateValues` 按实际时间排序，供备份时间线使用。

- 资料库读取恢复（2026-11-03，G15）：`LibraryTools.MemoPanel` 与 `VersionHistory` 直接重读原API，按实际请求生命周期保留等待和失败状态；`libraryNeighbors` 保留未过滤列表的实际项目，`InsightLinks.onOpen` 向父层传递归属。跨根来源、编辑资格与真实使用次数沿实际owner读模型接入，页面验证范围见任务记录。

- 原生记忆接入（2026-11-03，G14）：`native_mcp` 复用官方MCP SDK的Streamable HTTP和原七项记忆工具，以独立受限设备凭据或OAuth PKCE绑定真实用户空间；`native_mcp_human` 的单次人审凭证绑定设备、对象出生身份与修订，在原确认事务内消费。`ExternalMemoryAccess` 复用设置行、原连接和人审入口，桌面形态显示服务器条件。默认前端构建同时生成官方Apps SDK卡片。个人领域、OAuth及非法输入检查已完成，完整共享与真实远程客户端验收见任务记录。

- 自动灵感（2026-10-25）：`v2.automatic_inspirations.AutomaticInspirations.run_due` 复用原 `DailyJobs`、用户空间和 `extract@7`，默认北京时间 09:00 按同项目、同场景选择一组一至三篇合格文稿，可在设置关闭或修改时间，结果继续待人工确认。`inspiration_schedule@1` 保存日期、限额、选材与正文去重规则，日期 CAS 保留当日唯一任务；已进入提炼的输入及失败、未知结果保持，恢复只读真实 APPLIED 结果。`retry@3` 通过实际传输重试和结构化 wire 上限限制自动发送，默认重试策略保持。设置开关、来源资格及原日槽在实际发送与提交前复验。任务读模型通过原进度列表及小熊提示，使用真实项目导航、未读及 attention 字段，已读不确认认识；没有实际项目的空日槽保留内部状态。测试、构建和运行验收按用户要求跳过。

- 灵感提炼（2026-10-25）：`v2.inspiration_extraction.extract_inspirations` 在用户选择一至三篇精确修订文稿后，复用 `MemoryTurn`、真实辅助模型预算和 `RecognitionService.propose_in_uow` 提出最多五条待确认观点。`extract@7` 仅由主动入口显式绑定，默认 `extract@5` 保持；引用逐字核验冻结 Markdown，解释、只读推荐问题和出处存于旁路。候选仅引用实际证据文稿，后续认识资格与外发继续回读真实生成结果及完整输入来源；人工编辑保留出生证明，隐藏不再匹配的解释。`InspirationExtraction` 与 `InspirationDetails` 复用 `FocusPanel`、`Row`、原确认动作及精确历史正文读取；隔离资料检查对缺失生成证明的认识显示不可核验条目。测试、构建和运行验收按用户要求跳过。

- 引用去向（2026-10-25）：`v2.citation_refs` 在回答使用事件及成果交付事务中追加冻结对象修订，成果只采用最终 `evidence_refs` 与真实输入、读取或草稿操作证明的交集；来源下钻汇总本项目仍存在的对话并显示修订变化。`UsageStorage.record_usage(on_recorded=...)` 提供提交前回调，成果派生记录沿原事务 savepoint 与管理员归因，引用失败保持原交付流程；前端 `CitationUsage` 复用 Row、Icon 和既有对话导航。本次按用户要求只做静态审查。

- 认识依据（2026-10-25）：`LibraryRead.verified_document_facts` 共用于整理稿下钻和待确认认识依据，按当前稿唯一事实、冻结事实唯一性及原文坐标逐字核验；`insight_evidence` 汇集真实来源稿，以纯策略 `evidence_pick@1` 按词重合与文稿时间选取最多三条。读取保留本机私密范围，不调用模型；界面复用 `Row` 与 `OriginalText` 打开对应原件并高亮。测试按本轮用户要求跳过。

## 公共能力调用入口

候选与认识的适用条件统一调用 `backend.recognition.normalize_conditions`：复用领域既有校验和首尾空白规范化，拒绝无效类型、空项、超长项与规范化后重复值。模型请求在副作用前校验，领域保存仍复验；不复制一套 HTTP 专属条件规则。

### 2026-09-29 旧审核可靠性复用

- `LegacyIntakeReview.list` 使用 `list_matching` 读取当前项目；四种确定的来源/文档绑定错误投影为 `projection_error=true` 的白名单故障项，不读取或返回其他项目内容，不修改持久状态。单项读取、保存与确认继续严格校验。

### 2026-09-29 旧审核修订保护与列表读取

- 旧审核HTTP写入要求`expected_revision`和`expected_document_basis`（明确无文档时为null，字段缺失不是null），确认另带逐字`expected_markdown`。复用`WorkspaceReview.expected_revision`与`workspaceApi`错误解析；409使用`draft_revision_conflict/current`。已确认投影使用冻结正文，Document后续修改从成果文档入口查看。

- `LegacyReviewReadIndex`只在一次列表请求内复用document/job/completed-read关联，单项读取创建独立实例共用选择规则；惰性加载、跨项目及归档文档参与歧义检查，capture仍经仓储严格get，不跨请求缓存。它属于旧审核读取领域，不是全局业务中转。

### 2026-09-29 认识适用条件与问答预算

- 问答 `sources.excerpt`为实际发送的冻结正文摘录、完整条件和来源身份/时间说明，`conditions`显式携带认识元数据；`windows/start/end`仍只定位原正文，条件与来源说明不计入正文偏移。预览后认识修订继续触发旧快照拒绝。

- `excluded_sources`最多20条，解释已授权且正文匹配的认识因完整证据预算不足、精确冗余或来源说明不完整而未被采用，不含正文；预览、无匹配反馈和最终结果一致提供。`Workspace`内纯展示`ExcludedSourcesNotice`在预览与回答复用，不引入全局路由或存储状态。

### 2026-09-30 新旧审核的文档来源权威

- 旧分支要求固定review identity、同项目、confirmed、准确文档及确认修订、确认前基线、冻结正文和来源引用一致。已有文字/视频定位允许同一来源多个片段，多来源身份歧义拒绝；`workspace://`仍走原路径，不能借旧分支绕过工作项校验。

- 这是来源可核验性，不直接授予外发许可。无策略的来源默认允许，单条私密和项目私密阻止外发；旧非空用途策略保留兼容限制，认识继承全部上游限制。快照冻结确认、证据记录与私密状态修订；文档后续编辑或归档保留历史证据，明确撤权使旧快照失效。

- 认识当前资格：`RecognitionService.list_recognitions/get_recognition/retrieval_entries/list_questions` 共用已有递归来源核验。DTO `state`保留记录值，`effective_state/status`显示当前资格，`evidence_eligible/evidence_reason`解释证据，`authorized`只表示当前可用认识资格，不代表事实为真或外发许可。历史导出仍读取原记录。当前资格读取使用一次只读快照和请求内缓存，不使用写事务；storage尚无公共只读快照入口，目前该细节集中在服务中，第二个实际调用者出现时再向存储层收敛。

- 候选生成输入：`RecognitionService.read_candidate_experiences`在同一只读快照中调用既有递归证据核验并返回所选经历，供生成前置读取使用。来源外发许可仍走SourceEgress，领域提交继续复验；不在模型调用期间持有数据库事务。

- 未解决的迁移证据：`backend.recognition.import_evidence.unresolved_import_evidence`读取既有导入回执的scope、mapping和issues，供领域资格与导出投影共用。导入回执是持久依赖，不作为普通日志清理。新导入只重映射精确匹配引用；历史错误归一化记录再导出时依据原bundle逐引用保留未解决身份，合法引用和数据库历史不变。

- 候选成功生成出处：`RecognitionService.propose(..., generation=...)` 在同一候选事务中保存严格五字段的初稿出处。HTTP仅从本次模型返回的配置身份及服务端ID/时间生成，create/edit/review都拒绝客户端赋值。编辑沿用原有initial_content/initial_conditions保护，发布通过candidate.recognition_id追溯；历史缺字段返回null。本地成功生成出处不等同失败尝试账本、网络恰好一次、事实核验或跨项目完整恢复。

- 认识来源说明：`RecognitionService._qualified_recognition`在既有只读递归资格核验中收集`source_evidence`，最多256条精确Experience修订、64KiB紧凑UTF8 JSON。只输出类型、ID、修订、provenance种类/核验状态、发生与记录时间、成果及业务结果状态，不复制来源正文或actor。上限与异常通过`source_evidence_complete/reason`表达，不改变`authorized`、持久化状态或历史导出。共享格式化入口拒绝不完整或畸形投影；旧手工适配输入完全缺字段时明确核验状态未知。

- 问答证据预算：`WorkspaceQuery`私有`_recognition_evidence_basis`只比较当前项目中完全一致的正文、条件、直接来源、修订、资格、来源说明和冻结节点/许可；一次选择中相同证据只占一份预算。保留原记录，`excluded_sources`带`duplicate_recognition_evidence`及代表记录ID/修订；整体预算不足统一为`recognition_evidence_budget_insufficient`，来源说明不完整为`recognition_source_evidence_incomplete`。解释列表仍最多20项；前端`ExcludedSourcesNotice`供预览和回答复用，也识别旧条件预算原因。

- 初检候选：仅显式冻结 `retrieve@10` 时，`WorkspaceQuery.collect_initial_candidates/collect_initial_remainder` 沿同一检索owner限制上层初检与同查询L0补查；默认 `@9` 不变。`v2.initial_answer` 只负责严格已确认L3单槽直述的准入证明、当前owner重验及最终值/引文核对，不是通用语义充分性服务。`workbench` 冻结路由原因，`agentic_rag` 复用真实初检窗口，满足门槛才在首次decision前早返；两轮回答与原生调用/用量计量保持。只含L0的事实、不支持语法或字段不完整继续调查，见 `docs/agentic-rag.md`。

- 原文候选：显式 `retrieve@11` 同次收集四层；`v2.raw_answer` 只验收完整L0中的有限属格直述及逐槽抽取合同，`v2.raw_fast_path` 复用原生生成/来源guard并保留拒收成本，接受后沿正常计划保存与回执发布单轮冻结结果。`answer_proof` 与内核回执投影独立选择 `raw-answer-v1` 证明；失败复用实际检索进入旧调查与两轮回答，不借旧复审标记证明单轮输出。默认策略与 `@10` 不变，冲突范围仅本次检索记录，见 `docs/agentic-rag.md`。

- 通用候选：显式 `retrieve@12 / compose@36` 复用四层初检，`v2.evidence_answer` 处理同轮需求/声明/风险合同与出处、日期验收；`v2.evidence_fast_path` 读取正常来源和确认owner、保留全部尝试归属，并发布独立冻结的 `evidence-answer-v1`。语义覆盖仍由模型判断，缺失或风险回原调查并复用真实窗口，候选文字不作证据。证明、回执和报告分别选择实际发布输入，默认 `@9/@34` 保持，详见 `docs/agentic-rag.md`。

- 日期复核候选：显式 `compose@35` 沿用34的两轮模型合同和calendar3守卫，以共享纯投影纠正已有合法计算引用的分类错误；不能确定换算时保留有据原句并说明限制。`compose@36` 另核对同ref、原文日偏移与完整合法结果绑定的记录锚解释，仅给算术参照位置资格。原模型结果不变，执行与proof复算同一派生结果，固定诊断码不记录输入内容。默认仍为 `compose@34 / retrieve@9`。

## v2 与 shared/ui（重构新增，执行者按任务登记）

- T12.5比较提炼：`policies.extract@2.prepare/decide`经get调用，`comparative_insights.public_projects`复用ScopeOverviews.current；`insight_generation`冻结近邻与项目清单并在实际wire/写入复验事实，重复材料只提支持建议。`inbox.file`沿既有事务实现显式跨项目确认，`RecognitionService.stage_experience(copy_from=...)`及`experience_origins`保留来源身份/修订，后者只校验来源事实，不充当外发授权服务。

- T12.5来源复用：`source_evidence_refs`原样承接三种既有引用解析及READS，`research_sources`保留re-export；`SourceGraph`按完整用户/项目/类型/id压平新产物来源，`product_draft_dependencies`读取真实已登记请求、结果与读取证明，`SourceEgress`保留当前领域资格和只读事务局部闭包复用。`ReadControl`复用既有锁与许可复验，在真实发送批准时绑定原件及配置；不缓存跨请求授权，不持锁覆盖整个网络调用。

- 内部任务召回：`v2.task_recall.TaskRecall`复用`WorkspaceQuery`和翻书选择，`ReadProvider`保存不含正文的修订证明；`research_reads`从真实完成结果核引用与来源闭包，本项目走原`source_egress`，个人画像走原`style_sources`。`retrieval_models.retrieval_authority`将父任务已读来源的资格复验接入派生 embedding/rerank 的原传输边界，嵌套范围保留外层并在退出还原。正式`final_for`草稿链与20项来源、修订、条数和传输控制通过；旧中间草稿后续规划的输入预算限制单列保留，未改预算或事件投影。

- T2.5 文档经验抽取：`memory_app.document_recognition.ensure_document_experience` 固定文档修订并复用旧经验身份；`CANDIDATE_SOURCE_CONSTRAINTS` 共用来源安全提示。旧候选提取保持身份及人工审核历史。

- T2.5 来源生成守卫：`memory_app.generation_sources.generation_source_guard` 供原候选生成与 v2 共用，保留来源快照、配置和远端用途复验，不改变模型网关。

- T2.6 显式认识审核：`v2.library.install_library_routes` 的 confirm/drop 调用 RecognitionService，校验 WorkScope 与 expected_revision；禁止自动发布。自动确认和短认识函数的可选 on_error 仅传固定码，旧调用默认兼容。jobs 合并精确关联旁路并显示重启中断；前端 turn 映射已由 T2.7 接入。验证：`tests/memory_app/v2/test_workbench_remember.py`。

- T3.1 遗忘召回偏好：`memory_app.recall_preferences.is_recall_excluded(records, scope, recognition_id)` 统一读取旁路 forgotten；normal/cooled 不排除，scope 冲突沿用既有校验。认识检索、工作台问答、任务预览和未消费冻结包边界排除遗忘，恢复改回 normal，原认识/原件修订与 authorized 不变。显式选择通过 context_adapter 防御性过滤，旧包通过 packet_verification 复验；不改冻结任务内核。验证：`tests/memory_app/v2/test_forget.py`。

- T3.3 逐层召回历史基线（`rank@3/ladder@2`，当前默认见本页顶部）：`WorkspaceQuery.collect_candidates` 保留真实来源、条件、偏移与冻结基线，复用 insight_view 关联/场景及 summary_of；关键词或语义命中的认识均可扩展有效相关、支持与矛盾邻居。旧 `v2.ladder.plan_ladder` 按 L3→L2→L1→L0 上限（3/2/3/3）及词元预算选择，画像最多 2 且不计加权覆盖，普通邻居最多 2，矛盾邻居优先且不占普通名额，仍受总预算约束；达到 0.6 覆盖才停，细节问题实际达到 L1/L0。摘要优先认识所连文档，正文优先已选摘要文档，原文优先已选文档关联的工作区原件/Source；多文档场景按真实引用读取。候选以自身 scope 复验，三种正文坐标基底通过现有 coordinate_space 区分。旧行为由显式版本验证保留。

- T3.5 引用回答展示：`shared/ui/CitedAnswer` 接受 answer/citations/onOpenCitation，保留原 n 并识别 [n]/【n】，无正文标记时在末尾附角标；只有合法调用方提供真实定位回调时渲染按钮，当前工作台读取受阻时为只读角标。`LadderTrace.layers` 可提供实际发送画像数，兼容未传 layers 的既有组件使用；无回调显示只读引用条目，不制造禁用的定位按钮。验证：`citedAnswer.test.jsx`、`workbenchAsk.test.jsx`。

- T4.1 离线迁移演练：`tools/migrate_to_ladder.py --app-root <path> --dry-run|--commit` 读取已选定真实仓储权威，复用文档经验、发布、核对与场景旁路；确定性身份和重复运行不新增。干运行通过 SQLite 备份在独立 clone 执行，支持 Windows 长路径。报告只含类型/ID/状态/计数/原因，不输出材料正文；无可靠来源或未明确技能投影的记录跳过并保持原件。完整历史映射仍受阻，正式运行需用户明确批准。验证：`tests/memory_app/v2/test_ladder_migration.py`、`work/qa/T4.1/invariants.json`。

- T4.3 资料库只读投影：`v2.library.LibraryRead` 与 GET insights/summaries/notes/sources/drill 复用现有身份、资格、可见性、场景、文档和已发布来源；项目内列表和反查不写存储。R1支持GET sources/{id}/text原样全文与真实坐标、drill的document_id/source_id选择及候选列表；无冻结证据仍提供原件对象，window为null，唯一匹配事实才构造窗口。FixedQuestion传递持久化updated_at，_question_payload提供更新时间与evidence_count。`v2.layers.todos_of` 共用 facts_of 的围栏/小节/列表解析并读取当前待办。验证：`tests/memory_app/v2/test_library_read.py` 与旧层/认识/审核测试。

- T4.4 资料库动作：`v2.library` PATCH insight、POST forget、POST notes/verify 复用 edit_candidate/revise/set_preference/mark_verified，身份经 resolve_insight，项目与修订冲突按原领域复验；confirm/drop 保持。`mark_verified(..., expected_current_revision=...)` 可在事务内要求当前修订，旧调用不传时保持历史单调标记。links/收件箱项目转移仍缺明确契约。验证：`tests/memory_app/v2/test_library_actions.py`。

- T4.5 资料库前端：`features/library/Library` / `libraryApi` 复用四层列表、真实下钻及现有 v2 动作，请求按项目/场景/搜索隔离迟到响应；共同层级/筛选/行/面板均使用 shared/ui。`shared/ui/MarkdownBody` 复用 react-markdown，保留正文结构、阻止远程图片自动加载，仅真实唯一事实匹配可显示定位回调。R4 的 libraryApi.drill 可选 document_id/source_id 与 sourceText(project,id,{signal})供工作台直接复用；资料库全文请求按选择取消，备忘使用正式 evidence_count，收件箱只加 pending/active。验证：library.test.jsx、libraryDrill.test.jsx、markdownBody.test.jsx、appRouter.test.jsx。

- T4.6 资料库维护：`features/library/LibraryTools` 的 ProjectGroup/InsightMaintenance 复用 recognitionApi 与旧文档生命周期 API，项目键重建编辑会话、卸载后不应用请求结果。人工认识拆并保持来源/条件，删除须真预览/明确勾选，失败清除旧预览；版本复用既有 VersionHistory。共享 Row 的 opt-in readOnly 仅移除标题按钮，原调用契约保持。验证：libraryTools.test.jsx、library.test.jsx、rowReadOnly.test.jsx 与 atoms 回归。

- T6.1 采集分派：`memory_app.workspace_intake.SOURCE_READERS` 为只读类型映射，`WorkspaceIntake.acquire_source` 复用原媒体与音频函数；已有正文直接读取，检查点复用不调用 ASR。验证：`tests/memory_app/v2/test_intake_dispatch.py` 及原 workspace 模块。

- T6.2 有界上传：`WorkspaceIntake.add_file` 使用 1MiB 分块写盘，只有完整复制且解析通过才 CAS 建项；异常与取消删除本次创建的文件。`memory_app.app` 的 v2/files 使用同旧文件端点的 multipart 预算。验证：`tests/memory_app/v2/test_upload_streaming.py`；100MiB 请求真实超限，峰值测试不代表新容量承诺。

- R3 引用全文：Workbench按层读取drill或sourceText，画像固定me；CitationBody以Python Unicode坐标和完整回执quote校验全部窗口，失配不搜索替代位置。原件drill与全文独立，全文失败保留真实证据并重试。CitedAnswer可选citationHref提供原生导航链接与真实面板目标，旧回调按钮契约保留。验证：tests/frontend/workbenchCitations.test.jsx、workbenchAsk.test.jsx、shared/ui/citedAnswer.test.jsx。

- T4.4 原子收件箱归类：v2/inbox.py复用RecognitionService与场景/偏好服务；v2/transaction_records.py的TransactionRecords仅借用调用者事务给领域写入，不创建连接、不供资格读取，子commit不落盘，外层唯一提交。v2_inbox_filings按规范原条ID及source_revision防重放；场景建议共用query_terms，零分/并列为null，不调模型。验证：tests/memory_app/v2/test_inbox_filing.py（真实临时SQLite事务、回滚、别名/恢复/并发）、test_library_actions.py。

- T4.5 收件箱行：features/library/InboxFiling.jsx复用Row.trailing/libraryApi.fileInbox与inboxSuggestions，useRequestScope隔离归类迟到响应、ref阻止重复提交；Library的收件箱按原型为当前项目局部范围，领域读取/审核用inbox，归类目标保持当前项目，切回层级恢复项目范围。验证：tests/frontend/libraryInbox.test.jsx及原资料库/路由模块。

- T6.2收藏夹：`backend.api.favorites_discovery.discover_bilibili_favorites`复用原发现/分页/过滤和快照校验，内存对象存储不落盘；`v2/favorites.py`识别收藏夹、规范视频域名与分P身份并在借用事务中复用现有投入。Workbench原创建接口逐视频同线程回执、外层幂等/单条重试，前端读完整thread展示。验证test_favorites.py与workbench.test.jsx。

- T10.6周统计收口：v2.stats.week_stats单列forget_auto，读取by:auto的forget并兼容既有created_at；手动forget仍独立，cool/revive不计入。验证test_stats.py与test_auto_forget.py，既有自动事件不迁移。

- T11.4 整理Turn：`v2.organize_turns.OrganizeTurns`供WorkspaceIntake普通整理与workspace_generation视频分块共用；复用冻结Turn、SynchronousAIRuntime、发送前原件/隐私复验，以workspace_organize_steps旁路保存模型产物，处理租约与CAS保护写入；完成分块重用、未知外发结果隔离、领域校验失败允许显式重试。ProcessingLease续约使用workspace_processing_heartbeats，保持冻结原件revision。ModelConfiguration.complete_governed的purpose默认primary，整理显式aux；真实网关与合成transport同走内核回执。验证：test_organize_kernel.py、test_processing_lease.py、test_governed_generation.py及T2整理测试。

- T11.3 辅助记忆Turn：`memory_app.kernel.memory_turn.MemoryTurn` 复用现有内核，由`v2.memory_turn.MemoryTurn`注入产品隐私绑定，接收领域材料身份、幂等键和发送前复验回调；`generate`只提交aux Turn并保存校验后输出，`propose`以memory_propose effect调用原领域写入；`embedding_request`供连接排序复用同一调用回执。`v2.turn_requests`/`privacy.freeze_turn_materials`可显式选择embedding用途，默认generation保持不变。模型结果未知时禁止重发，已持久结果恢复不再次调用；正式认识发布仍必须由用户确认。认识生成的`select_insight_attempt`用既有执行token选择已知失败后的独立尝试，旧回执和候选ID保留；重试复验原冻结材料，其他执行者不得借用未完成尝试，未知远程派发不得因当前切为本地而重发。验证：`tests/memory_app/v2/test_memory_kernel_turns.py`、`test_insight_retry.py`及既有认识/每日整理/连接测试。

- 文档生命周期旁路：install_stats_routes/install_usage_routes向application.state注册document_record_activity/document_record_usage；旧文档路由调用已装配能力，保持归档统计和恢复权重，避免api反向导入memory_app。验证test_stats.py/test_usage.py。

- IMPORT-FIX：`shared.memory_sidecars.UsageStorage/record_activity`统一旧文档与v2统计、权重旁路写入；v2 UsageService保留认识解析与连接传播。`memory_app.privacy_policy`保存私密/外发开关原语，v2/privacy保留冻结入口；`recall_state`提供只读认识状态，v2/recall_preferences承担带统计的变更，旧路径兼容转发。`uploaded_media`复用原OCR和媒体限制，v2原模块指向同一对象；`workspace_contracts._empty_ask_context`供新旧问答共用。收藏夹命令接纳在`api.bilibili_favorite_batch_admission`，原runtime兼容导出，Effect执行与回执不变。

- IMPORT-FIX重基补充：WorkspaceIntake.with_items复用原构造类、runtime_root和传入models，供收藏夹在TransactionRecords内绑定同一lease/lock；消除favorites到workspace_intake构造反向依赖。文档路由缺少v2装配回调时直接复用shared.memory_sidecars，不漏写旧入口旁路。

- 离线记忆评测：`tools/memory_eval.py` 读取 `tests/fixtures/memory_eval/corpus.json`，在临时SQLite与合成资料上调用真实召回阶梯；固定播种事件时钟，不加载正式runtime或模型配置。`score_selection` 分开报告逐类命中、引用对象正确率、证据token、召回条数及拒答误召回；多来源/时间题按 `expected_evidence` 逐对象核对，长文按后半答案片段核对。阶段12前后对比复用此入口；验证 `tests/memory_app/v2/test_memory_eval.py`，基线 `work/qa/T12.0/baseline.json`。

- 真实公开 RAG 试点：`tools/rag_pilot.py` 在隔离目录播种公开 LoCoMo L0 session，复用真实 `WorkspaceQuery`、`EmbeddingIndex`、内核回答和 governed 按层重排；固定 12 题，比较关键词、本机向量及 DeepSeek 语义重排，保存逐题证据 ID、回答、盲评、耗时与真实用量。累计外部 wire 上限 100，关闭隐式重试，正式配置只读、凭据仅在内存重建。`--baseline` 只读复用原题并输出逐题差异，`--policy` 使用原策略上下文且显式传播 HTTP 工作线程；语义评分复用结构化网关，通过稳定候选 ID 严格验证完整集合。`docs/rag-pilot.md` 说明运行方式、非商业数据许可及与完整工作台、官方 Top-5 评测的边界；该工具需要明确授权付费调用，不能替代无网络的 `memory_eval.py`。

- T12.1 上下文分块：`core.search_and_recall.evidence_windows.split_evidence_chunks` 按400–800字保留原文坐标及末句重叠；`v2.contextual_chunks.select_contextual_windows` 共用查询词并保留最多三处互补证据。`v2.contextual_chunk_vectors.chunk_vector_scores` 复用现有向量缓存、retrieve与受管embedding Turn，每父资料独立命名空间，按项目/条目/修订/模型四键读取，检索不清扫，失效由写入口及每日维护承担；外接模式受外发开关约束，本机前台只现算问题，L1/L0 分块只消费后台缓存。后台与前台共用 `标题 + "\n" + 摘要[:120] + "\n" + 块正文`，摘要为空时保留标题和正文。验证：test_contextual_chunks.py、test_contextual_chunk_vectors.py及现有问答/阶梯测试。

- T14.3 缓存写入口：`core.search_and_recall.vector_cache_invalidation` 提供固定namespace、仅元数据父枚举及单事务精准target删除，不读vector_json、不创建不存在的cache；公开事务main路径或database_path定位缓存，内存库返回None。`backend.recognition_retrieval.cache_invalidation` 为兼容薄转发；原件投影支持当前/旧document_id，旧JSON Source显式注入非持久化vector_cache_path。

- T14.3 来源复验：`memory_app.source_egress.prepare_sources/invalidate_sources/_parent` 共用当前正式SourceGraph与worker证明资格，`v2.cache_sources` 转发同函数对象；`privacy_state` 仅提取既有项目私密事实读能力。`RecognitionService.cache_invalidation` 为可选两阶段产品依赖，应用、收件箱和重构写入实际传递；裸服务限自身/同范围，跨用户数据根分别持有缓存。

- T14.3 维护：`v2.cache_maintenance.CacheMaintenance` 注册既有DailyJobs的唯一embedding_cache回调，首次60秒、此后86400秒；模型0，只删除无资格/损坏来源/过期派生向量。验证：cache_maintenance、cache_product_sources、cache_write_projection、cache_original_write及领域cache_writes真实事务测试。

- T12.2 召回去重：`v2.recall_dedup` 提供实际证据二元组Jaccard与已有向量原始余弦，阈值0.8；`ladder.plan_ladder` 记录skipped_duplicate并继续选后续材料，保留refutes和同资料跨层。`cached_candidate_vectors` 只读匹配父修订/模型/单窗块身份，读取前后复验权限和父资料；SQLiteEmbeddingCache可选read_only不建表或修坏行，默认写缓存能力不变。T12.1块cache namespace/id函数共用。验证：test_recall_dedup.py、test_contextual_chunk_vectors.py、独立dedup_interference.json及相关阶梯/问答/缓存测试。

- T12.3 范围概览：`v2.overviews.ScopeOverviews.update/current` 复用MemoryTurn与来源权限，仅将完整当前scope的非私密有效摘要输入aux生成，≤300字概览经领域CAS写旁路；结构化input_revision绑定成员集合、归属/资料/item/私密/来源修订，不用hash。`navigation_candidates` 补真实L2与精确窗口，用概览排序，`WorkspaceQuery.validate_ask_plan`的overview_guard持续复验输入，关闭外发回旧检索。`Consolidation.run`每日更新项目/场景，仅输入变化触发；`memory.overview`模板与JSON schema空工具能力。验证：test_overviews.py、test_consolidation.py、test_product_turn_kinds.py、test_turn_requests.py及现有阶梯/问答/MemoryTurn测试；固定专项overview_navigation.json。

- T12.4 常驻画像：v2.profile.confirmed_profile 复用认识领域资格、SourceEgressService、实际记忆强度与token估算；完整有效认识修订及来源/隐私资格构成compose@1投影键，首次按强度排序，事务CAS复用稳定字节，≤600tokens并保留条件完整性。WorkspaceQuery与TaskDo共享此块，发送前validate_profile重验；干活通过冻结材料refs/来源闭包、v2_task_profiles和注入的reader将同块传给主执行者/管家/专家。回执保留画像来源身份供追问复验，ContextPanel复用persona分类行。验证：test_profile.py、test_ladder.py、test_ladder_budget.py、test_workbench_ask.py、test_followup.py、test_do_context.py、contextPanel.test.jsx。

- T12.11 版本化记忆策略：`v2.policies.register/get/override/parse_overrides` 统一登记13个现有接口的@1实现，纯模块只导入标准库与本包；`types.ModelPolicy.prepare/decide` 分离认识提示与模型输出解析，服务由调用方注入。`pipelines` 保留记住、问/做、主动学习的主步骤，remember显式冻结实际route依赖，ask_do显式冻结strength/place依赖。`kernel.turn_requests`装配可选policy_versions，`ProductPolicyRuntime`经四个薄super执行叶绑定冻结版本，覆盖批准工具、记录意图恢复、重新规划与专家唤醒并恢复ContextVar；已存缺字段产品Turn按历史@1，不改请求形状，通用Turn沿原选择。现有画像构建和画像消息、整理、路由、检索、每日整理均通过登记入口；TaskDo.initial在真实画像准备前绑定新请求版本，恢复仍使用原保存请求。工作台首次规则判断前捕获入口版本并延续到await、后台任务与SSE；TurnExecutionService.completed_intent仅为body一致的completed缓存复用保存意图，实际回放仍经原幂等守卫；每日整理入口绑定learn版本。整理与路由仅在旧请求身份及输入可信匹配后选其冻结入口，保留原缓存和实时校验。两离线评测支持重复`--policy iface=@版本`，退出恢复。验证：test_policies.py、test_policy_turns.py、test_policy_runtime.py、test_policy_entries.py、test_policy_product_replay.py、test_policy_extract_replay.py、test_policy_route_replay.py、test_policy_organize_replay.py、test_policy_task_freeze.py、test_policy_evaluations.py、test_policy_runtime_leaves.py、test_policy_front_freeze.py、test_policy_learn_freeze.py及test_memory_policies.py。

- T12.12 场景继承：`v2.policies.scope.v2` 在指定场景时允许本场景与未分场景的项目层，保留`scope@1`精确场景回退；WorkspaceQuery所有文档层及原件关联、认识与bookshelf使用同一登记判断。`scene_priority/prefer_scene_ties`只交换同有效分数的位置，本场景优先，原分数、其他分数位置和无场景顺序保持。只关联兄弟文档的原件不会因过滤后关联为空被当成项目层；me认识继续仅进入T12.4常驻画像块。离线评测支持文档/认识/题目scene注释并传入真实召回链，新增场景继承六题；验证test_scope_inheritance.py、test_scope_evaluation.py及相关阶梯/书架/评测测试。

- T14.2写时检索投影：`core/document_engine/retrieval_index.project_document` 与资料写入同事务，产中立条目、摘要和精确坐标分块；`core/storage_provider/source_retrieval_index.project_original(tx,id,project,revision,text)` 复用12个原件写接点，只接受显式领域参数。`source_mutation/invalidate_source/project_source/refresh_source` 在既有旁路DB绑定namespace/revision/incarnation，SQLite→file固定锁序，正文修改前失效，成功后只刷新自身token。三个派生集合document_retrieval_index/original_text_retrieval_index/source_retrieval_index不改原payload；许可始终按现态判断。

- T14.2索引消费与定点读取：`v2.retrieval_index.RetrievalIndex.prepared/indexed_entries/vector_material/hydrate` 读取条目及分块，修订失配丢弃并后台补算；向量校验只读对应父投影，最终命中读取真实正文并复验精确片段。`SQLiteStructuredRecordStore.list_projected/read_projected` 只允许固定metadata白名单，后者按绑定ID读取，保留原读lease和嵌套形状；`shared.document_visibility.from_repository(metadata_only=True)` 沿原发布规则投影资格，默认行为保持。`core.document_engine.markdown_sections` 与 `v2.contextual_chunks.select_indexed_contextual_windows` 复用原解析/排序算法。验证test_retrieval_index.py、test_source_retrieval_index.py及现有书架/阶梯/原件/存储测试；完整66题业务对象与原报告一致。

- T12.14情境方法：retrieve@2/compose@2经get分派，policies/method_situation按条件匹配与输入覆盖筛选；WorkspaceQuery、multi_query融合、ladder与budget复用原证据资格/去重/预算。method_context.prepare_methods/freeze_task_methods/frozen_task_methods为现有TaskDo与task profile reader提供v2_task_methods冻结旁路，ProductTaskPlanner实际wire单独加入方法块；画像字节与原事实保持。

- T12.14纠正：context_feedback.strike及GET/POST /api/v2/workbench/turns/{turn_id}/context-feedback按原项目、原轮已消费条目与精确修订写v2_context_feedback；do_context复用内核实际wire投影，未发送初始化材料不可划掉。ContextPanel复用Row显示补/×并隔离迟到响应。验证test_situation_methods/test_context_feedback/test_task_methods/test_method_evaluation及contextMethods；离线tools/method_eval.py，浏览器Q48。

- T12.6 有效时间：`v2/insight_validity.read_validity` 复用确认历史与取代事实，`close` 在原审核事务核对修订后闭合区间，`backfill` 只补缺失旁路。`WorkspaceQuery.filter_time_candidates` 冻结原问题日期，供主检索、重写和书架使用。`tools/backfill_insight_validity.py` 要求显式已有副本数据库。`_ask_receipt` 依据冻结的 `temporal` 和 `validity` 投影可选 `validity_label`，保留引用标题、引文和坐标。`CitedAnswer` 随引用显示有效日期，作答时未结束的区间标出这一时间基准。普通及已有回执沿用原形态。定向验证见 `test_temporal_receipts` 和 `citedAnswerTemporal`。

- T12.7纠正事实与使用明细：shared/memory_sidecars.record_correction在RecognitionService及context_feedback原UOW中CAS追加v2_correction_events，对象种类参与键；真实冻结wire/recognition_versions核before，画像不占引用编号，无历史wire不虚构事件。UsageStorage只为实际引用者追加最近64条at/kind与older_count，strength@1不变。

- T12.7积累与手动整理：v2/learning_events.events/checkpoint/complete_in_transaction读取现确认/整理/纠正事实，持久化增量与运行时间并同完成租约清零；DailyJobs复用原scheduler，trigger@2经get决定10分/7200秒/休眠cap，启动不整理，保留24h兜底。Consolidation.status/request及GET/POST /api/v2/library/consolidate复用原日期租约、同实例及jobs投影，GET只读，POST仍project_id→job_id。

- T12.7纠正冻结与依据：consolidation_events.corrections/validate复用SourceEgress当前资格和owner CAS；freeze_adapter只替原冻结材料load_text，v2 MemoryTurn可选caller-owned freeze_request默认保持。selected_source_count经正式snapshot/original_count只计候选所引event_ids的原件闭包；完整输入provenance用于追溯，不宣称全被引用。trigger@2/consolidate@2独立登记并切换ACTIVE，验证test_accumulation_trigger/test_consolidation_events/test_consolidation_manual/test_feedback_corrections/test_usage_events及相关领域、Library测试；tools/learning_eval.py双策略，浏览器Q50。

- T12.18事件底座：v2/signals.SignalService/PreparedSignal复用原SQLite事务与实际Turn/待确认认识资格，只持久化copy/view/stop编号、修订、时间和actor；公开接口禁止stop与正文，响应后safe_record失败仅记异常类型。enabled/cleared_at CAS隔离关闭及迟到写入，每日signals_rollup在同一事务把180天前事件并入按月计数并删除；管理员事实不计用户统计。合法rollup-UUID键通过payload的project_id/month保留归属，原记忆导出与外部选择不包含信号。验证test_signals.py40项及原daily3项；前端接线已完成，浏览器Q57待集中。

- T12.19只读统计：SignalService.report仅从已有修订、冻结请求、原调用回执与使用记录推算七项数字，返回编号、数字与固定枚举，不返回业务正文；关闭记录及清除时间前的事实排除。模型按真实完成调用用途归因，缺版本或来源证明保持未知；未应用的冲突AI块不进入正文比较基线。reask@1本机策略含600秒窗口与独立校准阈值，42对样例按15校准/27留出划分；登记与默认激活分次提交，未来producer接线随对应任务补测。

- T12.19离线工具：tools.signal_report.open_signal_copy拒绝正式根与相交路径，物理复制现有数据及WAL/SHM到临时分析副本，注入原authority/记录/publication读模型，JSON沿原codec；输入只读且前后文件名、大小、时间保持。原WorkspaceQuery/RetrievalIndex只读盘点不修索引，kernel_call_groups可选读取父轮真实不可变输入；默认owner行为保持。signal_report与memory_eval --replay共享输出保护，拒既有文件覆盖，复用原检索比较两版(layer,id)排名，零模型调用、不输出正文；未引用L0沿真实主调用/输入/回执/有序来源链核资格。冷投影、私密无模型基线及未来使用事实保持未知。验证test_signal_tools与原8caller；副本须静止一致，用户真实副本另需授权。

- T12.19认识打开统计补修：SignalService.report补读原UsageService实际写入的v2_usage_insight，保留旧document/recognition/candidate历史集合；不新增事实writer或改变报告七项结构。原RecognitionService发布到UsageService打开的真实链3项、关闭/清除准确cutoff与pending零写、原统计28项通过；用户模型和正式数据零访问。

- T12.15次日普通收集：Consolidation._collect复用outcome_corrections._root出生证明，排除已编辑成果及依赖它的候选、认识，避免以当前修订重建出生材料。原未编辑成果与普通文档的使用时间窗保持；test_outcome_consolidation_nextday的待确认/已确认两个场景、四原调用方及三精确导入契约通过。

- T12.20纠偏清单与决定：SignalReviews复用原七项事实与实际ASK历史输入，review@1经get选择每项目最多5项，首次展示14天并保留起点。批量决定同SQLite事务复读owner与设置CAS，关闭、清除及旧令牌冲突拒绝；丢弃重问保留原pairs并输出编号反例。完整后端141项分批、前端80项、构建及12契约已通过；T14.11实际停下producer待对应任务。

- T12.20明确纠正计分：learning_events只将有效用户confirm reask/stop沿实际ASK Turn、项目与时间资格计为signal-decision编号，复用原get(trigger)与幂等积累。丢弃、unused、admin、未知字段及跨项目不加分，关闭隐含记录不撤销明确确认事实；冻结与消费复用原Consolidation接点。

- T12.20问答反馈资格：signal_review_feedback.review_corrections/validate_review_corrections/review_key/review_feedback复用原ASK不可变请求、回答、主调用输入和completed回执r2生命周期；按原有序history_turn_ids有界递归祖先，并沿冻结compose及followup formatter整段核对实际wire。真实SourceEgress/SourceGraph、来源偏好、公开Turn CAS和全部祖先证明同时进入复验与缓存身份，before/after按review@1截取回答300字。只使用已有合法Experience和Recognition，不造原件；缺保留证明和跨Me来源延期，真实stop生产者仍待T14.11。交易复验沿原RecognitionService资格reader，无额外连接；22项已纳入最新88项相关测试。

- T12.20原整理消费者：Consolidation与consolidation_events.freeze_adapter把明确问答纠正送入原MemoryTurn冻结反馈接点，并在派发及提交前复验真实来源。候选、pattern和消费事实同一事务；混合旧纠正保留全部真实认识父，支持关系无法承载时产生待确认候选，显式确认后仍保来源闭包。关闭生成阻止额外overview调用，同日回放零新增外发。原消费正例1项与真实SQL回滚、来源撤回、重复目标、混合来源及未确认负例13项通过；前端80项、构建及12导入契约通过，浏览器待集中。

- T12.17 本机项目提示：`v2.elsewhere.suggest_elsewhere` 与注册的 `elsewhere@1` 只比较项目名、场景及经原来源/修订证明核验的概览文字；复用原词法相似度，私密只在本机计算，共享范围须实际读取授权，未知时不推荐。`ScopeOverviews.current_metadata` 复用原概览与只读来源索引资格，不触发概览生成或索引修复。原阶梯的词权重并集与覆盖度提取为 `policies.enough.coverage_terms/weighted_coverage`，阶梯与最终书架证据导航复用原数学，原 enough@1 与 trace 不改。原 Workbench 标签点击在目标范围新发同一句问，冻结结果GET不重算；版本当前仅由原operation闭包捕获。验证24新节点、11阶梯调用方，离线30项目提示样例及原72报告保持；默认激活与最终组合验收由root随后执行。

- T12.21 待补事实与 API：`v2.gaps.Gaps` 从完成 ASK 的原冻结请求、不可变模型输入、最新终态和公开轮次推导本机清单；`gap@1` 经 registry 选择，复用本机文字原语按场景合并、90 天过期。最终覆盖率沿原阶梯公式，校验材料编号、身份和精确引文，排除问题、历史及画像；证明缺失或歧义时保留既有结论。投影只存编号、修订和时间，问题原话按需读取，丢弃单独记录事实。`refresh` 注册到原 `DailyJobs`，通过独立只读 `WorkspaceQuery.local_coverage` 复查新资料，不调用模型或修复索引；验证当前资料后，在投影事务中复核设置、原轮次和 CAS。原 `kernel.receipt_projection.kernel_call_groups` 的默认关闭选项支持合法无模型无命中轮次，不改变既有读取默认行为。自动化和集中验收入口见 notes/task.md T12.21 与 Q64。前端复用 Composer 可选 draft/onDraft 保存本次会话内的项目草稿，handoff/onHandoff 一次切换场景范围、记住意图并聚焦；成功发送通过原回调清空来源草稿，失败保持正文与附件。

- T15.9 时效与搜索：rank@2经原registry/get选择，将过期认识排序权重乘0.5且保留召回；冻结时刻/策略及过时标记沿原画像和问答读模型复用。search@1在本地不足且时效问题时触发原web.search辅助Turn，复用ModelConfiguration与LiteLLMNativeWebSearchGateway；v2/search.supplement只追加预算内证据，WorkspaceQuery通过原WorkspaceIntake批事务保存被引用结果。每轮原搜索证明在普通材料读完后完整复验一次，MemoryTurn仍复验冻结请求与当前权限，空材料与直接调用保持。CitedAnswer沿既有标签token显示过时与网址域名。自动化结果及完整工厂未复验边界见task.md/Q65。

- T12.8材料绑定下钻：WorkspaceQuery.gap_materials复用原Document markdown/RecognitionService与SourceEgress来源闭包重建L3/L2正文和精确窗口，纯策略只经原领域owner构造prompt。kernel.answer_turns.gap_answer_input及原nested handle在网络前不可变绑定input_ref/route_ref/actual model_request_id；短锁/事务在wire前释放，缓存复验身份、失败/超时/缺历史binding不新发。multi_query.expand_gap_plan复用原aux预算槽与lower RRF，充分/空材料零aux，失败按原预算退回。验证新材料17节点分批、原8caller与3精确契约；ACTIVE/质量仍待。

- T14.5辅助记忆后台恢复：`kernel.provider_store_binding.memory_provider_store_call` 复验既有冻结 BINDINGS/CHOICES、原五字段 Memory 路由及当前模型，将原引用和缓存身份投影给既有 governed 调用；`MemoryTurn.generate` 只为普通 generation ON 接入原物理回执与自有严格租约。OFF、历史缺失、custom invoke、vision、embedding 保留原路径；UNKNOWN 保留租约，成功已结算才释放。验证新23节点按4/12/1/6分批通过、原5caller与3精确导入契约；原120000ms执行预算不变，跨attempt/full output/服务商暂存回执字段仍待。

- T12.16灵感只读投影（隔离检查点，未激活）：`v2.inspirations.collect_inspirations/resolve_inspiration/validate_inspiration` 从真实灵感轮次、原 ExperienceProvenance、归类连接及来源修订解析用户原话；候选编辑不改变原话。`scope@3`/`compose@4` 已登记，问的独立灵感层计入预算，充分判断保持原四层；引用沿当前项目原 drill URL 展示只读原话与码点，使用记录复用 UsageService。16 个非干活语义节点分批通过，原调用方 21 项与根补验 8 项通过，前端新增 11 项、原调用方 55 项和构建通过；新增灵感题 0/6→6/6，旧 72 题命中不变。干活冻结证明的 JSON 形状不一致、任务版本/资格及适配器循环依赖仍未通过，三轮修复后冻结，完整 T12.16 未完成、不切默认、不合入。上述辅助函数只作为已验证问答与下钻接点，干活适配器不可作为可用公共能力。

**历史策略登记（2026-10-11，默认切换前）**

以下条目保留各策略登记时的默认值、候选状态和验证范围，当前默认及能力入口见本页顶部。

- 原话抽取后作答候选（2026-10-11，未启用）：`compose@15` 首次仅用私有 `SourceQuoteExtraction` 逐已选来源抽取原话，`verified_quote_bundle` 校验编号、窗口及零缺口连续链，补足已选整行与坐标边界；出处校验不证明语义或抽取完整。第二次保留全部原资料、画像、历史及问题，以确定性替换的作答指令和低优先级原话数据生成公开 `AskOutput`。`answer_proof` 只读同轮冻结 capsule 重建两阶段输入及最终内容绑定；受管额度精确绑定该版本为 4，旧策略和默认 `compose@13/ladder@5` 不变。两阶段按各自实际 Schema 三种包装核预算，超额或失败不公开抽取结果、不裁资料、不隐式重试。

- 列举完整性候选（2026-10-11，未启用）：`compose@16` 完整沿用 @15 首提取指令、私有 Schema、来源、两次受管调用及冻结证明，仅在最终作答指令追加通用列举/比较规则，要求按独立物件汇总各项明确寓意与属性，局部歧义不排除邻近完整陈述。最终发送和 proof 重建均使用当轮冻结版本；默认 13/5、旧 15 输入精确重放及 6000 候选预算保持。机械控制不证明模型输出的语义完整性。

- 逐项原话覆盖候选（未启用）：`compose@17` 仅对既有 `ladder.multi_evidence` 命中的冻结问题，用私有 `CoverageOutput` 要求全部稳定整行单位恰一次，并精验补充原话后确定性生成公开 `AskOutput`。普通问题沿 @16 作答，旧15/16重放不变；两阶段按实际 Schema 核完整输入预算。出处和覆盖守卫不证明语义相关性或未提取内容完整性。

- 原话覆盖预算候选（未启用）：`ladder@7` 沿用 @6 来源数量和 80% 证据份额，将已知窗口的输入份额改为 1，上限 9000，并继续扣除原输出预留；未知窗口仍 4000。默认 @5 与旧 @6 不变，该候选不是同预算比较。@17 程序摘录按既有 `text_tokens` 和冻结 target 的 local512/remote7000 上限验收，超额整答失败而不裁条目；该上限独立于模型 wire 的 768。

- 可信上下文容量候选（2026-10-11，未启用）：`ladder@8.context_window(provider, model, base_url)` 仅对实际 HTTPS 官方 `api.deepseek.com`、默认443端口、无用户信息与参数、根或 `/v1` 路径及精确 `deepseek-flash` 返回产品总上限200000；provider 仅 openai/deepseek。其他路由与旧1–7均保留16000。`ModelConfiguration._generation_gateway` 将同一纯能力传给既有 factory，`generation_budget_limits` 与实际输入硬守自然同源，输出预留2000及各调用输出额度不变。@8选材仍沿@7，未实现动态资料量或启用候选。官方能力依据：<https://api-docs.deepseek.com/zh-cn/quick_start/pricing/>。

- 有限动态资料候选（已接线、未启用）：`ladder@13`继承12的完整向量seed、连续问答/对象解释及原活动约束；topic在每个真实原问题评分批次固定首探索参考，为较高分且含原目标主体新增陈述的完整表示提供互补探索资格。请求内`_semantic_rerank`分别核`candidate_id`引用身份与`binding.id`正文entry身份，再核query、scope、revision、坐标、scene、snapshot、完整excerpt/windows和真实原问题seed。辅助、未评分tail、变形表示及仅持久缓存恢复不能借用资格；跨层参考独立，refresh/deepcopy保持批次身份，snapshot剥私有字段，既有cache/public/payload保持。新通道仍复用parent-fit、来源、去重、post-fit增量及完整包装预算估算；200000含7000输出预留，不固定普通来源或窗口数量。分数和固定参考仅为可撤回相关性启发式，不证明所问属性、语义新信息或事实正确；collector外证据仍可能遗漏。旧12和默认保持，独立结构/factory/固定运输检查不计真实模型成绩。

- 有据声明候选（已接线、未启用）：`compose@25`复用24首事实与末逐位置审核Schema；`inspect_first_fact_draft`先全首硬核真实目录、原话、注释和引用身份，仅四类类型/支持/可核算日期问题派生程序诊断，原first不改；invalid位置必须correct或excluded，最终support/calendar/scope/render仍严格。query、builder和proof同源复算诊断及真实末消息，原24保持；有效整条正面日期才授权同计算记录的context精度说明。完整raw+diagnostics+Schema计200000总窗口和7000输出预留，首后重新准入，两primary四handle不增加。独立141结构断言与固定运输不证明真实语义正确，默认及公开接口/持久外壳/启动保持。

- 日期引用与稀疏首稿候选（已接线、未启用）：`compose@26`的`FirstReferencedFactsOutput`只保留真实facts及其余资料unreviewed范围；`inspect_referenced_first_draft`核出处后派生有限诊断，内部`first_fact_partition`仅适配旧资格守卫，不持久或发送伪造分类。`build_date_ref_catalog`与`resolve_date_refs`从当前冻结已发表计算绑定真实单元、坐标、句子、相对词位置和anchor；`reviewed_referenced_answer`逐声明重新核实际refs，整份来源注释不能授权另一计算。末轮按首位置采用/合并/纠正/排除，精确重复拒绝；子命题计划、否定与限定推断仍由模型审阅，程序不证明语义。query、proof和gaps共用原件及mapper，全部消息/Schema/diagnostics与7000输出预留纳入200000总上限，首后再核；两primary和最多四handle保持。旧13–25、默认、公开字段、外层存储和启动保持。独立107纯控制及固定JSONmode/临时HTTP验证不计真实准确率；同十二题真实记录仍为25/13的4正确、4部分、4未发布。

- 完整链动态召回候选（2026-10-11，激活前历史记录）：`ladder@14`在原collector中保存完整真实seed及现有连续关系链，只对有原问题主体的topic启用新发现通道；普通、duration和meaning沿13。`layer_reranker`复用单次6000完整JSON预算，分别绑定来源、私有完整表示与wire位置，首纯语义参考在装包排序前固定；完整表示实际评分与资格齐备才给该链新增信息资格。selector逐链parent-fit、去重、增量和实际预算准入；`project_sources`仅聚合已独立准入的同来源窗口，合并不携带逐链分数或资格。来源frontiers/公开trace与旧layers缓存形状保持，snapshot剥私有ledger，新缓存闭包不倒造fresh资格；无原主体普通重排及ordinary dedup保持13。200000总窗口含全部包装和7000输出预留，普通来源及窗口数量/宽度动态有限；6000重排预算独立。独审原三反例及返修保留，owner16、纯32、隔离工厂71和普通对照分别通过；固定评分/向量替身不证明真实语义，当时未启用或新跑12题，默认13/5/3/1保持。
