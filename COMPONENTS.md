# 统一组件与公共能力索引

按能力找到入口后，读取详细说明、源码及直接调用方。新增公共能力在对应领域说明里登记用途、边界和验证，并在此处增加一行。

## 共享项目与跨空间资料

| 名称 | 入口 | 详细说明 |
| --- | --- | --- |
| 共享每日整理与人工移入 | `SharedDocumentFiling` | [详情][shared] |
| 对话分享到共享项目 | `SharedProjectConversationShare` | [详情][shared] |
| 共享认识人工取代 | `SharedInsightMaintenance` | [详情][shared] |
| 共享认识人工合并 | `SharedInsightMerges` | [详情][shared] |
| 对话分享收件与归档 | `ConversationShareInbox` | [详情][shared] |
| 共享任务个人成果读取 | `shared_task_outcome_read` | [详情][shared] |
| 共享任务重做继承 | `shared_task_redo` | [详情][shared] |
| 共享文字干活 | `v2.shared_task_workbench` | [详情][shared] |
| 共享干活界面 | `Workbench` | [详情][shared] |
| 共享停止 | `ProductStops` | [详情][shared] |
| 共享问答历史交付 | `SharedReceiptDelivery` | [详情][shared] |
| 共享记住界面 | `useSharedRemember` | [详情][shared] |
| 共享分工样例向量来源 | `shared_task_division_vectors.DivisionVectorProducer` | [详情][shared] |
| 共享任务材料准入 | `shared_task_materials` | [详情][shared] |
| 来源图的材料空间 | `SourceGraph.snapshot` | [详情][shared] |
| 共享执行的个人材料 owner | `BoundMaterialOrigins.actor` | [详情][shared] |
| 共享认识维护 | `SharedInsightMaintenance` | [详情][shared] |
| 共享资料读取快照 | `shared_library_projection.library_projection` | [详情][shared] |
| 共享认识维护界面 | `sharedLibraryApi.edit` | [详情][shared] |
| 共享备份管理界面 | `SharedBackupPanel` | [详情][shared] |
| 材料逻辑归属 | `v2.material_logical_scope.bind_material_scope_in_uow` | [详情][shared] |
| 共享灵感输入 | `useSharedInspirations` | [详情][shared] |
| 共享资料库界面 | `Library` | [详情][shared] |
| 共享原件全文 | `SharedLibrary.full_source` | [详情][shared] |
| 共享图片原件 | `SharedLibrary.images` | [详情][shared] |
| 共享文件出口 | `shared_library_files.SourceFile` | [详情][shared] |
| 共享使用记录 | `SharedUsage` | [详情][shared] |
| 共享问答续接 | `v2.workbench._continue_answer_workbench` | [详情][shared] |
| 共享工作台范围 | `useSharedScopes` | [详情][shared] |
| 共享提问发送 | `Workbench` | [详情][shared] |
| 共享读取事务 | `shared_auxiliary._QualifiedCommitScope` | [详情][shared] |
| 共享向量与重排来源 | `shared_rendered_preparation` | [详情][shared] |
| 共享项目约束输入 | `SharedProjectConstraintInput` | [详情][shared] |
| 共享来源只读 owner | `material_read_context.qualified_source_records` | [详情][shared] |
| 服务器共享查询工厂 | `server_runtime` | [详情][shared] |
| 共享范围与本人历史发现 | `v2.shared_scopes.SharedScopes` | [详情][shared] |
| 共享回答输入证明 | `model_material_coverage` | [详情][shared] |
| 共享消息独立投影 | `PrimaryWireProjection` | [详情][shared] |
| 共享资料读取与人工审核 | `SharedLibrary` | [详情][shared] |
| 共享文字原件 | `SharedIntake.text` | [详情][shared] |
| 共享项目对话原件 | `ConversationShares.share_project` | [详情][shared] |
| 共享工作台记住 | `SharedWorkbenchRemember` | [详情][shared] |
| 共享文字认识提议 | `SharedIntake.inspiration` | [详情][shared] |
| 共享输入命令归属 | `tools/check_shared_intake.py` | [详情][shared] |
| 共享文字整理 | `SharedOrganizeSource` | [详情][shared] |
| 共享整理稿人工核对 | `shared_intake_review` | [详情][shared] |
| 共享搜索原生事实读取 | `v2.search` | [详情][shared] |
| 共享搜索来源消费 | `SharedSearchTurn` | [详情][shared] |
| 共享容量统计 | `SharedStorage` | [详情][shared] |
| 管理员代理共享操作 | `PersonalDestination.validate_application` | [详情][shared] |
| 公开共享问答来源接入 | `incoming_query` | [详情][shared] |
| 访问记录业务凭据 | `AdminAudit.request_scope` | [详情][shared] |
| 共享原生记忆接入 | `SharedMcpContext` | [详情][shared] |
| 共享事务来源读取 | `shared_read_capability` | [详情][shared] |
| 共享消费计量 | `shared_metering` | [详情][shared] |
| 共享提取准入 | `v2.shared_extraction.SharedExtraction` | [详情][shared] |
| 共享来源与辅助接纳 | `SharedAuxiliaryTurn` | [详情][shared] |
| 服务器共享模型 | `v2.server_models.ServerModels` | [详情][shared] |
| 外部任务共享模型 | `v2.external_shared_gateway` | [详情][shared] |
| 共享自动路由 | `v2.shared_route.SharedRouteSource` | [详情][shared] |
| 服务器共享向量 | `server_runtime.ServerContext` | [详情][shared] |

## 记忆领域与资料库

| 名称 | 入口 | 详细说明 |
| --- | --- | --- |
| 检索字段与角度 | `v2.indexer.FieldQuery` | [详情][memory] |
| 逐部分纠正与原件来源 | `RouteCorrections` | [详情][memory] |
| 资料库人工合并 | `LibraryMerges` | [详情][memory] |
| 资料库资格与计数 | `LibraryRead` | [详情][memory] |
| 资料库读取恢复 | `LibraryTools.MemoPanel` | [详情][memory] |
| 原生记忆接入 | `native_mcp` | [详情][memory] |
| 自动灵感 | `v2.automatic_inspirations.AutomaticInspirations.run_due` | [详情][memory] |
| 灵感提炼 | `v2.inspiration_extraction.extract_inspirations` | [详情][memory] |
| 引用去向 | `v2.citation_refs` | [详情][memory] |
| 认识依据 | `LibraryRead.verified_document_facts` | [详情][memory] |
| 旧审核待审列表 | `LegacyIntakeReview.list` | [详情][memory] |
| 旧审核乐观修订 | `workspace_review` | [详情][memory] |
| 旧审核列表读索引 | `LegacyReviewReadIndex` | [详情][memory] |
| 问答冻结摘要 | `WorkspaceQuery` | [详情][memory] |
| 排除来源提示 | `memory_app.workspace_query` | [详情][memory] |
| 旧审核来源核验 | `source_egress` | [详情][memory] |
| 认识当前资格 | `RecognitionService.list_recognitions` | [详情][memory] |
| 候选生成输入 | `RecognitionService.read_candidate_experiences` | [详情][memory] |
| 未解决的迁移证据 | `backend.recognition.import_evidence.unresolved_import_evidence` | [详情][memory] |
| 候选成功生成出处 | `RecognitionService.propose` | [详情][memory] |
| 认识来源说明 | `RecognitionService._qualified_recognition` | [详情][memory] |
| 问答证据预算 | `WorkspaceQuery` | [详情][memory] |
| 初检候选 | `retrieve@10` | [详情][memory] |
| 原文候选 | `retrieve@11` | [详情][memory] |
| 通用候选 | `retrieve@12` | [详情][memory] |
| 日期复核候选 | `compose@35` | [详情][memory] |
| 比较提炼 | `extract@2` | [详情][memory] |
| 提炼来源复用 | `source_evidence_refs` | [详情][memory] |
| 内部任务召回 | `v2.task_recall.TaskRecall` | [详情][memory] |
| 文档经验抽取 | `memory_app.document_recognition.ensure_document_experience` | [详情][memory] |
| 来源生成守卫 | `memory_app.generation_sources.generation_source_guard` | [详情][memory] |
| 认识显式审核 | `v2.library.install_library_routes` | [详情][memory] |
| 遗忘召回偏好 | `memory_app.recall_preferences.is_recall_excluded` | [详情][memory] |
| 逐层召回历史基线 | `rank@3` | [详情][memory] |
| 引用回答展示 | `shared/ui/CitedAnswer` | [详情][memory] |
| 离线迁移演练 | `tools/migrate_to_ladder.py` | [详情][memory] |
| 资料库只读投影 | `v2.library.LibraryRead` | [详情][memory] |
| 资料库写入动作 | `v2.library` | [详情][memory] |
| 资料库前端 | `features/library/Library` | [详情][memory] |
| 资料库维护 | `features/library/LibraryTools` | [详情][memory] |
| 采集分派 | `memory_app.workspace_intake.SOURCE_READERS` | [详情][memory] |
| 有界文件上传 | `WorkspaceIntake.add_file` | [详情][memory] |
| 引用全文 | `Workbench` | [详情][memory] |
| 原子收件箱归类 | `v2/inbox.py` | [详情][memory] |
| 收件箱行 | `features/library/InboxFiling.jsx` | [详情][memory] |
| 收藏夹发现 | `backend.api.favorites_discovery.discover_bilibili_favorites` | [详情][memory] |
| 周统计收口 | `v2.stats.week_stats` | [详情][memory] |
| 整理 Turn 编排 | `v2.organize_turns.OrganizeTurns` | [详情][memory] |
| 辅助记忆 Turn | `memory_app.kernel.memory_turn.MemoryTurn` | [详情][memory] |
| 文档生命周期旁路 | `v2.stats.install_stats_routes` | [详情][memory] |
| 使用与权重旁路 | `shared.memory_sidecars.UsageStorage` | [详情][memory] |
| 事务绑定工作台原件 | `WorkspaceIntake.with_items` | [详情][memory] |
| 离线记忆评测 | `tools/memory_eval.py` | [详情][memory] |
| 公开 RAG 评测 | `tools/rag_pilot.py` | [详情][memory] |
| 原文上下文分块 | `core.search_and_recall.evidence_windows.split_evidence_chunks` | [详情][memory] |
| 向量缓存写入 | `core.search_and_recall.vector_cache_invalidation` | [详情][memory] |
| 缓存来源复验 | `memory_app.cache_sources.prepare_sources` | [详情][memory] |
| 向量缓存维护 | `v2.cache_maintenance.CacheMaintenance` | [详情][memory] |
| 召回去重 | `v2.recall_dedup` | [详情][memory] |
| 范围概览 | `v2.overviews.ScopeOverviews` | [详情][memory] |
| 常驻画像 | `v2.profile.confirmed_profile` | [详情][memory] |
| 版本化记忆策略 | `v2.policies.get` | [详情][memory] |
| 场景继承 | `v2.policies.scope.v2` | [详情][memory] |
| 文稿写时检索投影 | `core/document_engine/retrieval_index.project_document` | [详情][memory] |
| 检索索引定点读取 | `v2.indexer.RetrievalIndex.prepared` | [详情][memory] |
| 情境方法召回 | `retrieve@2` | [详情][memory] |
| 上下文纠正 | `context_feedback.strike` | [详情][memory] |
| 认识有效期 | `v2/insight_validity.read_validity` | [详情][memory] |
| 纠正事实与使用明细 | `shared/memory_sidecars.record_correction` | [详情][memory] |
| 学习事件积累 | `v2.learning_events.events` | [详情][memory] |
| 纠正冻结与依据 | `v2.consolidation_events.corrections` | [详情][memory] |
| 使用信号事件 | `v2.signals.SignalService` | [详情][memory] |
| 使用信号统计 | `SignalService.report` | [详情][memory] |
| 使用信号离线报告 | `tools.signal_report.open_signal_copy` | [详情][memory] |
| 认识打开统计 | `SignalService.report` | [详情][memory] |
| 次日学习收集 | `Consolidation._collect` | [详情][memory] |
| 纠偏清单与决定 | `SignalReviews` | [详情][memory] |
| 明确纠正计分 | `learning_events` | [详情][memory] |
| 问答反馈资格 | `v2.signal_review_feedback.review_corrections` | [详情][memory] |
| 整理反馈消费 | `Consolidation` | [详情][memory] |
| 项目切换提示 | `v2.elsewhere.suggest_elsewhere` | [详情][memory] |
| 待补清单 | `v2.gaps.Gaps` | [详情][memory] |
| 时效与搜索 | `rank@2` | [详情][memory] |
| 缺口材料下钻 | `WorkspaceQuery.gap_materials` | [详情][memory] |
| 辅助记忆后台恢复 | `kernel.provider_store_binding.memory_provider_store_call` | [详情][memory] |
| 灵感只读投影 | `v2.inspirations.collect_inspirations` | [详情][memory] |
| 原话抽取后作答候选 | `compose@15` | [详情][memory] |
| 列举完整性候选 | `compose@16` | [详情][memory] |
| 逐项原话覆盖候选 | `compose@17` | [详情][memory] |
| 原话覆盖预算候选 | `ladder@7` | [详情][memory] |
| 可信上下文容量候选 | `ladder@8` | [详情][memory] |
| 有限动态资料候选 | `ladder@13` | [详情][memory] |
| 有据声明候选 | `compose@25` | [详情][memory] |
| 日期引用与稀疏首稿候选 | `compose@26` | [详情][memory] |
| 完整链动态召回候选 | `ladder@14` | [详情][memory] |

## 工作台执行与回执

| 名称 | 入口 | 详细说明 |
| --- | --- | --- |
| 自动内容约束快照合同 | `automatic_constraints.AutomaticConstraintAdmission` | [详情][execution] |
| 对话逻辑范围 | `TurnLogicalScope` | [详情][execution] |
| 完整用量与回执详情 | `v2.receipt_history.ReceiptHistory` | [详情][execution] |
| 上下文反馈恢复 | `ContextPanel` | [详情][execution] |
| 桌面执行者文件范围 | `v2.external_executor_plugins` | [详情][execution] |
| 成果重做及失败检查 | `v2.task_do.TaskDo.redo_source` | [详情][execution] |
| 有效分工与插话策略 | `SQLiteAgentDispatchStore.effective_snapshot` | [详情][execution] |
| 有界流式交付与费用回读 | `v2.workbench_transport.SSEDelivery` | [详情][execution] |
| 原子接纳 | `core.ai_kernel.product_admission.seal_admission` | [详情][execution] |
| 认识文档发布资格 | `document_visibility.recognition_document_visible` | [详情][execution] |
| 认识内容格式化 | `context_adapter.format_recognition_content` | [详情][execution] |
| 工作台文档权威 | `source_egress._workspace_document_authority` | [详情][execution] |
| 插话认识来源 | `shared/ui/InsightSource.jsx` | [详情][execution] |
| 成果依据状态 | `shared/ui/OutcomeFreshness.jsx` | [详情][execution] |
| 工作台意图路由 | `backend.memory_app.v2.route.RouteService` | [详情][execution] |
| 多部分请求调用约束 | `RouteService` | [详情][execution] |
| 工作台轮次编排 | `v2.workbench.install_workbench_routes` | [详情][execution] |
| 工作台记住后台管线 | `v2.auto_confirm.RememberPipeline` | [详情][execution] |
| 工作台干活推进与重做 | `v2.do.DoPipeline` | [详情][execution] |
| 工作台轮次与流式读模型 | `v2.workbench_stream.WorkbenchReadModels` | [详情][execution] |
| 工作台问答与轮次接纳 | `v2.workbench.WorkbenchPipeline` | [详情][execution] |
| 工作台请求路由与多部分执行 | `v2.multipart.RoutedTurnPipeline` | [详情][execution] |
| 工作台请求交付 | `v2.workbench_transport.WorkbenchRequests` | [详情][execution] |
| 工作台共同回执写入 | `v2.workbench_receipts.WorkbenchReceipts` | [详情][execution] |
| 工作台前端 | `features/workbench/Workbench.jsx` | [详情][execution] |
| 链接转写与网站回执 | `MediaEgressReceipt`、`PlatformLoginReceipt`、`mediaAcquisition` | [详情][execution] |
| 全局问答授权 | `WorkspaceQuery.ask` | [详情][execution] |
| 工作台问答 | `v2.workbench` | [详情][execution] |
| 任务接入 | `v2.task_do.TaskDo` | [详情][execution] |
| 干活上下文归因 | `v2/do_context.py` | [详情][execution] |
| 内核回执只读投影 | `kernel/receipt_projection.py` | [详情][execution] |
| 任务外发分组 | `v2/task_egress.task_call_groups` | [详情][execution] |
| 内核组装权威入口 | `backend.memory_app.kernel.ai_runtime.get_or_build_ai_runtime` | [详情][execution] |
| 冻结 Turn 请求 | `core.ai_kernel.turn_kinds.freeze_turn_request` | [详情][execution] |
| 离线路由评测 | `tools.route_eval.evaluate` | [详情][execution] |
| 干活分工 | `backend.shared.task_division_graph.validate_divisions` | [详情][execution] |
| 成果与分工样例 | `v2.task_drafts.TaskDrafts` | [详情][execution] |
| 成果版本事实 | `v2.outcomes.record_outcome` | [详情][execution] |
| 文稿与成果恢复 | `v2.library.read_document_revision` | [详情][execution] |
| 回答保存为成果 | `external_turn_facts.completed_answer_facts` | [详情][execution] |
| 续写与结构评测 | `v2.outcomes.prepare_continuation` | [详情][execution] |
| 已确认写法块 | `v2.style_context.confirmed_style` | [详情][execution] |
| 成果方法来源 | `RecognitionService` | [详情][execution] |
| 终稿结束 | `TaskDraftCapability` | [详情][execution] |
| 问答内核编排 | `kernel.answer_turns.ProductAnswerTurns` | [详情][execution] |
| 成果编辑事实 | `v2.outcome_corrections.record_edit` | [详情][execution] |
| 分工调整事实 | `record_division_adjust` | [详情][execution] |
| 成果反馈冻结 | `kernel/turn_requests` | [详情][execution] |
| 成果纠正计分 | `learning_events.events` | [详情][execution] |
| 成果重做事实 | `record_redo` | [详情][execution] |
| 成果反馈资格 | `v2.consolidation_events.outcomes` | [详情][execution] |
| 成果反馈消费 | `v2.consolidation_events.consumer_outcomes` | [详情][execution] |
| 干活网页来源 | `v2.task_web_evidence` | [详情][execution] |
| 工作台下钻接线 | `v2.workbench._answer_workbench` | [详情][execution] |
| 管家主配置恢复 | `ProductGenerationRouting` | [详情][execution] |
| 干活生产接点 | `v2.workbench.persist_workbench_turn` | [详情][execution] |

## 模型接入与向量

| 名称 | 入口 | 详细说明 |
| --- | --- | --- |
| OpenAI API SDK | `shared.llm.openai_sdk.OpenAIResponsesCompletion` | [详情][models] |
| 网页转写凭据与逐词编辑 | `memory_app.asr_credentials` | [详情][models] |
| 服务商管理与主快试用 | `ProviderRegistry` | [详情][models] |
| 远程订阅回调 | `ChatGPTSubscriptions.complete` | [详情][models] |
| OXR 图片与 PDF 识别 | `shared.llm.oxr_gateway.OxrImageGateway` | [详情][models] |
| 音频原句 | `v2.audio_positions.AudioPositions` | [详情][models] |
| 原生模型金额接点 | `model_costs` | [详情][models] |
| 模型额度错误 | `memory_app.model_billing_errors` | [详情][models] |
| 处理租约操作 | `workspace_intake._run_lease_operation` | [详情][models] |
| 2026-11-02 生成服务商接入 | `features/settings/ProviderConnections.jsx` | [详情][models] |
| 本机钥匙提供方 | `ModelConfiguration` | [详情][models] |
| 识图输入 | `shared/llm/image_input.image_content` | [详情][models] |
| 识图冻结与读取 | `v2.image_read` | [详情][models] |
| 短认识读模型 | `v2.insight_generation.generate_insights` | [详情][models] |
| 本机图片读取 | `memory_app.uploaded_media.read_uploaded_image` | [详情][models] |
| 本机视频读取 | `v2.intake_media` | [详情][models] |
| 模型与隐私设置门面 | `memory_app/v2/settings.py` | [详情][models] |
| 本机生成资格 | `local_generation_readiness.inspect_local_generation` | [详情][models] |
| 模型输入预算快照 | `LiteLLMCompletionGateway.input_budget_snapshot` | [详情][models] |
| 问答逐来源预算 | `memory_app.workspace_query._ask_context` | [详情][models] |
| 任务模型与材料读取 | `kernel.product_routing.ProductGenerationRouting` | [详情][models] |
| 模型价格声明 | `shared/llm/model_capabilities.py` | [详情][models] |
| 冻结模型价格 | `ModelConfiguration.model_prices` | [详情][models] |
| 模型价格接口 | `v2.install_settings_routes` | [详情][models] |
| 快速模型 | `ModelConfiguration.fast_model` | [详情][models] |
| 本机文字向量 | `local_vectors.VectorWorker` | [详情][models] |
| 独立向量服务 | `v2.vector_server.create_app` | [详情][models] |
| 服务商暂存设置 | `features/settings/ProviderStoreField` | [详情][models] |

## 外部 agent 与技能

| 名称 | 入口 | 详细说明 |
| --- | --- | --- |
| 外部执行步骤与用量 | `v2.external_progress.ExternalProgress` | [详情][agents] |
| 受控外部附件 | `v2.external_task_files.QualifiedTaskFiles` | [详情][agents] |
| 外部客户端接入 | `features/settings/ExternalAgentSettings` | [详情][agents] |
| 外部插件修订回读 | `ExternalAgentSettings.savePlugin` | [详情][agents] |
| 编号证据复验 | `memory_app.source_egress.recognition_service` | [详情][agents] |
| 本机目录与材料 | `v2.external_permissions.HostPermissions` | [详情][agents] |
| 可信本机Host装配 | `v2.external_host_bootstrap.discover_local_executors` | [详情][agents] |
| 可信内部并发 | `HostAdmission` | [详情][agents] |
| 方法技能导出 | `v2.skill_exports.SkillExports` | [详情][agents] |
| 方法发布与回执 | `v2.skills.publications.SkillPublications` | [详情][agents] |
| 设备同步清单与回报 | `v2.skills.sync.SkillSync` | [详情][agents] |
| Windows 技能同步程序 | `apps/sync/incremind-sync.cmd` | [详情][agents] |
| 周回顾与指标 | `v2.weekly.summary.WeeklySummary` | [详情][agents] |
| 四个周数字与五周对照 | `shared/ui/WeeklyNumbers.jsx` | [设计](DESIGN.md#64-设置) |
| Android 每周回顾提醒 | `apps/mobile/app/src/main/java/app/incremind/mobile/WeeklyReviewWorker.kt` | [详情][agents] |
| 已发布技能的使用记录 | `v2.skills.uses.AgentSkillUses` | [详情][agents] |
| 已有技能导入与接管 | `v2.skills.imports.SkillImports` | [详情][agents] |
| 技能目录选择与导入结果 | `SkillImportPanel` | [详情][agents] |
| 技能包与目录 | `v2.skill_package.package_files` | [详情][agents] |
| 方法导出界面 | `SkillExportPanel` | [详情][agents] |

## 部署、备份与维护

| 名称 | 入口 | 详细说明 |
| --- | --- | --- |
| 同服务器对话分享界面 | `ConversationSharePreview` | [详情][operations] |
| 备份表单同步 | `QuickSettings` | [详情][operations] |
| 恢复维护租约 | `RuntimeRestorePreviews` | [详情][operations] |
| 快捷约束与每周备份 | `parseQuickAddition` | [详情][operations] |
| 完整运行根恢复 | `memory_app.runtime_recovery.prepare_runtime_recovery` | [详情][operations] |
| 客户端服务器代理 | `v2.external_proxy_identity.ProxyDeviceHeaders` | [详情][operations] |
| 完整备份管理 | `memory_app.backup_archive.pack_backup_archive` | [详情][operations] |
| 服务器账号登录 | `v2.server_accounts.ServerAccounts` | [详情][operations] |
| 账号金额账本 | `v2.server_model_balance.ServerModelBalances` | [详情][operations] |
| 打包依赖声明 | `tools/scripts/verify-runtime-dependencies.py` | [详情][operations] |
| SQLite 只读连接 | `SQLiteStructuredRecordStore._connect` | [详情][operations] |
| 设备与配对 | `v2.devices.DeviceRegistry` | [详情][operations] |
| 在线 SQLite 备份 | `create_vault_backup` | [详情][operations] |
| 恢复源逻辑身份 | `storage_provider.vault_backup_restore.fingerprint_vault_restore_source` | [详情][operations] |
| 请求连接工作单元 | `core.storage_provider.connection_scope` | [详情][operations] |
| 批量读取记录 | `SQLiteStructuredRecordStore.read_batch` | [详情][operations] |
| 请求性能观测 | `core.storage_provider.observability` | [详情][operations] |
| 同服务器对话快照 | `ConversationShares` | [详情][operations] |

## 界面与共享组件

| 名称 | 入口 | 详细说明 |
| --- | --- | --- |
| 认识编辑与导航保护 | `LibraryInsightEditor.InsightEditor` | [详情][interface] |
| 用途诊断与凭据草稿 | `v2.purpose_samples` | [详情][interface] |
| 认识审核导航保护 | `InsightReviewQueue.requestNavigation` | [详情][interface] |
| 约束有效日期与实际输入 | `features/settings/constraintDates` | [详情][interface] |
| 场景目录 | `features/settings/ProjectScenes` | [详情][interface] |
| 接入表单修订恢复 | `ProviderConnections.ModelConnectionForm` | [详情][interface] |
| 生成接入地址与旧方式恢复 | `features/settings/modelEndpoint` | [详情][interface] |
| 界面功能核对 | `docs/agents.md` | [详情][interface] |
| 工作台输入草稿 | `shared/lib/workbenchDraft.useWorkbenchDraft` | [详情][interface] |
| 字节显示 | `shared/lib/formatBytes.formatBytes` | [详情][interface] |
| 旧审核面板恢复（历史） | `docs/components/interface.md` | [详情][interface] |
| 草稿修订冲突展示 | `shared/ui/DraftConflictView.jsx` | [详情][interface] |
| 认识编辑会话 | `DraftConflictView` | [详情][interface] |
| 控件四种可点样子 | `shared/ui/Button.jsx` | [详情][interface] |
| 工作台首页 | `WorkbenchHome` | [详情][interface] |
| 2026-11-02 输入快捷与试问 | `shared/ui/Composer` | [详情][interface] |
| 设备请求客户端 | `shared/api/deviceTransport.productFetch` | [详情][interface] |
| 设备管理界面 | `SettingsDevices` | [详情][interface] |
| 候选来源提示 | `shared/ui/CandidateHint` | [详情][interface] |
| 图片上传与展示 | `WorkspaceItems.create_upload` | [详情][interface] |
| 壳层日期显示 | `shared/ui/Shell` | [详情][interface] |
| 资料库备忘与历史 | `features/library/LibraryTools.MemoPanel` | [详情][interface] |
| 列表行展开语义 | `shared/ui/Row` | [详情][interface] |
| 响应 JSON 边界 | `shared/lib/responseJson.js` | [详情][interface] |
| 壳层与分层状态 | `Shell` | [详情][interface] |
| 原件私密控件 | `OriginalPrivacy` | [详情][interface] |
| 保留能力迁移 | `shared/api/recognitionApi.js` | [详情][interface] |
| 界面使用信号 | `shared/signalsApi` | [详情][interface] |
| 纠偏清单界面 | `SignalReviews/useSignalReviews` | [详情][interface] |
| 本机对话分享 | `shared/lib/conversationSnapshot.js` | [详情][interface] |

## 领域基础与公共入口

| 名称 | 入口 | 详细说明 |
| --- | --- | --- |
| 统一提醒管理 | `v2.reminder_center.ReminderCenter` | [详情][foundations] |
| 手动提醒送达 | `ReminderService` | [详情][foundations] |
| 产品壳、导航、项目与主题 | `src/frontend/src/shared/ui/Shell.jsx` | [详情][foundations] |
| 视觉变量与组件规范 | `src/frontend/src/styles.css` | [详情][foundations] |
| 正式Document与修订 | `src/core/document_engine/` | [详情][foundations] |
| 来源和发布可见性 | `src/backend/shared/document_visibility.py` | [详情][foundations] |
| 证据窗口 | `src/core/search_and_recall/evidence_windows.py` | [详情][foundations] |
| SQLite事务及乐观修订 | `src/core/storage_provider/sqlite_uow.py` | [详情][foundations] |
| 视频分段 | `backend.video_summary.generation.prompts.summary.chunk_segments` | [详情][foundations] |
| 模型网关 | `src/backend/shared/llm/litellm_gateway.py` | [详情][foundations] |
| 纯消息与用量辅助 | `src/backend/shared/llm/message_metadata.py` | [详情][foundations] |
| 模型协议能力 | `src/backend/shared/llm/model_capabilities.py` | [详情][foundations] |
| 带用量的结构化生成 | `LiteLLMCompletionGateway.complete_structured_with_usage` | [详情][foundations] |
| 流式结构化生成 | `LiteLLMCompletionGateway.stream_structured_with_usage` | [详情][foundations] |
| 回合执行与交付 | `memory_app.v2.turn_execution.TurnExecutionService` | [详情][foundations] |
| 安全浏览器存储 | `src/frontend/src/shared/lib/browserStorage.js` | [详情][foundations] |
| 隐私与外发提示 | `src/frontend/src/shared/lib/privacyMessages.js` | [详情][foundations] |
| 会话与请求代次 | `src/frontend/src/shared/lib/useRequestScope.js` | [详情][foundations] |
| 资料库归档 | `features/library/Library.jsx` | [详情][foundations] |
| 正式文档正文 | `core.document_engine.document_block_text` | [详情][foundations] |
| 资料库单项序列化 | `core.product_core.library_overview.serialize_library_overview_item` | [详情][foundations] |
| 修订级认识提取 | `backend.memory_app.document_recognition.extract_document_candidate` | [详情][foundations] |
| 模型成果证据依赖 | `backend.recognition.artifact_dependencies.read_artifact_dependencies` | [详情][foundations] |
| 单条资料私密与来源复验 | `backend.memory_app.source_egress.SourceEgressService` | [详情][foundations] |
| 工作台投入与处理 | `backend.memory_app.workspace_intake.WorkspaceIntake` | [详情][foundations] |
| 可选材料分析与正文证明 | `v2.material_analysis.run_analysis` | [详情][foundations] |
| 文本上下文准备与回查 | `v2.context_preparation.prepare_context` | [详情][foundations] |
| 整理稿层提取 | `backend.memory_app.v2.layers.summary_of` | [详情][foundations] |
| v2 自动入库与核对 | `v2.auto_confirm.process_and_confirm` | [详情][foundations] |
| 工作台审核与入库 | `backend.memory_app.workspace_review.WorkspaceReview` | [详情][foundations] |
| 工作台搜索与问答 | `backend.memory_app.workspace_query.WorkspaceQuery` | [详情][foundations] |
| 工作台逐层重排 | `backend.memory_app.v2.reranking.layer_reranker` | [详情][foundations] |
| 工作台记录操作 | `backend.memory_app.workspace_items.WorkspaceItems` | [详情][foundations] |
| 认识 Turn 能力装配 | `backend.memory_app.turn_installation.install_recognition_turn_capability` | [详情][foundations] |
| 认识上下文修订校验与时钟 | `backend.memory_app.packet_verification._verify_packet_current` | [详情][foundations] |
| 工作台生成与音频能力 | `memory_app.workspace_generation` | [详情][foundations] |
| 公众号正文提取 | `workspace_links._WechatArticleText` | [详情][foundations] |
| 产品API领域路由 | `src/backend/api/routes/product/__init__.py` | [详情][foundations] |
| 产品HTTP/仓储/文档权限 | `src/backend/api/routes/product/http.py` | [详情][foundations] |
| 精确条件读取 | `SQLiteStructuredRecordStore.list_matching` | [详情][foundations] |
| 桌面请求会话 | `apps/desktop-electron/src/desktop-session.cjs` | [详情][foundations] |
| Python 静态导入收集 | `tools.python_imports.collect_package_imports` | [详情][foundations] |
| 私密范围与外发开关 | `backend.memory_app.v2.privacy.external_egress_allowed` | [详情][foundations] |
| 私密事务联动 | `backend.memory_app.v2.privacy.set_private_project_in_transaction` | [详情][foundations] |
| v2 与工作区装配 | `backend.memory_app.workspace.WorkspaceDomains` | [详情][foundations] |
| 项目与场景旁路 | `backend.memory_app.v2.projects.install_project_routes` | [详情][foundations] |
| 范围标签与意图 | `backend.memory_app.v2.intent.parse_scope_tag` | [详情][foundations] |
| 暖纸共享组件 | `src/frontend/src/shared/ui/index.js` | [详情][foundations] |
| 原文选句与高亮 | `shared/ui/sourceEvidence.selectedSourceEvidence` | [详情][foundations] |
| 编辑冲突展示 | `shared/ui/DraftConflictView` | [详情][foundations] |
| 按块排版编辑 | `shared/ui/RichMarkdownEditor.jsx` | [详情][foundations] |
| 文档编辑会话 | `shared/ui/DocumentMarkdownEditor.jsx` | [详情][foundations] |
| 进度托盘读模型 | `backend.memory_app.v2.jobs.install_job_routes` | [详情][foundations] |
| 唯一应用路由与项目控制 | `src/frontend/src/AppRouter.jsx` | [详情][foundations] |
| 认识任务深链（历史） | `docs/components/foundations.md` | [详情][foundations] |
| 伙伴与待办 | `v2.todos.TodoService` | [详情][foundations] |

| 名称 | 入口 | 详细说明 |
| --- | --- | --- |
| 问答策略与接续记录 | `v2.agentic_rag` | [Agentic RAG](docs/agentic-rag.md#当前问答策略接续2026-10-21) |

[shared]: docs/components/shared-projects.md
[memory]: docs/components/memory.md
[execution]: docs/components/execution.md
[models]: docs/components/models.md
[agents]: docs/components/agents.md
[operations]: docs/components/operations.md
[interface]: docs/components/interface.md
[foundations]: docs/components/foundations.md
