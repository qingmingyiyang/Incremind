# 界面与共享组件

[能力索引](../../COMPONENTS.md)

- 认识编辑与导航保护（2026-11-05，G09）：`LibraryInsightEditor.InsightEditor` 提取原认识详情编辑器，默认调用个人 `libraryApi`，可注入读取与编辑接口及实际 namespace。原正文、条件与409版本比较保持；`DraftNavigation.useDraftNavigation/DraftNavigationDialog` 共用于详情编辑与原 `InsightReviewQueue`，以真实身份、活动范围和原请求保护待切换动作。个人资料库的场景、层级、搜索、筛选、下钻、面板关闭及外部导航消费同一守卫。真实浏览器检查取消保留正文和条件、明确放弃后单次切换；模块检查使用 `tools/check_shared_library_ui.mjs`。

- 用途诊断与凭据草稿（2026-11-03，G15）：`v2.purpose_samples/purpose_tests` 使用固定公共样本和逐编号命令，经原识图、搜索、TokenHub-ASR网关与原金额owner执行。注册样本逐次核对真实catalogue内容，临时资产引用和文件分别清理，失败可仅恢复同编号清理。`PurposeTest` 复用设置状态与持久命令存储。`credentialDraft` 供用途密钥和网站Cookie表单保持内存输入、明确核对版本，并阻止迟到成功清除后续编辑；身份或会话切换清除秘密。

- 认识审核导航保护（2026-11-03，G02）：`InsightReviewQueue.requestNavigation` 通过 `onNavigationGuard`、`Library` 与 `AppRouter` 连接项目、场景、主入口及浏览器历史。未保存正文由原编辑器保留，复用 `DraftConflictView` 和原保存 CAS；保存成功或放弃后执行待导航动作，取消保留原页面并恢复历史位置。历史恢复按实际条目 key 区分同一 index 的不同地址；身份变化作废待执行动作及旧响应。

- 约束有效日期与实际输入（2026-11-04，G15 A）：`features/settings/constraintDates` 供 `ProjectConstraints` 编辑并保存原日期，复用 `recognitionApi` 与 `ProjectConstraintService`。`v2.project_constraint_input.ProjectConstraintInput` 在原单次admission中冻结完整活动集合，空集合也保留；普通问答和内置干活最终消息消费同一快照，token预算、每次发送及原事务保存前复验。`ReadControl` 同时保留原outcome/style验证。`v2_project_constraint_admission` 在原私有records事务只初始化一次逻辑空间生效边界，真正旧接纳及首次捕获的prepared原请求保留兼容；重建及整库副本不更新边界。日期开始包含、结束不包含，失效、修订变化及超限明确拒绝。场景和点名的未挂载控件继续按后续功能登记。

- 场景目录（2026-11-03，G15）：`features/settings/ProjectScenes` 供原项目表单添加及移除场景，沿 `settingsApi.saveProject` 的真实项目 CAS。组件保留等待期间的新输入，并按用户空间拒绝迟到响应；后端只修改场景目录，原件和归属记录保持。

- 接入表单修订恢复（2026-11-02）：`ProviderConnections.ModelConnectionForm` 在父配置变化或真实 409 后保留地址、模型及密钥草稿；通过原 `api.load` 读取当前配置，用户重新核对后更新保存基线。设置页与首次使用首页共用，保存成功清空密钥，保持原生成启用及外发许可。设置页、首页和同页用途变化三条真实恢复路径通过，验收期间生成及外发始终关闭。

- 生成接入地址与旧方式恢复（2026-11-02）：`features/settings/modelEndpoint` 的 `apiEndpointError/isLocalModelEndpoint/localBaseUrlForMode` 按既有后端地址约束处理。服务商接入拒绝本机及远程 HTTP 地址，显示提示并保留密钥草稿；仅在旧方式 `revision=0`、首次选择 API 且备用地址无效时复用原默认本机地址。真实界面完成旧方式恢复、四类地址禁止发送及官方 HTTPS 配置保存，生成与外发始终关闭；38 个地址样例与原后端校验一致，三项模式边界与三模块定向编译通过。以上验证配置存取与恢复，模型调用为 0。

- 界面功能核对（2026-11-02）：工作台、资料库、伙伴和六组设置已逐入口静态追到处理函数、真实 API 或领域服务；展开、选择、草稿及导航入口对应实际页面状态。模型接入与外部客户端的真实交互验收范围见上文及 `docs/agents.md`；最终只读核对 11/11 通过，模型尝试为 0，偏好与模型配置已恢复且不含真实密钥。

- 工作台输入草稿（2026-10-24）：`shared/lib/workbenchDraft.useWorkbenchDraft(projectId, userEpoch)` 由 `AppRouter` 调用，沿 `userStorageKey` 按用户空间和项目保存文字、明确意图与范围，附件保持当前页面内存。实际 `Composer` 接受发送后清除已提交内容；空间代次隔离旧回调，跨项目迟到接受仅结算仍与该页面最后保存内容一致的草稿，保留后来编辑。存储不可用时保留当前输入框内容。

- S1 字节显示（2026-10-24）：`shared/lib/formatBytes.formatBytes` 将实际非负字节值以 1024 进位显示为 KB、MB、GB，最多两位小数；缺失及无效数值保持 —。设置备份、音频上限与账号空间用量共用，原接口与存储单位保持字节。验证 `settingsByteFormat.test.js`。

### 依赖方向

- 前端页面装配业务hook和视图，hook按需调用API与shared；shared不反向导入业务页面。

### 2026-09-29 旧审核可靠性复用

- `LegacyReviewPanel` 复用 `browserStorage`、`removeStoredItem` 与 `useRequestScope`。按项目和材料隔离编辑会话，故障分支不访问本机草稿。组件内Map只保护本次面板生命周期，缓存失败时应及时保存。旧raw缓存的兼容读取与v2迁移规则见下方2026-09-29修订保护记录。

### 2026-09-29 旧审核修订保护与列表读取

- `shared/ui/DraftConflictView.jsx`是整理稿修订冲突的纯展示组件，调用方传入原版、服务端、本地字段和选择回调；不承担请求、缓存或领域状态。

### 2026-09-30 新旧审核的文档来源权威

- 认识编辑会话：候选与Markdown修订冲突复用`DraftConflictView`，各调用方保存自己的服务器基线和本机稿，不把状态职责交给展示组件。认识工作台刷新复用`useRequestScope`，核心失败保留同项目编辑会话并阻止父级保存/执行；辅助失败独立提示。`recognitionMarkdownDraft.rebaseRecognitionMarkdown`只将已识别v2稿的可编辑正文和条件放入当前服务器导出外壳，用于明确保留本机及自己保存后的继续编辑；无法识别或被修改的身份外壳保留原文本供核对。保稿限定同组件、同项目、同一认识身份，切认识、项目或路由不会恢复上一身份的未保存稿。

## v2 与 shared/ui（重构新增，执行者按任务登记）

- S2 控件四种可点样子（2026-11-14）：`shared/ui/Button.jsx` 的 `variant` 必填，只接受 `primary`（这一屏最该做的事，每屏最多一个）、`outline`（次要动作）、`row`（打开下一层或跳转，整行带 `Icon` 的 `chevron-right` 箭头）、`link`（句子里的动作，继承所在句子字体）；未知样子抛出错误。默认 `type="button"`，`disabled`、`aria-*`、`onClick`、`className`、`title`、`ref` 等原生属性原样透传。样式在 `atoms.css` 的 `.ui-button-*`：悬停（红底 `color-mix` 加深，描边与整行 `--sunk` 底，文字下划线转 `--ink`）、按下 `scale(.97)` 并 120ms ease-out 弹回、`:focus-visible` 红色焦点环、`:disabled` 半透明；`prefers-reduced-motion: reduce` 取消缩放保留颜色；可点高度桌面 40px、手机 44px。新写可点按钮优先用它，不再为单个页面另写按钮样式。同批：`Switch` 滑块与底色 150ms 过渡、悬停加深、透明伪元素补足可点高度；`Row readOnly` 悬停无底色、默认光标；输入框悬停边框 `--muted` 写在设置页共享输入规则与 `Composer` 外框。没有样式类的原生 `<button>` 个数由 `tests/frontend/bareButtons.test.js` 用 Vite 导出的 oxc 解析器清点，记录值只许减少。验证：`tests/frontend/buttonVariants.test.jsx`、`tests/frontend/bareButtons.test.js`

- S3 工作台首页（2026-11-14）：`WorkbenchHome` 在输入框下方最多两行，均用 `Button` 的 `row`：有待确认时显示状态点、数量和待确认，去资料库逐条确认；有对话时显示接着聊和最近一条对话标题（`data-user-content`），打开该对话。读取失败的重试行保留；首页只读认识与原件两层，原件数量只用于判断首次使用。`Composer` 工具条只有文件、录音、发送；`#` 与 `/` 仍由输入弹出原菜单，`/` 菜单新增执行者一项（需 `onExecutor`，附件或非干活意图时停用），可选 `executor={ label, unavailable }` 显示在菜单提示和发送范围一行（`@名称`）；原 `tools` 工具槽与 `ExternalExecutorButton` 移除。发送范围和动作一行只在有输入、附件、指定范围或动作（含外部执行者）时出现。验证：`tests/frontend/workbenchHomeBudget.test.jsx`

- 2026-11-02 输入快捷与试问：`shared/ui/Composer` 的 `projects/onExecutor/onAutomatic/onRemind/onPrefill` 沿原输入、草稿及外部执行者准入提供项目场景、动作和执行者菜单；方向键、Home、End、Enter、Escape 与输入法保护共用。`AppRouter` 承接一次性 `compose_text/compose_scene` 提议，已有草稿时显式保留或替换；`insight_id` 与伙伴 `tab` 沿真实页面定位。验证见 `work/ui-redesign-20261102/{composer,project,scope}-results.json` 与72组界面矩阵。

- T15.3客户端：`shared/api/deviceTransport.productFetch`为16默认消费者复用同源凭据与redirect:error，保留注入fetch/signal/SSE/上传/重试；初次加载读持久槽，配对/清除后当前会话身份优先，即使Storage写入/删除失败。`ProductFileLink/downloadProductFile`认证原件下载并复用scope失效保护，外部/desktop链接保持原能力。

- T15.3设备页：`DeviceGate/SettingsDevices/devicesApi`复用Row/token、fragment一次兑换、设备作废和平铺响应、倒计时与过期变淡，迟到回包隔离。QR复用后端qrcode，开发zxing-cpp真实解码；195后端/257前端/构建/12导入契约通过，真实浏览器/手机Q46。

- T12.5展示：`shared/ui/CandidateHint`复用Icon，Library与InsightLinks/ConsolidationSuggestions复用Row/FocusPanel展示旧认识及只读来源；建议到我用人形图标，到其它项目用#项目标签，确认/合并/取代均由人操作。验证38后端430项、7前端54项及12导入契约，浏览器Q45/真实质量Q10。

- T15.1上传与展示：`WorkspaceItems.create_upload`同TX创建一组一原件及索引，`WorkspaceIntake.add_images/read_images`执行总预算和失败清理；WorkspaceReview复用看图markdown callback，ProcessingLease同TX封印sidecar修订。工作台images读取/下载、DraftPanel顺序附件和设置vision行复用shared/ui，晚到回包按project/item隔离。验证test_image_read、test_image_groups、test_vision_intake、test_image_intake及visionSettings/visionTray与相关旧模块；实际292后端/80前端通过。

- 用户追加U1：共享Shell日期恢复胶囊样式，日历图标通过现有Icon的calendar键复用lucide CalendarDays；日期time语义、当前短日期文本与移动布局保持，配色仅用现有token。验证：shell.test.jsx 10通过、构建通过；浏览器截图受客户端拦截。

- T4.6 修订：`features/library/LibraryTools.MemoPanel` 只读复用 mental_models，未知日期/依据数显示—，无模型写调用；`features/settings/ProjectConstraints` 提取原约束CAS编辑供T5.1复用，迟到写结果按项目/卸载隔离。`FilterBar`可选filters/label复用整理稿三档，默认认识筛选不变；`LibraryRead.docs(include_archived)`仅内部展示资格，notes/sources保留遗忘稿，summaries及召回仍排除。验证：library.test.jsx、libraryTools.test.jsx、test_library_read.py。

- Row展开语义：shared/ui/Row的可选expanded属性映射aria-expanded，设置模型、隐私、项目和备份行复用；未传入时不输出展开状态，原选择语义保留。验证settings.test.jsx、settingsData.test.jsx及shared/ui/rowReadOnly.test.jsx、atoms.test.jsx。

- T7.8 F5：shared/lib/responseJson.js统一响应边界，readResponseJson在解析前将5xx映射server_unavailable，解析失败映射invalid_response；两者带status及既有中文短句，不暴露服务正文。资料库、工作台、设置、认识、ASR、订阅与伙伴前端复用；业务4xx继续由原调用方处理，认识非JSON错误同样收敛。AppRouter失败轮询有界指数退避、成功重置，维持项目切换取消旧请求。验证requestErrors/appRouter及直接消费者测试。

- T7.8 P3：Shell显式导航名称，active=companion标记头像；LayerTabs的counts[key]=null显示未知—，未传值保持默认0。MarkdownBody新增可选omitEmptyArtifacts，仅隐藏单独内容为：。。的段落，正文中标点与默认调用保持。shared/lib/time.formatLocalShortDate复用补零逻辑，显示本地MM-DD HH:mm，空/无效时间为—。验证parityPolish、appRouter、library、atoms及markdownBody。

- T7.8 F6：OriginalPrivacy复用Row/Switch，libraryApi.sourcePrivacy/setSourcePrivacy按原件源修订与策略修订双CAS并刷新；SourceEgressService.policy及original_sources提供类型化原件身份/精确确认别名/L0继承，与v2/settings私密列表共用。source_snapshot比较物料身份而不抹去私密；research_reads/research_packets为无正文持久证明和终态brief绑定，research_sources的ReadRegistry/ReadPlanner通过app.state注入读工具及发送前边界。memory_app/transaction_records.TransactionRecords可嵌套借用同一事务，v2旧导入兼容；JsonObjectStore.locked串行sources/memory_persona/project_skills读写，incarnation识别来源删后重建，不用于正式数据迁移。验证test_original_privacy、test_workbench_do_agents、source_egress/packet_egress、intake_authorization及originalPrivacy.test.jsx。

- T7.2 保留能力迁移：`shared/api/recognitionApi.js` 与 `shared/api/workspaceApi.js` 保持既有参数、错误解析和修订合同，供当前工作台、资料库及旧任务重试复用；`features/library/VersionHistory.jsx` 保留历史读取展示；`shared/lib/projectId.js` 保留桌面导航项目键的裁剪、长度和控制字符校验。伙伴 API 与 DesktopPet 原位保留。验证：recognitionWorkbench、workspaceApi、versionHistory、webEntry、AppSameViewNavigation。

- T12.18界面信号：shared/signalsApi复用productFetch与原URL owner，有限128项会话去重、epoch失效与AbortController，无正文/持久队列/重试；CitedAnswer只移除合法角标并保真实局部Range，Workbench复用Icon/FocusPanel处理复制回显和pending查看，Library复用原scope/generation资格。SettingsData复用Row/Switch与实际devices mode，CAS关闭、三秒同位清除/可点击回读重试；过期关闭失败不覆盖后来epoch。变基后17新usageSignals与原60共77前端、43后台、构建及12契约通过；浏览器Q57待集中。

- T12.20纠偏界面：SignalReviews/useSignalReviews复用Library API、useRequestScope、Row/FocusPanel/Icon和原下钻，项目与CAS批处理、0.2秒淡出、返回及迟回调失效保持。读回清单仅清除已移除或修订变化的勾选，同ID与revision保持；换项目清除勾选。降权认识复用forget(false)，整理稿restore_document_preference通过原库事务与双修订CAS恢复旁路，归档优先原restoreDocument，只读不显示写操作，恢复不改变核对状态。Q61修复15新后端、54原调用方、8新前端、40原调用方与3精确契约分别通过，源码提交3f0ac8812b；Q61四布局批处理和五对象恢复已通过，T14.11实际停下随任务补验。

- T15.15 本机对话分享：`shared/lib/conversationSnapshot.js` 只冻结问题、回答和普通引用标题/片段，移除已识别角标，画像、用量及内部身份不进快照；`readingMarkdown.js` 复用原 unified/remark AST，仅移除阅读器既有根级系统标记节点，MarkdownBody 共用同一判断，原稿与坐标不改。`ConversationSharePreview` 复用 FocusPanel、Icon、StatusDot 和 useRequestScope，引用可逐条移除，关闭/换范围作废迟到导出并回收 URL；`conversationImage.js` 用原 token/字体、Unicode grapheme 和原换行生成完整 PNG 分页，不读取远程图片。Workbench 的 ASK/灵感及真实 DO/记住整理稿入口共用，后两者沿 recognitionApi.loadDocument 读原修订。新39及原工作台52节点、3相关导入契约通过；平台替身覆盖边界和未完成的服务器/Q66见 task.md。
