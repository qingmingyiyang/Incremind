# 外部 agent 与技能

## 方法发布、同步与每周回顾

- 资料库按用户所选目录上传 `SKILL.md` 及相对路径。`SkillImports` 保留导入版本的原始内容，按名称归组并计算两边重复、同名不同和单边技能。用户点接管后，服务器记录导入版本、目标设备类型及发布回执。同步程序逐字节核对本地原文，初次接管只写标记；撤回时保留原有目录。可通过同一面板明确发布到另一边。[导入界面](../../src/frontend/src/features/library/SkillImportPanel.jsx) · [导入服务](../../src/backend/memory_app/v2/skills/imports.py) · [导入与接管记录](../../src/backend/memory_app/v2/skills/import_records.py) · [同步文件操作](../../apps/sync/incremind_sync/files.py)

- 用户明确发布、更新或撤回一条方法时，`SkillPublications` 在同一事务中保存状态与回执。`skill_render@1` 负责生成技能文件，`receipt_history` 负责展示回执。清单读取时重新检查外发权限、来源资格与私密状态。来源修订发生变化后，清单继续提供上次发布的版本，直到用户更新。[发布服务](../../src/backend/memory_app/v2/skills/publications.py) · [渲染策略](../../src/backend/memory_app/v2/policies/skill_render.py) · [回执](../../src/backend/memory_app/v2/receipt_history.py)
- `SkillSync` 按设备生成同步清单，处理写入、移除和同名冲突回报。Windows 同步程序通过设备配对访问这些接口，使用 DPAPI 保存设备钥匙，按标记识别受管目录。[服务器同步](../../src/backend/memory_app/v2/skills/sync.py) · [Windows 同步入口](../../apps/sync/incremind-sync.cmd)
- Windows 同步程序的 [使用记录增量](../../apps/sync/incremind_sync/uses.py) 只保存最小读取位置，按已确认设备事务时间保留未来事件，全部回执后推进；[官方格式解析](../../apps/sync/incremind_sync/session_formats.py) 核对 Codex 实际管理目录，以及 Claude Code 2.1.327 原生命令与加载记录中的实际目录。仅有工具名和结果的同名调用记为本机未知。[安装与验证](../../apps/sync/README.md)
- `WeeklySummary` 在一次读取中汇总待确认、需更新、冲突、矛盾、久未用与已发布的方法，并推导本人项目的投入、确认、使用和首次使用天数。四数及最近五个北京时间自然周独立于分组筛选；历史使用按发布身份和来源修订归属，纯导入不参与时延，认识来源不全时保留未知。Android 每周提醒按待处理数量通知并打开对应项目。[每周汇总](../../src/backend/memory_app/v2/weekly/summary.py) · [指标推导](../../src/backend/memory_app/v2/weekly/metrics.py) · [真实来源读取](../../src/backend/memory_app/v2/weekly/metric_sources.py) · [Android 周期任务](../../apps/mobile/app/src/main/java/app/incremind/mobile/WeeklyReviewWorker.kt)
- 使用记录开关默认关闭。服务端按技能名、发生时间和目标去重，根据发布回执核对使用归属，在读取每周回顾时汇总次数。[设置](../../src/backend/memory_app/v2/skills/preferences.py) · [使用记录](../../src/backend/memory_app/v2/skills/uses.py) · [使用汇总](../../src/backend/memory_app/v2/skills/use_summary.py)

[能力索引](../../COMPONENTS.md)

- 外部执行步骤与用量（2026-11-03，G06 A）：`v2.external_progress.ExternalProgress` 将真实已脱敏事件绑定本次请求、交付记录、公共轮次及原生执行 owner，有界保存顺序与截断信息；`workbench_stream` 的 `task_progress` 沿原 SSE 绑定和游标回读。`ExternalTaskProgress` 与 `externalProgress` 校验并展示实际步骤，未知总数保持为空，用量区分执行者报告、部分已知和未知，原生零值保留，金额保持未知。专用步骤存储错误使投影停用并标记未完整保存，执行终态仍由原 owner 与回执决定。真实无认证 Claude 失败、步骤及游标回读已核验，真实账号成功任务仍待对应条件。

- 受控外部附件（2026-11-03，G06 C）：`v2.external_task_files.QualifiedTaskFiles` 读取真实任务的不可变安全文件内容和关闭证明；`WorkspaceIntake.prepare_generated_task_files` 沿原入库准入准备资料，`TaskDrafts.attach_generated_in_uow` 在原完成事务中创建真实文字体验、带父源的原件与附件旁路。`verify_task_material` 的可选身份及单链接校验使用同一实际文件描述符，旧默认保持。原生成功交付与平台验证边界见任务记录。

- 外部客户端接入（2026-11-02）：`features/settings/ExternalAgentSettings` 复用 Row、Switch、StatusDot，常显客户端卡片与分步指南，分别投影记忆支持和应用执行器事实；刷新只回读启动登记与设置。`externalAgentConnection.readExternalConnection/clientConnectionText/harnessAuthenticationText` 校验原接入元数据，只在页面内替换完整路径参数并按所选终端引用，Harness 通过 JSON.parse 修改真实 command/args，固定 YAML 鉴权引用单独复制。项目、客户端、修订与用户代次使旧回包及复制结果失效；AppRouter 按 userEpoch 重建设置页。快照沿原 API，仅用于本机 Claude/Codex。原生 Claude `2.1.316` 发现七个工具；独立 Python MCP SDK 经真实 stdio、HTTP 和 SQLite 验证参数与未核对原件写入。12 组连接与 4 组模型提示 DOM、真实插件和代理开关、每日上限及修订冲突、两客户端快照生成与原生剪贴板写入通过，模型调用 0。完整构建、剪贴板字节回读、服务器跨用户、真实账号付费派活与远程 HTTPS 待验；用法和范围见 `docs/agents.md`。

- 外部插件修订回读（2026-11-02）：`ExternalAgentSettings.savePlugin` 在成功或冲突后使插件与连接投影失效，再经真实 GET 回读独立插件修订及客户端配置修订；三客户端六次开关、真实并发 409 后再次保存与刷新均通过。每日上限保留编辑基线，设置变化和冲突先重新核对再保存。用户空间事件重新建立设置页面，清除旧草稿与复制状态；已验证前端事件和配置回读。

## v2 与 shared/ui（重构新增，执行者按任务登记）

- T16.2 编号证据复验：`memory_app.source_egress.recognition_service(records, cache_invalidation=...)` 构造原 RecognitionService，并显式传入同模块固定 `validate_external_number` 能力。SQL 编排复用原材料解析、资格与 SourceEgress、精确选中记录和出生身份；领域消费者在调用前后比较原证明字节，缺能力拒绝 SQL，显式历史 JSON 保留独立提交核验。`original_sources.resolve_turn_material` 是原函数搬移，v2 保留同对象导出；`recognition.external_evidence_json.encoded` 是原 canonical JSON 唯一纯 owner。两个 connection 属性只委托原连接，读事务与外层提交权保持。验证：test_sql_external_input_dependencies、test_external_input_dependencies、test_external_experience_identity、test_mcp_evidence 及实际构造调用方；完整 T16.2 的冻结发送边界仍未通过。

- T16.9 方法导出：v2.skill_exports.SkillExports 复用 RecognitionService 原资格、insight_view、SourceEgressService 与同事务 reader，旁路保存源修订、原来源闭包、审阅和导出事实；saved scope 版本维持既有草稿判断。v2.skill_generation.generate_skill 复用原 MemoryTurn/freezer/辅助路由，生成前后核对原冻结输入，保存端核原 accepted request、model.completed 与最终 turn.completed；同生成键返回原草稿身份并保留用户编辑。纯 skill_export@1/skill_author@1 经 get 调用，ACTIVE 保持原样。

- T16.9 包与目录：v2.skill_package.validate_document/package_files/zip_package 用原纯路径资格和 SafeYAML scalar 序列化输出 Agent Skills frontmatter、逐步骤来源及 references/methods.md；v2.skill_folder.write_reviewed_folder 复用 ApplicationSkillVerifiedContent 的结构限额与 WindowsHandleTreeIo，create-new、句柄相对访问、精确全树字节复验；不同目录内容拒绝覆盖，相同内容支持 SQL 事实失败后的重试。无文件摘要、自动安装或来源正文修改。

- T16.9 前端：SkillExportPanel 与设置 SkillExports 复用 Row/Switch/FocusPanel/Icon/useRequestScope；libraryApi 沿原 productFetch 提供来源、草稿 CAS、审阅、生成、zip POST 与双 CAS 本地目录导出。新 DTO 显示需更新与可用能力，迟回调按 scope 失效。验证 test_skill_exports/test_skill_export_routes/test_skill_generation/test_skill_folder 与 skillExports/libraryApiSkillExports；服务器用户域和 A/B 待确认改进入口继续依赖原阶段 16 接入。
