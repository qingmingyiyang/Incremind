# 模型接入与向量

[能力索引](../../COMPONENTS.md)

- OpenAI API SDK（2026-11-04）：`shared.llm.openai_sdk.OpenAIResponsesCompletion` 在原同步运输和异步加载器内，仅为精确官方 Terra 配置选择 Responses SDK。复用原请求格式、终态与用量校验，单次 POST、外发和回执保持；同步独占尝试与异步总期限负责关闭，API 默认沿原环境代理和证书配置。非对象根结构沿原 prompt 格式校验，SDK 提前抛出的流式错误保留实际输出阶段和安全分类。验证：`test_openai_sdk_terra.py`；实际上游验证由调度者记录。

- 网页转写凭据与逐词编辑（2026-11-03，G15）：`memory_app.asr_credentials` 复用实际container.secret_store和原转写配置修订；`v2.asr_credentials` 以逐编号命令保存、回读及取消未受理操作，密钥代次变化保持真实未知状态。`AsrCredentialSettings` 的密钥仅留页面内存。`LexiconTermEditor/lexiconDraft` 复用原词表预览与人工确认，身份变化清除表单，全局修订变化保留编辑并作废旧预览，同词冲突明确选择版本。真实整合检查见任务记录。

- 服务商管理与主快试用（2026-11-03，G13）：`ProviderRegistry` 由实际 `ModelConfiguration` 装配，`provider_connection_config` 将用途选择、连接修订及凭据引用纳入原事务。`ProviderTrialConfiguration` 为原主、快用途提供只读试用视图，`v2.model_trials` 沿原 `MemoryTurn`、模型发送、回执与金额服务执行；服务器逐次通过 `server_model_wire_owner_for` 取得原活动请求或任务租约。`ProviderConnectionManager/ModelTrialPanel/ProviderOperationRecovery` 复用原设置组件，`providerOperationJournal` 复用逐编号命令存储，刷新只回读操作或明确取消未受理编号。本轮真实权限拒绝、低余额、中断恢复与跨进程存储检查见任务记录，真实上游成功仍待验。

- 远程订阅回调（2026-11-04，G04）：`ChatGPTSubscriptions.complete` 与原 loopback listener 共用 `_claim_callback`、PKCE、nonce 及真实凭据保存流程。`v2.subscriptions` 的 `POST /api/v2/settings/subscriptions/login/{attempt_id}/complete` 只解析当前尝试的完整回调地址，校验一次性领取、有效期、设备与目标账号资格，以及分配和方式修订；不请求粘贴地址，不回显授权码。`status` 只为原 owner 返回未过期且未领取的原授权地址，地址只留内存，领取、取消、过期及关闭时清理，HTTP响应为no-store。`ChatGPTSubscriptionSettings` 以内存输入和真实进度回读完成交互，领取后隐藏旧授权链接，取消、身份变化或提交后清理输入。真实账号授权兑换仍需对应运行条件。

- OXR 图片与 PDF 识别：`shared.llm.oxr_gateway.OxrImageGateway` 接入既有 `ModelConfiguration.complete_vision`。严格匹配 OXR-1.0 和官方免费域名或 loopback `/v1`；每张图片或每份完整 PDF 一个受管 POST 和调用回执，共用总期限，重用原外发复验及独占连接传输，未知用量保持。`shared.llm.pdf_input.pdf_content` 使用 pypdf 校验原始 PDF 并形成仅供 OXR 使用的内部内容；`v2.image_read` 沿受管 file/PDF 原件身份冻结并复验 OXR 目的地，复用原 image_ref 合同。`WorkspaceIntake` 接纳扫描 PDF 后沿既有处理租约读取，整篇 Markdown 成为 source_text 后进入原整理及证据流程；私密及外发关闭使用本机提取，空文字明确失败。普通模型继续使用原网关。

- 音频原句（2026-10-25）：`v2.audio_positions.AudioPositions` 复用受管转写凭证和 `_segments_text`，逐字核验后将 Unicode 字符窗口映射为秒数；资料库片段接口复用受管原件、已有 WAV 派生及分段函数，在请求缓存目录生成最长 90 秒的本机 WAV 并清理。`AudioEvidenceClip` 复用 `libraryApi` 的认证请求与请求范围控制，按项目、原件和窗口回收播放器、请求及 blob URL。按用户要求只做静态审阅，测试、构建和运行验收均跳过。

- 原生模型金额接点（2026-10-24）：`model_costs` 在原 `Handle.invoke_wire` 的实际 handler 内预留金额，原调用回执先保存，随后按领域用量结算；缺回执在 handler 返回前收口。`ServerUserPool.job_lease` 与同一金额 owner 的 `job_scope` 绑定真实调度和资源租约，退出后复制的执行上下文失去资格。`v2.server_model_process.model_process_origin` 供进程中断恢复核对同一系统及目录、数据库物理身份；组合根启动和授权钱包读取共用，复制件保留预留。

- 模型额度错误（2026-10-24）：`memory_app.model_billing_errors` 将有限的公开原因映射到 HTTP 状态与安全参数，供原问答内核、工作台、失败持久化和 SSE 重接共用。`workbenchApi` 按同一原因显示短提示；重复幂等请求与流重接读取原失败结果。

### 2026-09-29 旧审核可靠性复用

- `workspace_intake._run_lease_operation` 供本领域心跳与取消共用独立的有界线程执行容量，避免模型任务占满默认线程池而无法续租。仅明确SQLite busy/locked最多重试三次；成功发布前停止调度并有界结算在途心跳，继续依赖ProcessingLease的run/instance/到期校验。该辅助能力留在实际owner，不增加全局业务中转。

## v2 与 shared/ui（重构新增，执行者按任务登记）

- 2026-11-02 生成服务商接入：`features/settings/ProviderConnections.jsx` 导出的 `ModelConnectionForm` 由设置与 `WorkbenchHome` 共用，参数为真实 `row/mode/preset/api/run/busy/onSaved`。首次编辑绑定配置修订，换地址要求新密钥，保存沿原 `saveModel`，外发保留用户当前设置；独立 `ProviderConnections.css` 随组件加载。服务商预设只填表，不构成连通性证明。

- T15.3已有owner接点：`ModelConfiguration.internal_local_key_provider`仅实际wire注入，快照和generation guard保持；`RealtimeAsrTicketAuthority.consume_subject/consume_server_ticket`复用原一次票据仅用于server ASR；`serve`server工厂绑定实际CLI端口，desktop原import-string合同保持。

- T15.1识图公共接点：`shared/llm/image_input.image_content`将已读图bytes转现网关content，`memory_app/local_image_provider`优先已保存OCR命令，Linux可选`core/product_core/rapidocr_provider.RapidOcrImageAdapter`，包与五资产齐备才构造，不下载。`ModelConfiguration.update_vision_mode/vision_binding/complete_vision`共用密钥owner与网关，独立vision许可/CAS；`kernel/image_read.read_images`复用MemoryTurn、structured输出与actual usage。

- T15.1冻结与图读模型：`v2/image_read.freeze_image_request/validate_image_request/frozen_image_messages`绑定上传owner、原图身份/顺序、精确请求和版本map；`group_entries/uploaded_images/effective_image_read/image_inference_for_document`复验scope/run/封印owner修订及确认正文，不公开磁盘路径。`image_markdown/image_only_draft/read_uploaded_images`将OCR与L1看图模型推断分开，纯图不编造摘要事实。

- T2.5 短认识与身份读模型：`v2.insight_generation.generate_insights` 只产生 pending 候选；`v2.insights.resolve_insight/insight_view` 通过真实发布关系解析别名，按完整 WorkScope 隔离并复用领域资格。验证：`tests/memory_app/v2/test_insight_generation.py`。

- T6.2 本地图片：`v2.intake_media.read_uploaded_image` 复用现有 OCR 配置及 LocalCommandImageOcrAdapter；只读授权投影来自当前项目/租约的真实上传文件，路径限定 workspace，文件身份前后校验。SOURCE_READERS image 仅在未确认处理阶段写正文，失败安全映射，不自动开启或发布认识。验证：`tests/memory_app/v2/test_image_intake.py`。

- T6.2 本地视频：`v2.intake_media` 提供视频扩展名/2GiB预算；SOURCE_READERS video 复用原音频转写链，云端既有PyAV派生、local先提轨，checkpoint继续绑定视频原件identity与audio输出。仅视频扩容，原件下载支持video。验证：`tests/memory_app/v2/test_video_intake.py` 与真实multipart内存验收。

- T5.1：`memory_app/v2/settings.py` 编排安全模型读模型、私密项目 CAS、有效私密资料及真实外发回执，复用 ModelConfiguration、SourceEgressService 和既有 ASR 安全读取；各段独立修订。`features/settings/SettingsPage` 与 `settingsApi` 复用 Row/Switch、订阅组件和原配置/授权接口；`ProjectConstraints` 支持注入既有 API、启用数/总数、回车创建及 IME 保护；`SettingsData` 仅复用真实快照列表/创建。验证：test_settings.py、settings.test.jsx、settingsApi.test.js、settingsData.test.jsx；尚缺的契约和浏览器验收见 task.md T5.1。

- G15 本机生成资格：`local_generation_readiness.inspect_local_generation` 共用正规配置、分词器、safetensors 分片及 meta 参数形状检查，按实际目录和文件身份保存资格与加载状态。ModelConfiguration、原本机模型路由和 `localGenerationStatus` 消费同一状态；设置读取不加载完整权重。显式真实资产检查入口为 `tools/native_local_generation_check.py`，条件见 `tools/LOCAL_GENERATION_CHECK.md`。

- T5.4：`LiteLLMCompletionGateway.input_budget_snapshot()` 只读复制最后成功预算检查的数值窗口、实际输出预留和输入估算；普通/流式 ModelConfiguration metadata 转交 WorkspaceQuery，问答七类 parts 之和匹配 schema 格式适配后的实际输入估算。`features/workbench/ContextPanel` 复用 FocusPanel/LadderTrace/Row，仅消费纯数值及既有引用/回执安全字段；Workbench 条目下钻复用 libraryApi.drill 和 MarkdownBody，按项目及请求代次隔离迟到结果。干活预算、私密排除数未知，完整送入条目列表待契约补齐。验证：contextPanel.test.jsx、workbenchAsk.test.jsx 和网关/模型/问答相关后端测试。

- T5.4问补完：WorkspaceQuery._ask_context提供实际全部entries与逐条片段tokens；v2._ask_receipt复制本次外发模型/授权/修订，未知私密排除不推断；ContextPanel.entries优先完整条目，历史回执回退citations，点击沿R3真实下钻。

- T11.9 模型与读取：`kernel.product_routing.ProductGenerationRouting` 冻结公开模型配置，`ProductTaskPlanner` 通过既有受管网关和真实内核回执执行；`v2.task_receipt_details.task_receipt_details` 投影当前子项工具状态及召回标题/正文，不返回参数、凭据或其他Turn载荷。验证入口tests/memory_app/v2/test_divided_do.py、test_task_process_recovery.py、test_task_divisions.py及tests/frontend/taskDivision.test.jsx。

- T14.7价格声明与计算：shared/llm/model_capabilities.py的prices与model_prices.ModelPrices/validate_rates/calculate_cost只依赖标准库，精确官方身份及有效时间选CNY费率，Decimal计算完整input/output/cache分账；未知或观测不完整返回None，不兑换外币、不套代理价格。

- T14.7冻结价格旁路：ModelConfiguration.model_prices/update_model_prices/price_wire_sink复用现网关与原WireHandle，memory_app/model_costs.PriceRecordingSink只写白名单公共身份及费率到v2_model_wire_prices，v2_model_prices独立CAS同时校验配置修订，不改外发授权修订。kernel.receipt_projection.aggregate_cost按canonical attempt聚合一次，旧记录不初始化、不迁移、不按现价回算；question_receipt可注入既有records只读投影。

- T14.7价格接口与展示：GET /api/v2/settings的model[purpose].pricing及PATCH /api/v2/settings/model-prices复用设置入口，独立expected_revision/expected_configuration_revision；ChatCompletionStreamChunk.cache_observation默认None，仅透传实际已报告缓存。frontend shared/lib/modelCost.formatModelCost按十进制半入四位，未知为—，设置表与ContextPanel复用Row/mono token。验证test_model_prices、test_model_costs、test_settings_prices、test_model_cost_stream、modelCosts.test.jsx及相关原模块。

- T14.9快模型：ModelConfiguration.fast_model/update_fast_model/freeze_auxiliary_binding/for_auxiliary复用原治理网关，独立selector与父generation/mode CAS，不改public/snapshot或暴露密钥；kernel/aux_routing在调用者身份事务stage选择、真实接受后投影独立不可变路由，历史缺绑定沿主路由，修订漂移拒外发。现receipt_projection按真实wire模型投影费用；v2/settings与既有设置UI单一配置入口，v2/multi_query保序并发并等待真实worker失败/取消结算。验证fast_generation/fast_generation_modes/fast_aux_calls/fast_model_settings/parallel_multi_query与fastSettings。

- V1 本机文字向量：`local_vectors.VectorWorker` 共用进程内 CPU 编码器，查询优先、文档按批让出；`LocalVectorTransport` 保留原冻结配置、来源与 MemoryTurn 回执。`v2.embedding_settings.EmbeddingSettings` 只写模式、安装和索引旁路，模式切换保留外接配置；安装权限委托原 ServerUsers。`v2.embedding_index.EmbeddingIndex` 为认识 L3 整段、整理稿 L1 与原文 L0 分块补算四键缓存，复用原 DailyJobs 调度及安装、模式切换、记住完成触发；`local_vectors.load/unload/runtime_status` 是模型绝对目录唯一生命周期 owner，默认未加载，卸载完成前禁止新 worker；session 加代数防止卸载重载后接纳旧结果。设置沿原资源管理授权显式加载，完成后触发索引；查询、索引和兼容预热入口不再隐式加载，卸载保留权重与缓存。`local_vector_assets` 是唯一官方文字派生安装 owner，CLI 与设置均委托它；官方 safetensors API 选择 413 个文字参数，配置关闭视觉和音频，manifest 明确派生来源与字节校验，暂存后原子发布。`vector@1` 登记模型、256 维度、前缀与资源限额；SettingsPage 沿用 Row、Switch、token 和原请求 scope。

- 独立私有向量服务（2026-10-10）：`v2.vector_server.create_app/main` 复用 `local_vectors.load/unload/runtime_status/encode_request` 与唯一文字资产安装入口，单进程提供模型列表、文字向量和带修订的运行管理；CPU、CUDA 或自动选择由服务启动配置决定。推理与管理使用不同 Bearer 密钥，未配管理密钥时禁用加载/卸载；HTTP 不保存资料库或正文。`retrieval_models.SelfHostedVectorTransport` 为自建模式补齐问题/资料角色和 `embedding_settings.server_embedding_profile` 配置身份，服务编码前精确复验；保留配置、来源、外发复验与调用回执，外接协议不变。自建缓存目前按提问填入，没有远程后台全量补算。部署说明与 systemd/Caddy 模板见 [docs/vector-server.md](../vector-server.md)，真实 Linux、GPU 与联通尚未验证。

- T14.5服务商暂存设置：`features/settings/ProviderStoreField` 在生成展开区复用 Row/Switch、useRequestScope 与原用户空间事件，默认关、仅 API 能力 available 时显示，订阅与本机隐藏；`providerStoreApi` 复用原 settingsRequest/productFetch，以原三修订 CAS 保存选择，拒绝保持原值，旧用户迟响应失效。没有新增 CSS、token 或依赖。新设置六节点、原 settings 十三节点（真实 RED 后仅补后端 HTTP unavailable 夹具）、快模型两个页面节点与生成价格三个页面节点共二十四项通过；后两组只验证原页面断言，不代表未隔离的能力 HTTP 边界通过。浏览器待既有 Q52；原 Do 消费者复审冻结，完整 T14.5 未完成。
