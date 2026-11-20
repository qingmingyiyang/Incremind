# 工作台执行与回执

[能力索引](../../COMPONENTS.md)

- 链接转写与网站回执复用原件状态、用途设置和当前账号边界。`MediaEgressReceipt` 核对原件修订与私密资格，保留选定转写服务后启用用途并重试同一回执。`PlatformLoginReceipt` 仅在网站明确未保存登录时提供定位入口，配置后可返回原项目、线程和回执。`WorkbenchReadModels` 从当前原件白名单投影实际字幕或转写服务，`mediaAcquisition` 显示该来源。小红书设置行的电脑命令使用当前公开根地址。[回执恢复](../../src/frontend/src/features/workbench/MediaEgressReceipt.jsx) · [网站登录](../../src/frontend/src/features/workbench/PlatformLoginReceipt.jsx) · [回执读模型](../../src/backend/memory_app/v2/workbench_stream.py) · [一页上手](../getting-started.md)

- 自动内容约束快照合同（2026-11-05，G15）：`automatic_constraints.AutomaticConstraintAdmission` 绑定已安装的实际 `ProjectConstraintInput` 或 `SharedProjectConstraintInput`，`collect` 仅返回未 seal 的 `ProductAdmissionItem`，`stage` 在原出生事务保存旁路准备证明。`ProjectConstraintScopes.prepare_automatic_bundle` 固定空用户文本，沿 `constraint_scope@1` 冻结完整命中及空集合，场景继承保留实际旁路、缺行和修订证明。`automatic_constraint_input.automatic_bundle/frozen_messages` 供历史输入纯校验和投影，`validate_current/validate_commit` 分别复验当前规则及原写事务；旧精确请求无证明时保留不可核验资格。当前仅提供快照合同，自动生成装配、最终消息预算与各内容消费者继续按任务记录接入。

- 对话逻辑范围（2026-11-05，G09）：`TurnLogicalScope` 从原生声明、实际工作台身份及尚未接纳任务的准备清单辨认每轮 `personal` 或 `shared`，保留个人旧记录读取。工作台新 ASK 使用显式 `scope_kind`，缺省保留个人语义；线程列表和详情接受该逻辑字段筛选，详情逐轮返回实际 `scope_kind`。相同编号的个人与共享项目分别读取，历史正文与澄清控制共用经原生身份核验的同范围记录。流式 `started`、`done` 和 GET 读取提供实际逻辑范围；投影使用实际操作人数据库的只读事务，不初始化原生库。尚未安装的共享意图、附件和跨项目标签在保存前明确拒绝。物理空间标识由后端证明，不由页面推断。`tools/check_shared_public_ask.py` 包含同编号、同线程两种真实原生问答、流式重新连接、旧个人正文和澄清标记完整性检查。

- 完整用量与回执详情（2026-11-03，G15）：`v2.receipt_history.ReceiptHistory` 按真实调用完成时间和指定IANA时区统计完整月份，稳定分页区分模型调用、外部交付及未完整证明。`kernel.receipt_projection` 的可选attempt投影保留真实逐次用量和费用，部分计数逐层保持。`ReceiptInspection` 复用原外发资格读取当前可核对材料，缺少共享来源owner时明确拒绝。旧五十条回执读模型保持原形状，实际整合检查见任务记录。

- 上下文反馈恢复（2026-11-03，G15）：`ContextPanel` 沿原 `contextFeedbackApi` 显示读取及划掉失败，未知结果先读取同一轮次、条目和修订的操作记录，再决定是否重新提交。条目资格变化时关闭原面板，设备或用户变化使旧响应失效。`ProjectConstraintScopes.preview_activation/activation_limits` 复用同一 `constraint_scope@1` 规则规范化关键词，作用范围控件及消费装配状态见任务记录。

- 桌面执行者文件范围（2026-11-03，G06 B）：`v2.external_executor_plugins` 从真实 Host 提供只读 `execution_isolation`；`ExternalExecutorPicker.desktopFileAccessNotice` 在 Claude Code 或 Codex 实际可派发且使用 `desktop-cli-permissions` 时，供设置连接卡与执行者选择器显示文件访问告知。服务端隔离事实沿 `linux-bwrap@1`，权限行为沿原 Host。

- 成果重做及失败检查（2026-11-03，G07）：`v2.task_do.TaskDo.redo_source/validate_redo_source/retry_available/retry_check_required` 从原任务冻结执行或当前有效分工读取重做资格，沿原工作台 division 与 redo 接口新建任务。成果重做保留已执行分工；已删除学习样例中未执行的编辑保持停用。`TaskRetryAction` 对冷启动历史失败先显式检查，再允许用户明确重试；普通读取不初始化执行 owner。来源、项目和修订在提交时复验，未知结果保留原提交身份并回读。

- 有效分工与插话策略（2026-11-03，G11 内部接点）：`SQLiteAgentDispatchStore.effective_snapshot/amend_unbound/transition_effective` 以同库事务和修订维护有效许可清单，仅替换尚未绑定项，保留已绑定子任务及其冻结依赖范围。Coordinator、Organization 和 MainPlanner 沿有效清单派发与汇总，原计划及旧汇总继续保留。`steer@1` 与 `stale@1` 已登记为显式版本策略，分别提供本地插话分类和基于真实来源的变化判断；公共插话身份、接纳、模型请求中断及界面接线仍需后续实现与独立验收。

- 有界流式交付与费用回读（2026-11-04）：`v2.workbench_transport.SSEDelivery` 将连续delta合并为独立批次，reset/status等控制事件分隔批次，保持实际游标顺序。四格队列过载后排完已接纳通知并关闭当前交付，原 `TurnExecutionService` 的受保护任务继续执行；客户端沿原GET游标恢复。`turn_frames._StreamRecords` 的只读范围包含原 `attempt_cost` 所需的共享费用记录，未知金额保持未知，任意集合拒绝。正常工厂终态和冷启动回放、纯传输及真实SQL生命周期分别验证。

- 原子接纳（2026-11-03，G11）：`core.ai_kernel.product_admission.ProductAdmissionItem/seal_admission` 合并内部材料引用；`SQLiteAITurnStore.admission_bundle/restore_admission` 在原接纳事务保存并精确恢复最终请求、材料及实际引用映射。原无绑定请求保持，公共身份与具体消费者沿后续接线登记。

### 依赖方向

- 产品路由组合入口依赖领域router，领域按需调用服务、仓储和窄公共模块；领域不回调组合入口，不用动态globals或万能context转发。

### 2026-09-29 文档发布资格归属

- `document_visibility.recognition_document_visible(records, scope, document_id)`供认识API读取、编辑与列表准入共用；项目文档须存在且未归档，并由已确认审核或已完成非restructure任务支持。字符串项目按项目/文档/状态下推；WorkScope(None)按文档/状态下推后严格检查个人归属。`app._document_visible`仅为显式兼容alias，测试和新代码直接导入owner以免导入应用入口产生初始化副作用。该规则与历史资料库的`LegacyDocumentVisibility`准入范围不同，不能混用。

### 2026-09-29 认识适用条件与问答预算

- `context_adapter.format_recognition_content(entry)`是普通任务、固定问题生成/刷新与工作台问答共用的认识格式化入口。正文、完整条件、来源身份和时间限制作为一个单元，工作台问答总长不超过1800字符才纳入，超预算整条排除，不截断否定、因果或跨句例外。重组使用`restructure_generation.build_messages`自己的结构化provenance合同，不调用本格式化函数；原始资料与文档仍沿用证据窗口。

### 2026-09-30 新旧审核的文档来源权威

- `source_egress._workspace_document_authority`在同一所有者内分辨既有工作项确认与旧审核确认；`_review_document_revision`共用精确历史记录读取，`_legacy_document_authority`只验证旧审核的冻结确认和来源身份，不负责检索、任务或文档编辑。

## v2 与 shared/ui（重构新增，执行者按任务登记）

- G11 插话认识来源：`shared/ui/InsightSource.jsx` 复用 `Row` 显示待确认认识的插话原话前十二个 Unicode 字符；`insightSourceReference` 只从后端 `source.project_id/turn` 生成原轮引用。来源缺失、标识无效或没有导航回调时保持静态文字，其他来源类型保留原展示；审核队列的跳转沿原草稿导航保护。

- G11 成果依据状态：`shared/ui/OutcomeFreshness.jsx` 只展示调用方提供的 `stale/freshCount/verified`，由资料库整理稿行和工作台干活回执复用；缺失字段不造状态，明确未知数量与无法核对的依据保持未知。变化读取及更新动作由 `features/workbench/OutcomeSourceChanges.jsx` 与原公开创建入口承接，正文编辑差异仍使用 `OutcomeChanges`。

T13.1 路由：`backend.memory_app.v2.route.RouteService` 返回经过逐字跨度、覆盖与依赖校验的 `RoutePlan`。`route` 应用快速通道，`route_model` 复用相同受管模型链供完整模型评测；请求键标识一次提交，重放复验授权并复用冻结输入。`workbench.route` 为无工具的 aux Turn，单步、400 tokens 上限、4 秒剩余预算传给现有传输，迟到结果丢弃。`ModelConfiguration.complete_governed(response_model=...)` 复用原守卫与实际外发回执，结构化调用最多一次 wire，不重试。验证：`test_route.py`、`test_governed_generation.py`、`test_product_turn_kinds.py`；正式工作台接线留 T13.2。

T13.2 调用约束：先由既有执行服务认领整个请求的幂等所有权，再调用 `RouteService`，并冻结首次接纳的完整路由计划，包括规则回退。并发重复路由在原 Turn 未结束时会返回 `prior_result_unavailable`，该回退不能抢先作为第二份可执行计划；内核末尾落盘超时后的缓存也不能改变已接纳计划。原请求终态由执行服务统一保存和重放。

- T2.6 工作台编排：`v2.workbench.install_workbench_routes` 装配线程、轮次、上传与记住/灵感，使用 app 内任务强引用及同材料锁；结果/失败同事务写 turn 与 v2_workbench_item_states，原领域 payload 不改。GET 只刷新状态；retry 复用入库与确定性认识，不自动调用模型。

- K7 记住管线：`v2.auto_confirm.RememberPipeline` 持有装配时显式传入的只读依赖，负责原件接纳、灵感提议、收藏夹展开、同材料互斥、后台任务生命期、入库后的认识提炼和相关认识读取。任务集合、运行标记和原件可读通知复用同一应用实例的现有对象；回执通过 `WorkbenchReceipts.save` 写入。`process_and_confirm` 的原件确认与认识等待用户确认的边界保持原状。验证：`test_workbench_pipelines.py` 和真实离线工作台用例。

- K7 干活管线：`v2.do.DoPipeline` 从装配者取得相同的内置与外部执行服务、分工样例完成回调、任务集合及既有重做授权读取函数，负责接纳准备、成果续接、执行状态观察、后台推进、分工样例和词表动作。重做再次进入原有单轮执行入口，保留来源修订、成果选择及共享归属校验；依赖字段固定，生产所有者与事务边界保持原状。

- K7 轮次读模型：`v2.workbench_stream.WorkbenchReadModels` 读取原始轮次、原件、整理稿和执行状态，使用原事务快照与逻辑范围验证组装公开回执，并复用原流式读取函数交付帧。应用、仓储、领域服务和读取回调按实例显式传入；共享暂停回答的纯投影由 workbench_receipts 持有，workbench 原位置保留同一函数对象的兼容导出。

- K7 问答与共同入口：`v2.workbench.WorkbenchPipeline` 持有单轮接纳、问答准备、问答续接和保存成果的原编排；接纳后按意图调用记住、问答或干活管线，再在原事务内保存公开轮次及幂等结果。`RoutedTurnPipeline` 承接既有意图路由、提醒分支与多部分依赖执行，`WorkbenchRequests` 保留请求校验、SSE/JSON 协商、停止与重试交付，`WorkbenchReceipts` 保留共同写入和消息顺序接纳。全部依赖对象按应用实例构造，字段固定；路由处理函数保留原参数及路径，只转交相应领域方法。

- T2.7 工作台前端：`features/workbench/Workbench.jsx` 与 `workbenchApi.js` 接入 v2 线程、记住/灵感、认识确认/丢弃及失败重试；useRequestScope 隔离迟到请求，新会话同步 hash 并可刷新恢复。Composer 共用文件/录音入口，MediaRecorder 生命周期清理轨道。共享原文高亮与冲突展示只有 shared/ui 权威实现，旧 workspace 前端已在 T7.2 删除。R2已补齐真实对照面板。WorkbenchDraftPanel复用libraryApi及recognitionApi，持有打开版本、编辑、原件切换及409三方快照；SourceDraftView可选highlightFacts/sourceTitle/sourceControls/editor保留旧默认调用，按Unicode坐标逐字校验。验证：`tests/frontend/workbench.test.jsx` 及既有共享组件测试。

- T3.2 全局问答授权：`WorkspaceQuery.ask/execute_ask/validate_ask_plan` 保留旧预览入口，直接远端问答按 v2/privacy 一次授权。消费前、模型发送与响应后复验全局/项目私密及冻结目标，回执 consent_basis 保存 generation/mode 设置修订；无匹配不调用模型，完成结果保持幂等。冻结模型守卫固定配置错误由调用方按当前权限映射，不修改守卫。验证：`tests/memory_app/v2/test_ask_authorization.py`。

- T3.4 工作台问答：`v2.workbench` 复用 `WorkspaceQuery.prepare_ask/execute_ask` 同步执行，回执投影按原编号映射引用并保留多窗口真实坐标；发送层级计数、画像子集和 trace 持久化于轮次，空匹配不调用模型或创建外发回执。线程读取/重启只读历史回执，不重发问答。验证：`tests/memory_app/v2/test_workbench_ask.py`。

- T5.3 任务接入（T11.9/T7.3更新）：现行任务由 `v2.task_do.TaskDo` 编排冻结Turn与组织执行，详见下方T11.9公共能力；旧RecognitionTaskWorkflow及任务创建链已退役。`task_status/get_job` 仅保留历史任务查询和真实文档namespace兼容。Workbench继续复用ProgressDots/Receipt/FocusPanel/MarkdownBody，迟到响应按scope隔离；清理后浏览器集中验收Q37。

- T5.4b：`v2/do_context.py`读取冻结任务消息，五类数值归因与模型回执去重合计；`_LazyOrganization.usage()`复用execution_projection读取已初始化运行时的任务/研究树。`LiteLLMCompletionGateway.input_budget_limits()`和`ModelConfiguration.generation_budget_limits()`只读数字窗口，历史配置不一致返回未知；ContextPanel干活只呈现四区。测试：test_do_context.py、test_workbench_do.py、test_workbench_do_agents.py、contextPanel.test.jsx。

- T11.6：`kernel/receipt_projection.py`只读查询两处既有内核数据库，复验回执身份、项目和真实wire，按主Turn汇总子树并去重；用量保留已报告计数、未知不补零。`v2/task_egress.py`只作为历史任务根分组兼容，设置与新问/干活共享内核事实；历史旧回执仅可读，v2外发回执写入器已删除。

- T7.8 F7：v2/task_egress.task_call_groups支持可选task_id/project过滤；同一只读SQLite快照关联任务/研究子树远端尝试与模型调用，附匹配冻结模型配置的安全egress三项。do_context与设置复用同源合计，未知授权/用量保持未知；Workbench圆环按冻结context.parts/window显示百分比。验证test_egress_receipts、test_do_context、test_workbench_do及workbench/contextPanel前端测试。

- T11.1 内核组装权威入口：`backend.memory_app.kernel.ai_runtime.get_or_build_ai_runtime`、`kernel.ai_execution_control`、`kernel.agent_coordinator`、`kernel.agent_runtime_composition`、`kernel.agent_organization_runtime`；只搬迁现有装配，core内核逻辑不复制。旧backend.api五个模块转发同一个module对象，保留私有兼容名与monkeypatch身份；turn_*直接使用新路径。运行资产同时识别旧/新源码布局，其他旧API能力适配器暂沿用，交后续退役任务核对。验证：test_kernel_composition.py及原Agent/资产/架构与memory_app测试。

- T11.2 冻结Turn：`core.ai_kernel.turn_kinds.freeze_turn_request`按调用方给定身份/时间返回独立快照，`turn_templates`保存固定version1能力、用途、上下文与实际步数/单次时限；无字段旧请求保留primary和旧运行约束。`v2.turn_requests.freeze_product_turn`接材料`{type,id,revision,project_id}`及权威payload渲染器，经`v2/privacy`复用原件闭包排私密，`validate_frozen_inputs`供真实发送前再次核验撤权、原件和派生修订。aux没有使用记录/线程写入；后续领域调用不能省略派发前复验。`is_user_turn`提供统一用途判断；coordinator对模型回执/可信无回执终态做aux预算排除。验证：test_product_turn_kinds.py、test_turn_requests.py与原内核/SQLite/协调器/私密测试。

- T13.0离线路由评测：`tools.route_eval.evaluate(fixture, predictions=None)`复用`v2.intent.route_intent`生成规则基线，或读取`{version:1,cases:[{id,parts}]}`外部预测；CLI支持`--cases/--predictions/--output`。权威合成集为`tests/fixtures/workbench_route/cases.json`，逐项/分类/总分并报，支持T13.1完美模型和后续路由比较；无App初始化或网络。验证`tests/memory_app/v2/test_route_eval.py`。

- T11.9 干活分工：`backend.shared.task_division_graph.validate_divisions` 验证有向依赖，`AgentOrganizationRuntime` 按冻结许可并行派发并经父级扇入传递依赖成果；`task_division_authority.frozen_division_capabilities` 验证真实父子Run、已消费许可、冻结请求及能力交集，只有本项draft_create_only可免批准。旧能力适配仍保留legacy资源锁，普通写能力不得进入干活分工。

- T11.9 成果与分工样例：`v2.task_drafts.TaskDrafts` 以事务和operation回执只新建整理稿；`v2.task_divisions.TaskDivisions` 保存/调整/删除样例，复用InsightLinks排序、既有向量缓存和内核embedding回执；`v2.task_do.TaskDo` 编排冻结Turn、进度、最终成果与样例，不调用旧任务创建。历史任务只读；交付稿可见性核验终态产品回执及创建回执。

- T13.7 成果版本事实：`v2.outcomes.record_outcome/select_outcome/validate_selection/qualified_lineages` 沿公开完成轮、真实内核交付操作与保留的出生修订核验身份，在原公开终态事务 CAS 写入不可变成果链；重做冻结同根与原前驱，并发编号按已完成版本分配。`hidden_outcome_ids/versions` 共用于资料库列表、召回候选和版本读取，旧版下钻及历史正文保留，合法当前引用修订不丢出生资格。未知历史交付沿原行为且不赋新链身份；验证 `tests/memory_app/v2/test_outcome_lineage.py` 及原干活、资料库和重做调用方。

- O6 文稿与成果恢复：`v2.library.read_document_revision` 核验可见性和历史正文身份，原文稿 PATCH 的 `restore_revision` 由服务器回读并沿 `save_user_edit` 保存下一修订；`RecognitionService.invalidate_document_dependents_in_uow` 在保存事务传播旧来源认识的 stale，保留历史经历。`v2.outcomes.restore_outcome_in_uow` 核验所选修订和预期最新版，在同一事务新建稿件、不可变 `v2_outcome_restorations` 出生事实与下一版本；`TaskDrafts.create_restored_in_uow` 只新建稿件，恢复来源沿原 do 出生及 O1 附件证明读取。`outcome://` 来源经历与固定来源图 metadata 共用于可见性、续写和召回，O4 引用沿真实原对话归属保留。`outcome_patches.compare_outlines` 复用原标题树计算新增、更新、删除，正文原样保存。历史面板及版本面板共享现有编辑保护和冲突刷新；本轮按用户要求仅实施与静态审阅，未运行验证。

- O7 回答存为成果：`external_turn_facts.completed_answer_facts` 只读核验原请求、公开 ask、最终完成事件和不可变回答；`answer_proof.completed_answer_evidence` 按最终引用编号恢复真实对象及冻结修订，并保留原来源与历史闭包。`v2.outcomes.save_answer_outcome_in_uow` 以 `turn_id` 在 `v2_answer_outcomes` 幂等保存新文档、出生事实、版本链和来源经历，正文与未核实字段原样保留，原对话修订保持。`conversation://` 沿既有来源、可见性、O4 引用和 O6 恢复接点参与召回及续写；`DRAFT_DEPENDENCY_FIELDS` 统一原 do、恢复稿、回答稿和回答恢复稿的固定来源图格式。`v2.search.persist_answer_search` 由首答与继续共用原网页原件写入，真实出生修订只进入最终内部回答事实。工作台菜单复用原成果打开入口，读模型显示来自对话与精确来源引用；本轮按用户要求仅实施与静态审阅，未运行验证。

- T13.7 续写与结构评测：`v2.outcomes.prepare_continuation/validate_continuation/candidates` 共用于冻结当前正文、来源及可信最新版选择；`v2.outcome_patches.apply_patch` 复用原标题解析和用户段落边界，返回新正文及改动路径，旧稿保持。`continuation@1/@2` 共用原相似度与提示词，`@2` 将同场景优先分纳入原阈值；仅登记候选，启用另行提交。`tools.outcome_eval` 读取真实管线观测，按固定样本与落点分母计分，`--policy` 核对保存版本；失败和缺失计零，不由标注生成交付。验证入口为 `test_outcome_continuation*`、`test_outcome_evaluation.py` 与 `test_outcome_pipeline_evaluation.py`；标注补丁的结构计分不代表真实模型生成质量。

- T13.7 写法块：`v2.style_context.confirmed_style/style_input/freeze_task_style/frozen_task_style` 复用原认识、召回偏好、场景与 `SourceEgressService` 核验，沿保存的 `style` 版本挑选本场景、项目及我中已确认的写法。同一修订集合缓存首个强度排序与字节，权限依据每次复验；模型输入只含选中字节和计量，旁路保存完整依据。`TaskDo` 冻结去重后的原引用及快照，产品装配把写法与续写校验合入原外发事务，Main 首稿及续写注入，非空写法在原最终发布事务再次核验，空块保持原快捷路径。上下文按真实 Main wire 只投影写法和上一版的数量及 token；默认启用 `continuation@2` 与 `style@1`，启用使用独立提交；旧版及离线覆盖保留。验证入口为 `test_outcome_style_context.py`、`test_outcome_style_main.py`、`test_outcome_style_boundaries.py`，固定管线可用 `CHRIPTMAS_OUTCOME_EVAL_STYLE` 核对真实保存版本。

- T13.7 成果方法来源：`RecognitionService` 按类型递归成果的出生经历和认识；`product_draft_validator` 由原 `memory_app.app` 显式装配，委托公共 `source_egress.validate_product_draft_source` 在当前事务内核验原 Root 完整闭包与原件身份。临时认识服务沿用该能力，归类写服务继承原能力及缓存失效回调。缺原件校验能力时拒绝使用该来源。完整性校验允许私密材料在本机提认识并人工确认，外发仍需原用途权限。`TaskDo` 显式接收同一原服务。`test_outcome_style_product_sources.py` 覆盖经历、投入原件和已有原件的公开及私密来源，公开确认的写法进入下一次真实 Main，私密来源不进入写法块；`test_outcome_style_filing_sources.py` 经真实接口验证归到我的来源与人工确认。

- T14.6 终稿结束：干活专用 `TaskDraftCapability` 的 `title/markdown` 参数兼容保留，可选 `final_for` 精确声明冻结交付物；中间稿省略，错误声明仍按非终稿处理。`frozen_division_binding(composition, request, payloads)` 从已消费许可与父 Turn 的不可变分工载荷读取交付身份，供草稿能力与 `ProductTaskPlanner` 共用。`TaskDrafts.get_operation(operation)` 从服务自有集合只读成功创建记录，内核不导入产品集合常量。`final_draft_decision` 核验同 Turn 的完成结果、对应工具意图与成功草稿操作，当前权限、画像及取消检查后返回既有完成决定；说明取标题与正文摘要，最多2000字，现有扇入消费。只减少真实网关调用，不改变内核控制步骤计数；无声明与通用草稿能力保持原流程。验证 `tests/memory_app/v2/test_final_task_draft.py`、`tests/memory_app/test_final_task_draft_authority.py`。

- T11.5 问答：kernel.answer_turns.ProductAnswerTurns在真实单次只读能力中编排预取领域召回、aux改写及primary回答；ProductGenerationRouting复用公开配置冻结，WorkspaceQuery提供原有冻结和逐wire复验。迟到aux按先持久终态处理，model.result.discarded只记录丢弃，不覆盖结果。

- T12.15成果编辑事实：v2.outcome_corrections.record_edit借原文档保存事务和真实历史修订，沿product_draft_source核交付出生修订与public Turn，在v2_outcome_corrections以CAS记录首before/末after。纯outcome_correction@1经get决定600字截取与十分钟窗口；窗口内无正文变化的保存仍推进末修订与成功保存时间，成熟事实保持原样。登记与ACTIVE激活分次提交，新窗口支持离线override，旧窗口保原策略版本；统一消费者见下方登记。验证test_outcome_corrections及原文档/策略直接调用方。

- T12.15分工调整事实：record_division_adjust由原TaskDivisions._change在同一事务调用，读取真实保存前后样例行，CAS追加有序目标列表、public Turn和两版修订。每次成功已调整保存单独记录，原样例结构、快路排序和删除语义保持；验证test_outcome_divisions及原task_divisions两个直接控制，计分与冻结沿下方统一消费者。

- T12.15反馈冻结接点：kernel/turn_requests与v2/turn_requests的freeze_product_turn可选load_verified_feedback仅供memory.consolidate使用，原材料加载后执行一次并附入已核验反馈文本。默认/None请求字节保持，原memory.text禁止、材料资格、privacy终检和Core格式保持；验证test_outcome_freeze17项及原freezer7项。统一消费者已验零材料配置guard与私密实际辅助路由。

- T12.15成果纠正计分：learning_events.events复用原积累流程，只读取完整成果修改、真实完成重做和成功分工调整事实；outcome:前缀隔离旧事件编号，按记录策略判断编辑窗口成熟，未完成、未知版本和净撤回不计分。checkpoint/reset不封存或改写事件，实际消费沿下方统一消费者，计分不替代消费。验证test_outcome_accumulation及原积累四项。

- T12.15成果重做事实：record_redo由原重做入口在新Turn事务内读取旧成果真实出生与当前历史正文，complete_redos由TaskDo原最终发布事务CAS补新成果。public Turn与Kernel映射沿原product_draft_source核验，300字限额沿记录策略；失败旧结果重试和未完成新结果保持零完成事件。验证test_outcome_redos及原分工/干活三个调用方，真实消费沿下方统一消费者。

- T12.15成果反馈资格：consolidation_events.outcomes/validate_outcomes/verified_feedback沿真实product_draft_source出生、文档历史、分工连续修订链和原SourceEgress/read-proof重建三类反馈，outcome:消费编号只认已提交consolidation_inputs。要求目标project并拒跨项目、混合本地模式、重复事件和损坏owner；本地资格不授权模型外发，零refs不造Experience或空snapshot。9新节点分批3/6通过，旧纠正6项与3精确契约通过；统一消费者已验候选私密继承与辅助路由。

- T12.15成果反馈消费：consumer_outcomes/validate_consumer_outcomes/outcome_key与原Consolidation._pattern共用MemoryTurn、辅助路由和候选/消费事务，真实出生稿用ensure_document_experience可选retained_revision保留原来源闭包，默认调用保持。只认显式无稿回执或真实绑定Root；真正零材料反馈不造Experience与snapshot，有父来源却无Root的分工保守延期。缓存绑定事件、全部owner、来源与隐私；普通和私密Me支持沿原关系owner待人工接受，元数据固定出生修订。16新节点分批通过，原9调用方与3精确契约保持；次日收集及完整任务179测试、12导入契约通过，4037d4e128已合入。

- Q65 干活网页来源：`v2.task_web_evidence` 复用 `WorkspaceQuery.local_coverage`、冻结的搜索策略和 `web.search`，将父任务、子搜索轮次与成功结算回执绑定。主任务的最终完成决定须引用已发送的网页条目。`TaskDo` 在原成果事务内保存获选原件和来源证明，`read_task` 与 `ContextPanel` 沿现有回执条目展示网址。共享任务沿原成员资格和来源归属复核，真实提供方验收见 `notes/archive/backlog-2026-11.md` 场次四乙。

- T12.8工作台接线：`v2.workbench._answer_workbench` 仅在原accepted冻结retrieve@4时成对调用prepare_drilldown/expand_gap_plan，默认@3保持原ladder/rewrite直调用。历史与私密/来源复验、书架恢复、引用及原回执保留，condense/gap/primary最多三个原nested handles；新gap撤回映射既有409，迟到结果丢弃且已发生用量保留。验证新11真实HTTP控制分批、原4caller与3精确契约；零gap原5样本本地中位226.846ms≤250ms通过，原样保留413.023/354.188ms两慢样本；真实质量Q58仍待，ACTIVE保持@3。

- T14.5管家主配置恢复：ProductGenerationRouting私有provider-store资格复用真实parent Planner及原coordinator binding/topology验证，保留_main_owner；ProductTaskPlanner仅为steward.scheduler冻结既有primary/Main选择并接原Responses背景激活，worker仍OFF。原child严格租约、2000token及每GET当前guard/费用owner不变，历史缺失/OFF不接管。验证新steward13节点分批及6原caller、3精确导入契约；跨attempt/full output/回执字段仍待。

- T14.5原Do生产接点复用：`v2.workbench.persist_workbench_turn` 共用原创建事务内的线程、轮次、ITEM_STATES及TASK_EXECUTIONS写入，原create仍负责同事务executions.complete与commit；`v2.TaskRuntimeProjection`直接持有原runtime/store/composition/organization，原Lazy委托后保留懒加载、冻结范围与usage缺owner行为。验证新writer两个节点及原协调器read/privacy/topology三个节点5P4.27秒，两个精确导入契约保持；原HTTP夹具startup缺recognition_service的两个ERROR保留，不代签消费者。完整Do后台GET恢复仍待。
