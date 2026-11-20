# Agentic RAG

当前默认组合为 `compose@37 / ladder@15 / retrieve@9 / rerank@2`。模型自主决定检索、阅读、继续调查或追问，事实回答继续经过原有出处校验。

模型先判断这一轮是否需要检索，再选择查询或阅读工具。每次工具返回的真实结果都进入下一次模型请求，由模型继续调查、交给原回答流程，或明确追问缺少的条件。

| 阶段 | 行为 | 本项目中的对应能力 |
| --- | --- | --- |
| S1 朴素 RAG | 固定检索，再生成回答 | 作为演进起点；旧检索版本保留显式回放 |
| S2 自主检索 | 模型决定要不要查、搜索词、阅读对象与是否继续 | 有界决策循环；搜索和阅读结果返回模型后再判定 |
| S3 多源调查 | 结合本地资料、技能说明与网页结果继续查询 | 复用记忆四层检索、当前项目已启用且适用技能的只读加载及已配置网页搜索 |
| S4 多轮协作 | 缺少条件时显式追问，收到补充后继续 | 同项目、同线程的真实待补充状态承接原问题及新增条件 |

```mermaid
flowchart TB
  Q[问题与已给条件] --> D{模型判断}
  D -->|搜索或阅读| T[受控工具<br/>项目资料 · 适用技能 · 网页]
  T --> O[真实结果与可用出处]
  O --> D
  D -->|回答| A[原两轮回答流程<br/>事实草稿 → 复核 → 引用校验]
  D -->|缺少条件| C[明确追问]
  C --> U[同项目同线程补充]
  U --> D
```

## 工具与资料范围

- **本地资料**沿用项目、场景、来源修订和私密范围。搜索给出真实目录，阅读只接受目录中允许的对象与范围。`summary` 阶段包含认识 L3 和摘要 L2，再沿认识与文档关联读整理稿 L1、原件 L0。当前层没有合格候选时，同一次查询依次检查下层，在首个有候选的层停止；已经查过的空层与实际命中层均记录在调查深度中。有上层关联时，下层仍须满足原关联资格。真实正文、坐标和引用身份继续由原资料服务读取和校验。
- **技能**复用已有目录、加载器、绑定及原启用与适用性规则，只有当前项目已启用、符合触发条件、任务种类及所需项目和来源上下文的技能才可读取。说明用于安排调查，不自动成为事实依据，也不授予脚本执行权限。
- **网页**需要先在设置中配置并启用搜索用途及其外发权限。模型可以看到工具当前是否可用；未配置或未启用的网页工具返回不可用状态，供模型改换来源。各次实际搜索保留自己的查询、真实子轮次、结果、权限闭包与回执；引用仍对应产生该结果的搜索。成功和失败搜索的实际调用都保留用量归属，未知用量继续标为未知。

记忆的定义保持为原件 L0、整理稿 L1、摘要 L2、认识 L3。调查中的深入阅读表示从概览追到正文与原件，不产生新的 L4 记忆层。当前工具范围不包括任意业务表查询、运行日志读取或任意命令执行。

## 继续、回答与追问

模型读取已有结果后再决定下一步。每次提问最多 6 次调查决策，单次决策的有效期限为 20 秒；重复工具操作、连续两步没有新增资料或阅读深度、完整输入容量不足、决策超时或次数用尽时结束调查。停止原因只说明执行为何结束，不证明证据已经语义完整。

新组合允许最多 9 个嵌套模型句柄，分别供最多 1 次历史压缩、6 次调查决策和原作答流程的 2 次主要调用使用。这是内核的句柄额度，实际传输次数、重试、搜索调用和费用按各自真实回执计量。

进入事实回答时，由 `compose@33` 沿原两次主要调用形成草稿、复核纠正并校验引用。明确会话或记录日期须匹配同一来源冻结标题或非引语日期头的唯一日期；该资格只用于记录上下文，事件日及计算引用继续原校验。原件资格、修订、私密、遗忘与外发权限在派发和结果使用时继续复验，历史对话只用于理解条件与指代。

只有同项目、同线程最新一轮的真实追问才能等待补充，其标记须与已完成轮次及原模型决策相符。后续补充即使没有问号也能承接原问题；已解决的追问不再恢复，不同项目或线程、显式记住等操作不继承。补充的条件用于新一轮调查，旧历史不替代本轮资料证据。

普通回答路径没有可用资料时，保留原无匹配落点，日常项目仍可沿原入口转到相关项目。模型正在明确追问时保留当前对话，等待用户补充。

## 版本与验证边界

自主循环自 `retrieve@6` 引入。`retrieve@7` 的通用提示要求清空各动作不适用的字段，并在缺少决定答案的产品、版本或环境等必要条件时先追问。当前 `retrieve@8` 继承这些规则，并在当前层为空时，复用同一次查询的合格候选依次检查下层。该检查沿用原六次决策、连续两次无进展和最多八条结果的预算；有候选即停，搜索次数与模型请求保持原规则。`compose@33` 修复同源会话日期上下文误拒，`ladder@15 / rerank@2` 保持；旧检索与回答版本可显式回放。

原固定开发集的 12 题属于 `compose@30 / ladder@15 / retrieve@5 / rerank@2`。2026-10-21 完整原文复核同一批冻结回答为 10 正确、2 部分正确、0 错误、0 未发布；原 36 次请求、335,444 输入与 12,498 输出词元保持。各批样本、评分日期、失败与用量见 [测评总览](evaluation.md) 与 [RAG 试点评测](rag-pilot.md)。

`retrieve@6` 当时默认配置的完整应用工厂，已在临时 SQLite、真实 Turn 与领域流程中通过 31 个断言：重查、分层阅读、追问衔接、网页未配置及幂等。模型响应来自本机回环 HTTP 固定运输替身。

另行的隔离控制检查网页成功和失败调用的用量归属、技能资格及撤权，网页结果使用固定返回。这些控制与上述 31 个断言分别记录。这一批工程验收未增加付费模型调用，也不提供真实模型的回答正确率、检索质量、耗时或费用结论。

2026-10-15 的真实 DeepSeek 验收在两条预索引合成场景中，最终以 `retrieve@7` 完成三个工作台输入、17 项功能检查：搜索和阅读后再判定、真实追问，以及同线程无问号补充后的承接。追问正文也含条件差异说明，但该轮没有主要作答调用或正式引用，不计作最终引用审阅后的事实回答。

首轮 `@6` 的决策字段失败和第二轮 `@7` 的内部历史证明重复展开失败均保留。三期共 38 次真实模型请求、51,797 输入 / 4,877 输出词元，未知用量 0，未核实货币费用。真实逐轮结果与耗时见 [测评总览](evaluation.md#agentic-rag-真实多轮验收)；这些少量功能样本不代表总体正确率、真实网页或向量质量，也不提供性能提升结论。

## 初检快路径候选（未默认启用）

`retrieve@10` 是独立候选，默认仍为 `@9`。离线应用测试通过既有策略配置显式启用，并把版本冻结到同一 Turn：

```python
from backend.memory_app.v2.policies import override

with override(retrieve='@10'):
    # 在隔离应用中发起正常的工作台 ask 请求。
    response = client.post('/api/v2/workbench/turns', headers={
        'Idempotency-Key': 'initial-memory-example'}, json={
        'project_id': 'alpha', 'intent': 'ask',
        'text': '星桥服务在开发环境的重试上限是多少？'})
```

该候选先用原查询收集 L3/L2/L1，再沿现有选材和容量合同判断。只支持明确主体、有限属性、非负整数及有限单位的单槽直述。主体保留 ASCII 标识符，并支持“两个汉字名干＋服务/系统/项目/组件/模块”的裸中文名，如“星桥服务”；其他中文名须用成对的 `「…」` 或 `“…”` 标明名称边界，内部为2至16个连续汉字。含指代、时间、量化、连接、条件或否定等保留字符的中文主体继续调查，不尝试消解自由语义；部分合法名称也可能保守回退，主体内部空白或中英混排不支持。

属性为重试上限、并发上限、连接上限、超时上限、等待时长、批次大小或缓存上限；适用条件为空或明确的开发、测试、生产、预发布环境标签。例如真实发布的认识正文为“星桥服务的重试上限为 3 次。”，适用条件为“开发环境”，可回答“星桥服务在开发环境的重试上限是多少？”及等价的“星桥服务在开发环境的重试上限为多少？”。引用名称也沿同一主体规则匹配，例如 `「星河数据平台」的缓存上限是多少？`；“几次/多少秒”这类带请求单位的问法尚未支持。只允许语法词项之间的空白，不能合并主体或数字内部的空白。原问题、认识正文与全部条件必须严格匹配。真实发布、当前来源资格、确认时间和有效区间、同槽全集及登记冲突、完整引用均须可核验。缺字段或无法判定就继续调查，不以相似度、词覆盖或 `heuristic_sufficient` 代替充分性证明。

满足门槛时只省去调查 decision，仍经过 `compose@34` 的事实首稿、复审和公开前引用校验。最终值或引用不符沿既有失败路径保留记录。门槛本身不调用模型；实际检索仍可能使用已配置的 embedding/rerank，不能据此承诺一次请求或几秒响应。

不满足时，首轮调查看到真实初检窗口。同一原查询补查 L0并复用已取得的上层结果，新的查询继续普通检索。前文依赖、未解澄清、复合条件、多槽、开放列举、比较、推断、不支持的时间问法不进入首版直答。只有 L0 的原文简单事实目前也继续调查；该候选尚未实现“原文已充分即可快答”。可见的历史 L1/L2 不自动视为已确认的 L3。

`trace[0].initial_memory` 记录 `route`、`reason`、`probe_collections`、`remainder_collections`、`reused_queries`、`probe_seconds` 及 `decision_invocations`。这些是实际分支和领域调用/逻辑决策次数，**不是服务商物理请求数**；物理请求、重试与实际 token 仍以原生模型尝试和回执为准，缺失用量保留未知。`route=direct` 表示路由选择，最终成功还须核同轮终态，不能把失败快答计作成功。

中文零模型链路控制通过正常工作台文本创建、整理与文档确认，再生成经历及原文候选、HTTP 编辑与确认认识，最后走实际 collector 和工作台；确认记录、有效期和来源投影由原服务产生。候选确认不能替代来源文档确认。它分别检查已确认单事实命中、未确认与已确认同槽冲突回调查，并核本地原生调用记录。整理和回答运输与用量数字为合成控制，不证明自动模型提炼的自然命中率、真实回答质量或延迟。

固定48题直接导入长对话且上三层为空，应作为原文调查回归，不能称为记忆塔评测。记忆塔场景需另用无 heldout 交叉的资料，走真实整理与人工确认、发布后冻结记忆；标准答案不参与建塔。两组分别报告路由率、质量、物理请求、实际输入/输出 token 及全部尝试的平均/中位/P95耗时，建塔成本另列。零模型合成运输控制只验证流程与计量，不提供真实模型质量或性能改善结论。

## 原文抽取快路径候选（未默认启用）

`retrieve@11` 是单独的原文候选，默认仍为 `@9`，既有 `@10` 不变。用上述 `override(retrieve='@11')` 显式启用并冻结到 Turn。该候选同一次收集 L3/L2/L1/L0，再尝试原文合同；只接纳本次完整取得的 L0 Source，不把上层认识或截断对话伪装成原文直述。默认 `compose@34` 两轮合同保持；候选接受时使用独立 `raw-answer-v1` 单轮生成及冻结证明，回调查后仍用旧决策和两轮作答。

最小支持域是开放词面的单事实问句及同形直述，例如：

| 原问题 | 完整原文 |
| --- | --- |
| 星河项目的重试上限是多少？ | 星河项目的重试上限是3次。 |
| 小明的家乡是哪里？ | 小明的家乡是“苏州”。 |
| What is the retry limit of Project Cedar? | The retry limit of Project Cedar is 3 retries. |
| What is Maya's hometown? | Maya's hometown is Oslo. |

主体和属性从原问题独立解析，不枚举业务名字或属性。只支持有限属格句法；显式环境前缀和 ISO 日期前缀必须与原文逐项一致。当前支持的环境为开发、测试、生产、预发布及对应的 development/testing/production/staging。值仅支持数值及有限计量单位、单个 ASCII 标识符，或成对引号包住的字面字符串；引用字符串保留引号及每个原字，不能借引号外附加文字隐藏限定。任意多词或未标界中文字符串不能证明是无附加条件的值，例如无引号中文姓名会继续调查，不靠无限排除词假装语义已确定。记录导入时间不替代事件日期；当前、最新、相对日期、跨记录指代、语义同义改写、开放计数或多要求问题继续调查。部分正常措辞也会因保守语法排除而回退。

原文必须是实际完整窗口中的平铺独立声明，每个非空行都可解析。标题、对话头、未知限定、否定、缺失上下文或截断窗口不能靠摘取一句证明充分。新候选只在既有窗口长度上限内补足相关完整原文的发现，保留同主体、同属性的一般声明、条件例外和未知限定，不能在发现阶段先只留下单条“足够”的材料。最终统一检查检索到的全部记录：同槽不同值、无条件问题存在必要限定，或一般声明与显式条件记录冲突，均回调查。这个检查**不证明检索范围外不存在冲突**。

原问题或原文主体、属性中的“最新、现任、截至”等明确时序修饰，以及 `latest/newest/current/up-to-date/as-of` 等英语表达，会保留原字并回调查；不会删去修饰后构造空时间合同。英语语法词按大小写折叠及空格、连字符、下划线等已允许的边界识别，也检查中文槽位中的英语混排。单条明确 ISO 日期不能证明“最新”，因此带日期又要求最新的问句仍回调查；既有不含相对修饰的日期精确匹配保持。引号内的完整字面值可以包含这些词，但不替原问题提供时效证明。裸业务名与这些语法词重合时也可能保守回退；有限语法排除不构成任意时序同义表达的语义识别。

单次生成返回回答、完整引文、unit及主体/属性/值/条件/时间的结构覆盖。程序重新从原问题和原文解析这些字段，逐项比对，模型不能删减槽位或用 `covered=true` 自证充分。最终只发布原文的完整值或整条声明，程序加引用及“检索到的原文”范围说明；任意释义不在该合同内。来源必须具有现有接纳 owner 的确认状态、hash、项目、URI和时间，并在派发前后、发布前复验真实修订与外发资格。

验收不足或稳定的生成失败会复用初检缓存进入调查，不再重复同一查询；已有引用但漏覆盖也会拒收。被拒收的原始输出、失败尝试和未知用量保留。没有增加专用充分性模型请求，也不再请求一轮“修补快答”。来源、授权或冻结配置变化会停止本轮，不能当普通证据不足继续使用旧资料。

`trace[0].raw_fast_path` 记录路由原因、初检/复用/调查次数、`generation_invocations`、`generation_physical_attempts`、生成耗时及用量是否完整。一个成功的无重试控制为一次逻辑生成、一次物理尝试；运输重试可增加物理请求。候选的总句柄上限由9增为10以容纳被拒收的一次生成，原六次调查决策上限不变。回退的实际调用数必须包含该生成及其全部重试，不能笼统称“一次请求”。

原文-only零模型链路使用现有 `CaptureWorkbenchTextSource` 接纳 owner：自行产生原文确认状态、来源身份和真实索引，只发布 Source，上三层记录确实为空，不伪造文档确认或门槛字段。工作台文档确认本身会生成 L1/L2，属于另一条链路。合成运输控制分别验证中英直答、完整性拒收、已知条件冲突、调查复用、失败重试和回放；它们不代表任意长聊天可快答，也不提供真实质量、Recall、token或延迟收益。原48题回归与真实上层记忆收益继续分轨，建塔成本另列。

## 日期复核投影候选（未默认启用）

显式 `override(retrieve='@11', compose='@35')` 可测试日期复核候选。默认仍为 `retrieve@9 / compose@34`，旧34的冻结消息与验收行为保持。35沿用34的Schema、calendar3和两轮作答预算；原文及已确认认识的初检门槛兼容35，门槛本身不放宽。

普通 `fact` 中出现派生日期时，合法ref也不自动授予计算资格。35仅在首末核心字段一致、首稿位置单一、错误限于日历分类、已有ref绑定完整唯一原句且合法计算结果吻合时，在派生副本中实际改为 `kind=date` 和 `action=correct`，随后重跑原出处、日期和位置守卫。不会只修改reason、宽免adopt、猜补ref或重锚相邻事件。

无法验证换算但原始引文合格时，候选可保留真实相对时间原句，明确本轮换算未验证；记录层标签与引用片段分开，不据此推断片段内人称归属或拼造原文。不能残留无据绝对日期或宣称资料没有答案。损坏的来源、授权、引用和冻结输入继续中止。没有第三轮修补生成或额外充分性请求。

原生冻结模型输入和Pydantic模型结果保持不变；程序派生结果由执行端与proof选择器共用纯函数复算。`trace[0].calendar_review` 仅记录路由、计数和固定码，日志只保留脱敏诊断码，不记录题目、引文、日期值或异常正文。HTTP请求成功与答案本地验收分别保留，不能把本地拒收改成服务商传输失败。零模型控制不提供新质量、费用或延迟结论。

`compose@36` 在35之上增加有据日偏移解释的参照日期核验，默认仍为34。仅 `kind=date`、唯一已绑定完整原句的计算ref、同源支持引文及冻结派生注释共同有效时，才能把紧邻日偏移短语的真实记录锚识别为计算参照；偏移方向、数量须与完整合法结果一致，两日期须通过完整括号或紧邻等价解释桥配对，不能跨句借权。中文有限日偏移与英文数词沿用现有计算器，不扩大任意时间语义。

该资格只属于本次算术参照的具体日期位置，不能授权同段“事件发生于记录日”等额外日期、跨来源借锚、错误偏移或缺失ref。旧34/35的冻结验收行为保持；36复用35的分类修正和原文降级，仍无额外修补生成，运行端和proof核对同一结果。服务器真实复验须显式冻结36。

## 通用有据快路径候选（未默认启用）

显式 `override(retrieve='@12', compose='@36')` 启用通用候选；默认仍为 `retrieve@9 / compose@34`，旧10、11及日期修复保留。候选通过原 collector 同次检查 L3/L2/L1/L0，再对正常预算选中的真实窗口进行一次 `evidence-answer-v1` 生成。问题无需符合属格句法、实体白名单或单事实正则；长对话也可以作为实际窗口输入，未取得的正文不会被补造。

同一生成返回 `requirements`、带原文引用与日期ref的 `statements`、以及 `issues`。模型应逐项覆盖原问题中的人物、归属、时间、条件和各个要求，缺失、低把握、冲突、多跳、归属或时间范围不明时标记风险。程序要求全部需求有对应声明且无风险，再核验严格结构、真实来源与坐标、逐字引用、日期合同和登记的已知风险；最终文字和引用从验收后的声明生成。**语义覆盖、归属和蕴含仍含模型判断，程序没有证明语义完整性，也没有证明检索范围外无冲突。** 高相似度、top-k、词覆盖或 `heuristic_sufficient` 均不直接授予交付资格。

L3资格从既有确认、发布、来源投影和有效期链路读取；L1/L2与原件仍按各自 owner 校验，不能冒充已确认认识。检索到但预算未选入的已知认识风险仍复验，不靠少选材料隐藏登记冲突。上下文或来源资格不支持、证据不足、输出或日期不合法、稳定运输失败时回到原调查；权限、修订或配置改变则停止。调查复用本次真实初检窗口与同查询缓存，只接收固定缺失/风险码，候选答案不成为事实证据。不增加充分性分类请求或第二次快答修补。

首版可冻结历史和画像作为理解条件或风格的参考，不把它们作为事实引用。非空 `part_context` 或 `situation` 仍回调查，尚未为它们扩展父任务权限绑定。带历史改写或额外情境的既有准备流程也可能补收方法材料，不将这种情况计作严格一次 collector 的普通无历史快路径。

接受结果沿原 Turn、不可变输入/输出、计划capsule和公开回执发布；证明选择器独立复算新合同，不能借旧复审标记证明单轮输出。重启回放读取同一冻结结果。报告把新接受分支的冻结输入与真实传输匹配用于Recall归因；失败候选没有接受标记时只使用后续旧review输入，只有失败候选而未进入旧回答则记未到达。旧失败回答继续保留历史“最后实际派发回答输入”的Recall边界，不把输入可追溯等同成功发布。全部失败尝试、物理重试与未知用量仍计入总成本。

`trace[0].evidence_fast_path` 记录路由原因、初检/缓存复用、调查逻辑次数、单轮尝试的逻辑生成次数、原生物理尝试数、耗时及用量完整性。无历史压缩且无重试时，接受分支是一轮回答生成；拒收后是该轮加原来的调查决策与两轮compose。最多10个嵌套句柄用于容纳候选成本，六次调查上限保持；检索的embedding/rerank、历史压缩及传输重试均可能增加物理请求，不能据此承诺几秒或固定一次HTTP。

零模型合成运输验证普通中英文对话和正常创建、编辑、确认、检索后的真实L3链路，分别核验命中、回退、冻结发布、重启回放和输入归因。模型响应与用量为fixture，不代表真实路由率或质量提升。固定48题继续作为上层为空的原文回归；真正上层认识收益使用独立正常建塔场景，建塔成本另列。两轨均需冻结全部回答后再评阅，分别报告质量、Recall、路由率、全部物理请求、实际输入/输出token及平均/中位/P95耗时；本轮未开展真实模型或服务器评测。

## 当前问答策略接续（2026-10-21）

- 未核实回答（2026-10-24，默认 `compose@37`）：`v2.marked_answer.reviewed_marked_answer/render_marked_answer` 完整沿用34的首末模型输入、Schema、日期规则和两次主要调用，仅将有限语义原因按声明记录；来源身份、原话、坐标、日期引用、修订、冻结合同及预算继续拒绝。执行与 `answer_proof` 共用 `render_grounded_answer`，逐声明保留原文并给其全部自然句附【未核实】；没有合格正面声明时只输出没找到足够依据与真实已读引用。`unverified_claims` 计声明，`unverified_claim_spans` 按 Unicode 代码点绑定标记、声明序号与安全原因码，均从冻结输出重建并进入公开问答回执，外发回执另存计数。`CitedAnswer` 转换为 JavaScript 字符位置，沿 `--muted` 显示，仅格式化已绑定标记；复制与分享保留文字。旧版本保持；首稿处置完整性继续拒绝，安全诊断识别37及固定原因码。

- 最终材料投影：`v2.ladder.publication_candidates` 供普通ladder与 `agentic_rag.answer_candidates` 共用，只移除三项请求内发现资格，不修改原候选、来源、修订、窗口、正文或证据资格。模型显式选中的观察材料沿同一投影进入冻结计划。

默认组合为 `compose@37 / ladder@15 / retrieve@9 / rerank@2`；下文旧版本条目保留其实现背景。`retrieve@9` 沿 `agentic_rag.answer_candidates` 与 `WorkspaceQuery.select_rag_answer` 显式交接已观察的必要证据，复用真实窗口、来源校验及两轮容量，拒绝时不回退旧证据作答。`compose@37` 沿用34的两轮Schema、calendar_version3日期规则和完整目录冻结校验，并按上述规则发布未核实声明；模型消费的正文、连续链及日期选项保持，proof/gaps同formatter复算。`ModelConfiguration.public_for_purpose` 沿原带锁用途投影缩窄读取，query仅单次来源校验按项目复用外发判断，下一调用重读；辅助fast绑定及原私密/修订守卫保持。旧版本可显式回放，URL、模型Schema、原件与认识格式、启动方式保持，问答回执增加可重建的未核实计数与位置。

已完成真实Source/SQLite资格和原生失败反例、原八份冻结失败输出的零模型重放、前端复制分享检查及独立审查。真实48题、质量变化和服务器总体耗时仍待唯一服务器owner复验，历史成绩保持。

- 同源会话日期（2026-10-21，默认 `compose@33`）：`policies.date_grounding.validate_calendar_statements_v5` 复用原日期核验，从同一冻结来源标题及非引语日期头核对唯一日期。明确会话或记录标签只提供元数据上下文，limitation可使用同源context引文；相对距离须与同条原话一致，事件日、同日指代、精度及计算ref继续原核验。首稿诊断、末稿审核、工作台、回执证明、模型额度及缺口共用33接线；旧30–32保留。

- 空层下钻（2026-10-21，默认 `retrieve@8`）：`v2.agentic_rag.investigate` 复用同一次 `collect_candidates` 查询和原来源资格，当前层没有合格候选时依次检查摘要、整理稿和原件，在首个非空层停止。`policies.retrieve.v8` 统一返回实际检查深度，旧版本保留；原范围、上层关联、六次决策、连续两次无进展及八条结果额度继续生效。只有原件的项目也能从原工具进入有据作答。

- 留出集真实问答（2026-10-21）：`tools/rag_holdout.py` 复用冻结数据与生产 `create_app`，通过工作台原有问答接口执行独立问题。每份会话使用独立数据根和原文索引；标准答案留在评测侧。工具保留原模型配置和重试，分别记录物理HTTP、生成尝试、本机向量、不可变输入与失败回执。已提交源码经原生Git归档在无 `.git` 的服务器核对原字节；提交前记录请求身份，恢复时保留原耗时和调用。`--expected-compose / --expected-retrieve` 核对实际策略，`--only-question` 在模型前核固定题单中的唯一身份，定向运行显式保存选择；默认48题协议保持。
- D157 离线知识巡检（2026-10-21）：`v2.knowledge_inspection.KnowledgeInspection(database_path).inspect_copy(project, work_root=..., source_root=..., scene=...)` 只读已初始化且停止写入的业务库，拒绝非空 WAL/journal；仅复制现有 sources JSON 与必要业务投影到新隔离目录，在副本复用认识、SourceEgress、关系、明确日历时效、概览及既有 gap 投影。原库记录/修订和相关文件前后复验，副本可能初始化，不是在线只读入口；不调用 `Gaps.current/refresh`，不注册 HTTP 或自动维护。诊断只含对象、修订、原因和已有跳转，缺生效认识关联仅为 coverage，不自动裁决或发布。坏端点、损坏 gap 字段与缺失 scene 分别隔离；显式空场景仍沿原规则。真实隔离 SQLite 与独立反例复验通过；真实生成概览、真实 ASK gap 正向及完整内核成果来源仍待条件，不以负例代签。

- D157 内部目录候选（2026-10-21）：`v2.scope_directory.ScopeDirectory(records, documents).build(project, scene)` / `validate(candidate)` 供已授权隔离仓库显式调用，复用 `ScopeOverviews._snapshot` 的合格摘要/来源和冻结的 scope 策略，只按既有项目层及场景归属形成可重建视图。`candidate_version=1` 仅为内部视图标识；未增加默认策略或接入默认问答。成员只含文稿修订、真实摘要坐标、来源根身份及既有资料库跳转，不含标题、正文或新引文；目录不授予引用或外发资格。绑定仅保留合格入选成员及原全局隐私修订，新增、编辑、移动、私密或遗忘后重建复验；原来源 owner 可能初始化辅助文件，非在线只读入口。真实结构覆盖及失效矩阵经独审重跑，语义主题、在线 RAG 和模型收益未验。

- 评测数据准备（2026-10-21）：`tools/rag_dataset.py` 共用原开发清单形状，负责确定会话、按类别抽题、原话投影、证据编号资格和冻结核对。`rag_pilot.prepare_data` 保留原两参数调用与默认 12 题，两个原 runner 复用 `prepared_questions`，在配置、索引、缓存答案前核 baseline 与完整原话；显式新数据路径保留无效标注并输出空 Recall，`--prepare-only` 只准备。原始资料只读且不复制，gold 留在评测侧，工具和数据协议见 `docs/evaluation.md`。

- 评测聚合与图示（2026-10-21）：`tools/rag_report.py` 只读真实逐题结果、调用用量、冻结配置与两组独立原文裁决，按48题质量、47题有效证据、全部工作台请求耗时和实际词元生成 `docs/images/evaluation-heldout-summary.json` 与 `evaluation-heldout.svg`。原12题继续使用 `evaluation-summary.json` 和原图。新报告绑定最后实际派发的首稿或复核消息、原生尝试与真实回答，失败、追问、未发布及本机未知分别保留；复用生产消息包装核对请求。`--summary` 从公开聚合重建，`--check` 核既有产物，保护输入字节及修改时间，标准库 XML 校验数值与条形比例。中英文 README 与测评文档共用产物，汇总不调用模型，独立审阅不新增 DeepSeek 请求。

- 过期澄清控制（2026-10-21）：`agentic_rag.pending_clarification` 供 workbench 自动路由与 followup 历史读取共用；原 `clarification` 先核完成事件、冻结请求及真实模型决策。仅已知资料冲突且实际同项目文稿修订增加、遗忘，或原文全部关联稿已遗忘时返回无待澄清；其余错误保持。新输入复用原路由、召回与资料证明，不改写旧回执或原生证明。

- 已遗忘整理稿阅读（2026-10-24）：`LibraryRead` 的整理稿列表与下钻返回同范围的 `archived` 状态，列表同时返回状态计数；`Library.documentArchived` 消费真实下钻状态，归档列表仅在整理稿层已遗忘筛选读取。已有 readonly 来源直接沿原资格阅读；归档时复用 MarkdownBody、restoreDocument 和 DocumentPlacement，只读期间保留 DocumentMarkdownEditor 原草稿键，恢复后复用原修订冲突与保存流程。

- 手写认识场景继承（2026-10-21）：`insights._scene_assignment` 供原 `insight_view` 共用，先读自身、候选别名及文档；均无归属时按同项目 `parent_ids` 读取退休父，全部父场景一致才继承。显式 null 终止回退，单次解析 memo 保存含 None 的已完成结果并保留环检测；资料库、本机查询、重排和翻书沿原投影消费，不写新字段。

- 附件提交回放（2026-10-21）：`workbenchApi.createTurn` 的 remember/inspiration、自动输入及流式分支共用原 `submission`、`streamFetch` 和 JSON/SSE 协商。网络断开及原生 Abort 保留原请求键，成功后按原身份清理；`Workbench` 的已上传原件缓存与后端 `TurnExecutionService` 负责原回合回读，公开合同保持。

- 归属后提炼恢复（2026-10-20）：`DocumentFilings` 复用原移动标记及 `generate_insights`，通过旁路 `retry_token` 和原 `MemoryTurn.select_insight_attempt` 串接同一资料的后继。`MemoryTurn._known_failed_attempt` 仅为完整绑定的外发前配置失败补充资格，成功 OUTPUT 复用及未知结果规则保持。`DocumentPlacement` 使用既有 file API，Workbench 记住视图和 jobs 共用只读 observer，原记录及人工确认保持。

- 范围标签往返（2026-10-20）：前端 `shared/lib/scopeTag.js` 的 `formatScopeTag/scopedText/displayScopedText` 与后端 `intent.format_scope_tag/scope_tag_match/parse_scope_tag` 共用无损范围合同；特殊名称经标准 JSON 单行编码，原裸标签保留原解析。Composer、Workbench、route、multipart 与 share_capture 复用原文区间及净正文，分享只从正文提取真正链接；既有 URL、请求字段、原文和拆分坐标保持。

- 单篇文稿交付（2026-10-20）：`DocumentMarkdownEditor` 将真实已保存基线交给共享 `DocumentDeliveryAction`，通过 `RichMarkdownEditor.toolbarActions` 在工作台整理稿、成果与资料库复用。沿既有 `createEditableDocumentDelivery`、`loadEditableDocumentDeliveryArtifact` 与 `productFetch` 生成并下载指定修订的 Markdown、HTML、DOCX、PPTX；未保存、冲突和失效范围停止下载，接口及后端交付服务保持。

- 混合请求重试（2026-10-20）：`Workbench.replaceReceiptTurn` 递归替换实际子轮回执，并同步 remember/do 的真实状态，send、retry、continue 共用。子轮重试使用当前项目，父轮与其他部分保持；`busyReceipt` 与原线程轮询承接 processing，沿用既有 API 和请求范围控制。

- 停止与继续（2026-10-24）：`ProductStops` 按真实项目、产品轮和内核成员保存停止代次、暂停证明及继续动作，复用原事务与修订，停止信号按真实代次幂等。`AnswerTurns` 和 `TaskContinuations` 核验当前租约、已完成调用、工具结果及真实关闭证明；无活动模型调用时保存独立边界证明。`ProductPolicyRuntime` 复用原取消和显式继续接口，同一问答动作的合法停止续接复用原逻辑工具额度，已完成步骤沿原身份保留；`AnswerContractRegistry` 按冻结的 `retry@2` 提供工具与 HTTP 等待合同，旧版本保持。外部执行者沿同一令牌关闭 owner 的全部进程，真实取消结果与不可变回执匹配后投影 `stopped`；启动前取消要求同代次的内核取消事件及 `confirmed_none` 工具结果。外部任务可以停止，继续仍返回 409。`Workbench` 复用 Receipt、Icon 与原中断行，按权威回读恢复继续或停止入口；真实终态失败沿既有错误区域显示并关闭无效操作，部分正文和费用记录保持。

- 失败任务回读（2026-10-20）：`read_turn_stream` 在原绑定与游标校验后，为游标零的失败先提供真实 started 元信息，不建立持久游标。`workbenchApi.create` 仅为已接受 do 延后释放请求键；`Workbench` 按实际项目回读同一线程并核对原回合，确认后清除已提交输入，跨项目沿原导航切换；失败读取保留请求身份，ask/multi 沿原清理语义。

- 重启状态观测（2026-10-20）：`TaskDo.observe` 核对产品轮、线程、执行记录与冻结请求，仅读取现有运行主人，合法正文帧沿原策略截取；未知执行采用现有中断显示，原终态和合法中断保持。`workbench.view` 的递归轮与 `jobs._do_view` 共用 `workbench_task_observer`，普通读取不初始化运行主人或派发任务。`continue_on_request` 的内部 instance 接点只在真实 resume action、接纳事件及回执核对后沿原 CAS 接管，公开请求保持。

- 场景清除（2026-10-20）：`DocumentPlacement` 区分显式空场景与缺少归属信息。`PlacementSuggestions.correct_scene` 在原事务内校验文稿和归属双修订、写入纠正与样例，并保留同一归属行的 `scene=null` 和递增修订；`scene_of` 保留此行供召回与自动继承判断，`generate_insights` 仅继承非空场景，既有认识保持。

- 资料库图片组（2026-10-20）：`Library.OriginalFiles` 沿现有 `workbenchApi.images` 取得 ordinal/name/url，以 `ProductFileLink` 展示全部上传图片。`useRequestScope` 和 AbortController 管理项目、对象及重试；其他类型继续使用原单文件入口。`workbenchApi.images` 的可选 signal 与既有两参数调用兼容。

- 工作台事实定位（2026-10-20）：`WorkbenchDraftPanel` 通过 `useMemo` 复用只读 note/summary/sourceId 投影，避免普通 jobs 轮询触发 `SourceDraftView` 的对象变化清理；实际文稿、原件或保存结果变化仍更新原视图。事实范围校验、高亮算法及共享编辑器保持原实现。

- 回执原件读取（2026-10-20）：`WorkbenchOriginalPanel` 复用 `workspaceApi.source`、`useRequestScope`、`FocusPanel` 和 `ProductFileLink`，为已有 item 且尚无 document 的回执读取原文与下载原文件。图片类型通过现有 `workbenchApi.images` 按 ordinal/name/url 展示全部文件，单图与旧原件沿原接口兼容。`Workbench` 沿现有 `draftPanel` 位置保存实际项目和原件编号，分享、引用、成果与外部执行者继续共用原单面板切换。

- DOCX 表格正文（2026-10-20）：`BuiltinDocumentTextExtractor` 按 python-docx 原生内容块顺序递归读取嵌套表格，单元格沿原换行、整体裁边和行列分隔规则处理。上传、内容转换与本地提取设置共用同一实现，原文件及已有冻结正文保持。

- 认识版本焦点（2026-10-20）：`Library` 通过现有更多按钮的 `insightMoreTrigger` ref，仅在 `versions` 动作收起菜单时恢复入口焦点；`InsightMaintenance`、`VersionHistory` 及其他维护动作保持，Tab 与 Escape 沿原 `FocusPanel`。

- 编辑模式焦点（2026-10-20）：`RichMarkdownEditor.switchMode` 复用现有 `moreButton` ref，在切换模式和收起菜单后恢复入口焦点；资料库、成果及工作台整理稿共同使用，原格式、链接、保存、历史与正文解析保持。

- 进度原件导航（2026-10-20）：`AppRouter.openJob` 通过现有 sources GET 核对无文稿 item 的可见原件，复用 `useRequestScope` 隔离地址、空间及最新点击；成功后仅递增此类打开的局部序号并加入 `LibraryPage` key，沿现有 `source_id` 和可选 `Library.sourceId` 打开全文。导航失败独立保留实际重试目标，`documentId` 优先及其他进度目标保持。

- 成果版本焦点（2026-10-20）：`WorkbenchOutcomePanel` 为现有成果更多按钮保留 ref，版本列表切换后聚焦该按钮；原 `FocusPanel`、编辑器、版本读取及继续写作路径保持，唯一页面调用方为 `Workbench`。

- 中文链接（2026-10-20）：工作台与手机分享共用 `share_capture.share_url`，按空白及分享标点区分网址和附带文案，保留中文路径与查询。`workspace_links._request_target` 复用 `urlsplit` 结果，仅为 HTTP 请求编码路径和查询；已编码百分号、签名分隔字符、原网址和现有网络资格判断保持。

- 上传文件名（2026-10-20）：`workspace_intake._upload_name` 保留实际最后后缀，仅缩短主名到原有 180 字符预算，供普通文件与图片组共同使用；现有类型判断、小写磁盘后缀、随机原件路径及上传约束保持。

- 外部原件投影（2026-10-20）：`LibraryRead._external_items` 按既有 MCP remember 接受记录核对 owner、项目、原件编号及修订，批量读取当前真实原件；`source_rows` 补充原有字段并按编号去重，`source_text` 复用 `WorkspaceReview.source`。原 `DocumentReadSet`、Source 与已确认原件路径保持，文稿关联允许为空。

- 子轮认识范围与结算（2026-10-20）：`WorkbenchTurn` 的递归入口沿真实 `part.project_id` 传递项目，灵感 chip 显式使用此项目。`review` 复用实际审核回包及原 ID 匹配方式递归更新 `parts[].receipt`，保留各部分归属、状态、原问题和其他结果，原请求范围继续拦截迟到回包。

- 整组归档恢复（2026-10-20）：`Library` 通过原列表 GET 取得建议组完整成员，`InboxProjectSuggestion` 在创建前核对并保留真实编号及修订。`v2.inbox` 在原事务内匹配既有 filing、源归档后态、目标待确认状态、项目及场景，精确回读同次结果；人工恢复及其他冲突继续沿原处理，显式确认路径保持。

- 整理稿图片范围（2026-10-20）：`WorkbenchDraftPanel` 在原 `libraryApi.drill` 成功后，以 `sources` 中实际 `itemId` 及 `kind=image` 决定读取原图片接口；`useRequestScope` 同时管理文稿和图片请求，图片结果按当前范围展示，顺序和 `ProductFileLink` 沿原实现。

- 手写方法更新（2026-10-20）：`SkillExportPanel` 使用原 `skillExportMethods` 按同一组 ID 读取当前来源，保留正文草稿；读取结束后的 effect 核对原 token、范围与按钮节点，仅在按钮已启用且焦点丢失时恢复入口，其他有效焦点保持。明确保存沿原 `regenerateSkillExport` 的 `document` 分支、当前修订及来源修订更新同一方法，递增 `document_version` 并清除审阅状态。后续仍由原领域服务审阅和导出，旧已下载归档及认识历史保持。

- 子轮分享问题（2026-10-20）：`WorkbenchTurn` 的内部 `shareQuestion` 参数默认使用原 `turn.user_text`，多部分子轮传入真实 `part.span`。分享创建临时轮次副本供 `openShare` 与原重试共用，原轮次对象、气泡、重做及引用投影保持。

- 账号配额草稿（2026-10-20）：`SettingsUsers.QuotaForm` 按现有空间范围和账号编号保持组件身份，复用项目表单的字段编辑计数；`update` 返回当前范围的真实用户响应，成功保存按提交时计数接收服务值，失败保留输入，写入继续使用当前权威修订。

- 本地日期（2026-10-20）：`shared/lib/time.formatLocalDate` 复用原 `pad` 和本地 Date 读取，供 `Library` 列表、摘要及 `MemoPanel` 使用；`YYYY-MM-DD` 日期事实直接保留年月日，完整时间点按浏览器时区显示，现有短日期调用方保持。

- 移动结果提示（2026-10-20）：`Library` 复用 `DocumentPlacement.onChanged` 的现有 `state/error`，以原 `drillScope` 保存瞬时提示；只对当前范围中已提交且提炼未完成的移动显示结果。列表重读保持提示，撤销及后续归属成功清除，旧范围失效后隐藏；公开请求及持久记录保持。

- 认识维护重读（2026-10-20）：`InsightMaintenance` 复用原认识列表、下钻及版本 GET；`Library.reloadMaintenance` 沿原请求作用域更新当前状态，同一对象修订变化保持表单身份。全部选中编号从权威列表补齐，失效项仅供取消，旧对象最新版本仅在明确失效时只读展示；现有拆分和合并请求字段保持。

- 面板 Escape（2026-10-20）：`FocusPanel` 在原 Escape 处理中停止事件传播，当前 `onClose` 仅执行一次。嵌套面板关闭后沿原卸载逻辑回到父面板入口，父面板可独立处理下一次 Escape；Tab、`focusScope` 和公开参数保持。

- 聚焦面板范围（2026-10-20）：`FocusPanel` 的可选 `focusScope` 供资料库层级与对象切换恢复焦点，仅在当前焦点已离开面板时聚焦关闭按钮。原挂载时的入口记录与卸载时恢复焦点的逻辑保持，其他调用方沿原行为运行；资料库原件采用实际来源项目及原件编号，范围不含修订和正文。

- 配对地址恢复（2026-10-20）：`DeviceGate.takeCode` 仅在 `/pair` 的片段包含 `code` 时消费该参数，保留当前查询与其他片段；没有配对码时保留完整地址。原设备探测返回 401 时进入正常配对表单，其他读取错误沿原重试入口处理。

- 设置主题选择（2026-10-24）：`SettingsPage` 的三档图标分段控件直接复用 `readStoredTheme/applyTheme` 和原浏览器偏好，选择系统时继续使用原媒体查询监听。根主题属性变化仅触发控件重读，observer 随组件卸载断开；原 `Shell` 按钮和启动恢复共用同一实现。

- 整理稿历史（2026-10-20）：`DocumentRevisionHistory` 复用 `loadEditableDocumentRevisions`、设备传输与原修订接口，只读取元数据。统一编辑器让资料库、成果面板和工作台整理稿面板共用入口，读取范围按用户、项目及文稿隔离，刷新与失败重试保持当前正文和保存基线。

- 配额原因展示（2026-10-20）：`workbench_receipts._safe_error` 仅识别既有 `QuotaError` 的两种配额原因，沿原 `receipt.error` 保存；`workbenchErrorMessage` 与 `WorkbenchError` 共用对应短提示。原额度计算、投入准入、原件状态及其他错误投影保持。

- 整理结果读取（2026-10-20）：`Library` 沿原状态轮询记住已接受任务，首次终态或 running 结束后刷新一次四层列表；`ConsolidationSuggestions` 复用原两个 GET 提供读取重试，读取与审核请求分别沿 `useRequestScope` 管理当前对象，确认写入保持既有流程。

- 分享批次恢复（2026-10-20）：`CaptureEntry` 按条目捕获发送失败并继续后续内容，失败状态和清除操作分别绑定原投递编号；`captureQueue`、Service Worker、账号归属及既有幂等处理保持。整页不可重试错误优先控制重试入口。

- 完整备份与原件定位（2026-10-20）：设置、`DailyBackup` 和 CLI 共用 `backup_runtime`，受管恢复目录由 `runtime_backup_exclusions` 同时供备份与完整性检查剪除。`uploaded_media.original_path/group_entries` 按当前运行根定位上传原件，复用于下载、图片与音频读取及完整性检查；原记录和冻结资格保持。快照沿现有 manifest 与相对路径区分运行根和旧 vault，恢复验证完成清理后报告结果。

- 审阅定位（2026-10-20）：`AppRouter` 将既有 `filter=pending_memory` 转为 `Library` 的初始待确认筛选，初始化与项目变化复用原 `FilterBar`。地址变化沿原路由重挂载恢复，桌面分发及 URL 结构保持。

- 一键启动（2026-10-20）：`start.bat` 原样转交参数并保留 PowerShell 的失败退出码；`tools/start.ps1` 只在省略 `DataRoot` 时复用已就绪实例，显式目录沿原端口检查处理。依赖准备、进程托管与关闭流程继续复用原实现。

- 热词表草稿（2026-10-20）：`features/settings/AsrLexicon` 以当前用户和项目初始化草稿，同范围刷新沿原词表 API 只读最新修订，保留正文与格式并使旧预览失效；预览及导入继续使用真实修订与原 `useRequestScope`。

- 外部成果版本（2026-10-20）：`ExternalTaskDo.advance` 在原完成事务调用 `outcomes.record_outcome`，复用现有成果链格式与出生核验。没有版本记录的旧稿通过真实出生核验后，版本接口返回原结构的空列表；原版本选择与继续资格保持，已有异常版本记录继续沿原错误路径处理。

- 项目约束编辑（2026-10-20）：`features/settings/ProjectConstraints` 复用原约束 CAS API、Row、Switch、DraftConflictView 与 useRequestScope。读取失败仅重读，修订冲突明确选择后保存；新建草稿保持创建身份，等待期间的编辑和切换按实际对象结算。

- 本地文档输入错误（2026-10-20）：`BuiltinDocumentTextExtractor` 复用 python-docx、lxml 与 pypdf，使用 `LocalDocumentInputError` 区分需要密码、无文字和明确的格式错误；`WorkspaceIntake.add_file` 沿原清理流程返回 HTTP 400，工作台共用短提示。依赖缺失、权限和未分类运行错误继续由原错误路径处理。

- 干活规划消息投影（2026-10-20，默认 `context_preparation@3`）：`ProductTaskPlanner` 保留原消息去重，并为已可见的 `memory.recall`、`source.evidence.read`、`document.draft.propose` 提供实际参数与适用范围说明；旧请求沿冻结版本回放，权限和来源资格由原执行路径校验。投影新增模型调用为 0。

- 任务召回资格（2026-10-20）：`TaskRecall` 在原阶梯选择前筛除缺少原件快照的候选，调用 `consult_bookshelf(require_source_snapshot=True)` 保持翻书候选的相同资格，并沿原 `source_unavailable` 登记。普通问答使用原默认行为，选择后的严格证明校验继续执行；`continue_from` 正文及成果版本仍沿原准备、冻结和复核路径读取。

- Agentic RAG（2026-10-21，默认 `retrieve@8`）：`v2.agentic_rag.investigate` 将真实工具结果返回下一次受管模型决策；`WorkspaceQuery.rag_read` 按目录及认识与文档关联读取摘要、正文和原件，工作项与旧 Source 原件均经真实来源 owner，首次深读受原阶梯顺序约束。每次提问最多 6 次决策、单次 20 秒有效期限；重复操作、连续两步没有新增资料或阅读深度、完整输入容量不足会停止调查。`answer_contract_scope` 从冻结 retrieve 策略能力读取组合额度，当前为 9 个嵌套句柄，分供历史压缩、调查和原两次主要作答调用，实际传输和费用仍按原回执计量。`pending_clarification/clarification` 只接同项目同线程最新、真实已完成的追问，已解决追问不恢复。旧 `retrieve@5–7` 和 `compose@30/ladder@15/rerank@2` 保持。阶段与验证边界见 [Agentic RAG](agentic-rag.md)。

- RAG 证明承接：`v2.agentic_rag.validate_rag_proof` 回读原不可变输入，核对原轮次、输入引用和来源，后续轮次不重复内嵌整份证明；旧内嵌记录仍逐值校验。真实小样本、失败及用量见 [测评总览](evaluation.md#agentic-rag-真实多轮验收)。

- RAG 多源资格：`v2.rag_skills.RagSkills` 复用 `ApplicationSkillCatalog`、`ApplicationSkillPackageLoader`、原绑定与 `ApplicationSkillResolver.preview`，沿原技能启用、触发/任务种类及上下文适用边界筛选；只读说明作为调查指引，不产生事实引用或执行权限。`v2.search.agentic_search` 每次绑定原父轮真实决策、各搜索子轮次和原结果，`validate_search_binding` 复验有序多搜索闭包；`persist_cited` 按各自来源保存原件。`receipt_projection` 保留成功、失败调用与未知用量归属，不以最后一次搜索覆盖前次费用。

- 用户永久删除（2026-10-14）：`v2.server_deletion.ServerUserDeletion` 复用 `ServerUsers`、`UserApplicationPool` 与 `ServerJobScheduler`；停用保留资料和访问记录，永久删除仅允许已停用普通用户，保护本人和管理员。按目标 ID 确认与所见修订 CAS，先核空闲与关联记录，再关闭原 owner、清除用户根和中央关联记录；开始清理后失败保留已落清理标记并阻止空间重新准入，可按原修订重试，预检拒绝不落标记。路径复验拒绝链接、重解析点及跨挂载边界，Windows 复用原生长路径入口。

- 删除确认（2026-10-14）：前端 `settings/DeleteConfirmation` 共用于账号与作废设备，输入完整名称后显式提交；`usersApi`、`devicesApi` 仅将 HTTP 200、`deleted:true` 且目标 ID 一致视为删除终态。失败重读实际用户状态，删除当前空间后返回自己的管理入口；沿用原设备身份与请求作用域，不以隐藏列表代替服务端清除。

- SQLite 连接收口（2026-10-14）：`connection_scope._Lease` 支持未绑定 scope 的显式 owner，事务 context 退出后关闭底层连接；`reusable_connection(close_unscoped_context=True)` 为 opt-in，其他装饰器默认行为保持。EffectLog 显式启用，CapabilityPackageLoader 保留独立连接并交同一租约关闭；五个相关模块的 SQLite 调用保留原事务 context，并以显式 `close()` 归还连接，避免用户空间清理被遗留句柄阻挡。

- Hy-ASR 转写后校对（2026-10-13）：`v2.transcript_correction.TranscriptCorrection` 复用 `AsrLexiconService`、`OrganizeTurns` 和 `prepare_context`；纯策略 `transcript_correction@1` 提示模型给局部 edits，程序核原词表、原文唯一坐标、字面接近程度、受保护内容与不重叠后确定应用。默认 `organize@1` 上传音频/视频接入，候选材料流程显式跳过。原 `source_text`、ASR 检查点和 Source 快照保持原文；episode/current/publication 三旁路集合冻结词表与实际主/辅助模型绑定。读取从真实 `STEPS.output` 重建并核原请求、修订、attempt/终态回执；这不等于语义正确性证明。长视频通过可选 message_builder/ground_draft/stage_prefix 接线，旧调用保持。统一 formatter 展示校对全文与疑点，两种确认分支在原事务冻结并绑定 Document；旧稿读取不依赖当前词表。模型无效输出保留原转写，漂移拒绝旧结果，已知用量和 unknown_calls 分别保留。定向自动化隔离运输，真实质量见 Q77。

- 转写热词表（2026-10-13）：`core.product_core.asr_lexicon_service.AsrLexiconService` 是设置、实时语音、上传录音/视频与内部 Agent 共用的词表服务；`aggregate_repository_factory.recognition_record_store_resolution` 统一数据库归属。读取和预览不迁移，显式导入按修订号原子合并，保留旧 JSON；支持 TXT/CSV/JSON、UTF-8 与数量/权重校验。`v2.asr_lexicon` 提供 HTTP 入口，前端 `AsrLexicon` 复用设置行、主题 token 和用户请求作用域。本机内置 faster-whisper 依据实际 tokenizer 容量按优先级选完整热词，转写缓存绑定词表修订，回执区分实际采用与截断。Qwen 实时语音使用原生词表；Hy-ASR 尚不支持热词，导入不自动安装模型或切换服务。

- 内部 Agent 数据操作（2026-10-13）：`v2.agent_data_tools` 复用上述服务、原工具注册与 Kernel 批准机制，提供 `asr.lexicon.read/preview/import`，由 `config/application-skills/asr-lexicon/SKILL.md` 渐进说明用法。`project.task@3` 仅为内部干活增加三项能力，旧 @1/@2 和外部七工具保持；自定义 profile 不自动扩权。明确完整的更新指令才可形成一次性、绑定当前用户与预览的保存授权；保存及回执同事务，完成状态核真实操作和当前词表。模型消息可省略重复机器日志，原事件审计、调度与预算检查保留。操作格式与边界见 [Agent 数据操作](agent-data-tools.md)。

- 工作台词表维护（2026-10-25）：`agent_data@4` 与 `asr-lexicon-maintenance` 技能复用同三工具及 `project.task@3`，结构化维护提议覆盖添加、改名、权重、停用和恢复。`AsrLexiconService.change_terms` 在真实 SQLite 事务内核修订、保存及回读，`RealtimeAsrLexicon.rename` 保留词语 ID 与状态。`TaskDo.decide_lexicon` 把工作台点击确认或取消接入原 Kernel 用户动作，绑定用户、项目、轮次、预览和实际批准事件；旧精确批量导入及冻结策略保持。`LexiconChangeReceipt` 复用工作台回执与共享按钮，展示逐项变化、失效预览、实际保存修订与只读词表。已启用 `route@4`，当前词表操作进入干活、概念咨询进入提问。本机隔离数据中的四维护场景和只读查询通过真实模型、按钮及 20 组布局验收；批准处理中刷新、幂等回放和设置回读通过，正式词表保持。

- 词表真实验收入口（2026-10-25）：`tools/workbench_lexicon_acceptance.py` 把真实 `ModelConfiguration` 注入 `create_app`，持有同进程 Uvicorn 与实际 HTTP 工作台流程。`tools/acceptance_transport.py` 复用 `rag_holdout.HttpObserver` 和 `_capture_response_stream`，逐次限制真实 HTTP 发送，保留原流式分片及生产关闭归属，采集提供方观察器确认的最终用量。累计计数保存在隔离数据根的 work 父目录，更换结果目录不重置；既有物理请求与原生未知分别承接。`ready.json`、`case-result.json`、`ui-complete.json` 连接实际预览、按钮与界面回读，重放检查使用真实捕获的动作。用法见 [Agent 数据操作](agent-data-tools.md)。

- 词表工具合同指引（2026-10-25）：`agent_data@3` 提供三个工具的精确 JSON 参数、维护 operations 和真实回执依据；主模型在工具调用前读取完整目录，真实 `agent.steward.plan` 在分工前读取 main 与子任务的权限边界。`TaskPlanner` 沿现有模型入口注入说明，子任务能力保持；`TaskDo` 从原版本选择器冻结 `agent_data`，支持原 `override` 与验收 `--policy` 离线对照。`@1/@2` 目录保持，服务接受历史版本；验收失败保存最后真实轮次，便于核对实际工具参数及原生失败状态。

- 词表任务用途（2026-10-25）：已启用 `route@4 / agent_data@4`，经 `DataRouteOutput` 冻结内部读取或维护用途；`internal_route_dump` 在原私有缓存保留元数据，公开字段保持。自动和显式干活共用用途判断，显式文稿选择保留原语义。`TaskDo` 让应用数据使用真实领域回执结束，`AgentDataTools.completion_result` 核当前 terms、保存证明或无需变更证明；结果由 `LexiconChangeReceipt` 的原 Row 展示。分类失败沿原策略要求拒绝接纳为记忆，附件任务依赖真实入库；普通文稿保留原交付及 lineage 合同。

- 干活目标只读投影（2026-10-25）：`v2.task_display.product_task_display` 复用 `kernel.receipt_projection.frozen_task_assignment`，核产品轮次、项目、冻结请求和原 immutable assignment 后，将 host 封装的 fallback goal 显示为原用户任务正文。当前 topology、`TaskDo.observe` 和历史 `read_task` 共用；不改 assignment、ref、原 payload 或存储回执，不过滤用户 JSON。缺少精确绑定时保留原内容，读取不构造运行时或初始化内核数据库。

- 外部执行插件（2026-10-12）：`v2.external_executor_plugins` 固定登记 Claude Code、Codex、DeepSeek Harness，提供独立偏好 CAS、旧两客户端开关同事务同步及实际安装/凭据/可用状态；`effective_external_agent_settings` 供现有外发、配额、召回与写回统一使用。客户端身份保持独立，不加载请求提供的代码或命令。前端 `ExternalExecutorPicker` 从 Composer 的 `/` 菜单执行者一项或输入 `@` 打开，复用 FocusPanel，提交前重验资格；原问、记住、附件及内置文档继续流程保持。用法见 [外部 agent](agents.md)。

- DeepSeek 受控运行（2026-10-12）：`v2.external_harness_profile` 生成专用封闭 profile 与可复制的官方 MCP patch，取得原模型密钥短租约并在派发前复核；`external_harness_protocol.HarnessProtocol` 消费发布版 SDK JSON-RPC 的会话、消息、用量与终止事件。`external_process` 保留原启动闸门、进程树 owner、有界输出与清理归属，通过交互通道提供输入，不调用独立 SDK 的 Popen。只开放记忆 MCP 和最终文字草稿，文件系统、Shell、子 agent、日志上传及遥测插件未装配。

- Linux 服务器 Harness（2026-10-13）：`v2.external_linux_isolation` 复用原进程 owner，固定可信只读挂载、bubblewrap namespace 与 seccomp，按 pidfd 观察原 PID1 及后代关闭；`external_server_identity.ServerMemoryLease` 绑定真实设备、目标用户与空间。原 Host、Runner 和工作台共用同一准入，原生启动前复用冻结交付、外发及私密复验，再检查设备和模型密钥修订；关闭租约释放秘密引用。服务器 profile 仅用官方两个固定 YAML 环境引用通过 subprocess 过滤，在内存中把设备钥匙与目标交给 MCP，四个模型密钥保持空值，Windows 旧 profile 字节不变。只开放固定版本 DeepSeek Harness，仍由原 Kernel 保存未核对草稿。

- 外部干活编排（2026-10-12）：`v2.external_task_do.ExternalTaskDo` 将工作台的外部执行者接到原 `ExternalContext`、冻结 `ExternalRunner`、Kernel `external.task.execute` 与 `TaskDrafts`，不复制领域服务。重启只观察原 request/archive/result/receipt/ExternalRuns 并投影真实完成或中断，禁止自动重执行或按超时推定清理成功。`external_memory_transport` 通过受控进程及官方 MCP SDK 做七工具握手准入。

- 三客户端记忆桥接（2026-10-12）：`memory_app/mcp.py` 提供同一七工具，DeepSeek 真握手映射为 `deepseek-harness`；固定 `-I` 绝对脚本入口适配源码安装。数字 loopback HTTP 保持原行为，远端仅经验证 HTTPS origin 和现设备 Bearer 进入原用户服务，关闭重定向及环境代理。连接配置只有公开地址与固定模型密钥空覆盖，设备钥匙从环境读取。真实账号与公网设备验收边界见 [接入说明](agents.md)。

- 网站登录态（2026-10-12）：`PlatformSessions` 复用 `ModelConfiguration.secrets` 与旁路修订存储，负责平台 Cookie 解析、加密保存、限定域与路径读取及响应反射拦截；`PlatformLogin` 管理绑定用户设备的 B站官方二维码会话，可选 `XiaohongshuBrowserLogin` 用独立浏览器执行小红书网页流程。`v2.platform_sessions` 装配设置接口，原 `WorkspaceIntake` 与两平台读取器使用可选参数接入；前端 `PlatformSessionSettings` 沿用设置行和短状态。电脑工具 `tools/xiaohongshu_login.py` 用可见浏览器完成小红书登录，并将本次站点 Cookie 交给原导入表单。使用与真实账号验收边界见 [网站登录](platform-login.md)。

- 手机分享（2026-10-12）：`v2/share_capture.install_share_capture` 复用 `WorkspaceIntake` 与 `TurnExecutionService`，以旁路提交编号记录附件及回执，保留原件修订；`share_url` 同时供工作台与系统分享抽取平台网址。前端 `captureQueue`、`capture-store.js` 与 `CaptureEntry` 负责绑定用户设备的本地队列、同编号重试及回执定位，`share-worker.js` 在解析表单前拒绝跨源网页提交。使用与验收边界见 [手机分享](mobile-share.md)。

- Android 系统分享（2026-11-05）：`apps/mobile` 复用服务器工作台和 `share_capture`。`v2/android_mobile` 将硬件证明通过的手机证书绑定原设备和普通账号，WebView 和原生队列共用该证书。原生队列保留设备编号与提交编号，收到回执后清除本地正文和附件。私有部署见 [Android 安装与授权](android-mobile.md)。
- 手机会话能力（2026-11-15）：`shared/lib/clientCapabilities.js` 汇总外部 agent、skill 导出、设备配对、用户管理、录音、下载和弹窗登录在当前客户端的可用性。工作台、资料库和设置共用能力表，授权和会话身份仍由设备传输模块维护。

- 对话引用分离：候选 `policies.material_analysis_dialogue@4` 继承@3，仅扩充analysis提示词和引用解析；旧exact唯一引用优先。仅将相邻完整 `[id] Speaker: body` 单行正文的唯一精确拼接拆为真实body spans，不跳空行/记录头/说明/其他发言，不改内部文字与空白，重复体、半句、改写和歧义拒绝。重点段须包含完整身份头与正文；坐标支持原文回查说话人，不证明claim主体语义正确。正常/压缩分支、实际发布和只读owner按冻结@4重建，extract6继续核真实各span；旧1–3及ACTIVE保持，无额外模型调用、无预算放宽，默认未启用。

- 无时间原词事件合同：候选 `policies.material_analysis_nullable@3` 继承 `material_analysis@2` 的统一文本准备、预算、回查及跨段审阅，仅扩充时间提示词与解析。`expression=null` 必须同时无锚且角色unknown，保留事件状态与真实原文坐标，时间unknown、无计算资格；有表达事件完全委托旧解析。有限守卫拒绝明确直接时间遗漏，跳过记录头、历史引语及修饰资料的日期，未命中不证明时间不存在。`v2.material_analysis` 的真实发布与只读重建按冻结版本分流，旧@1/@2消息和回放不变；可读取已有@2发布。已注册但未默认启用，无core/security/extract6改动。

- 统一文本上下文准备：`v2.context_preparation.prepare_context` + `policies.context_preparation@1` 接收任务/指令、原消息、固定与可压缩原文 `ContextSpan`、净输入/输出预算、真实原文reader、资格守卫和已有Turn adapter。容量足够原样返回且零压缩调用；超容量按结构/段落/完整句组织map/reduce、必要相邻原文、六类保护项、进展判断及有界缩短，真实原文回查不扩大已声明范围。逐项审核稳定保护ID、压缩前状态和原文/摘要引用，无法保真或装入时明确失败，不默默提高窗口。首个实际consumer为候选 `material_analysis@2`，辅助路由、摘要/审阅检查点与同一episode派发预算均冻结；实际Document来源owner只读重建消息、输出及坐标。多段即使0/1 claim仍实际终审；完整claim留L1、派生综合仅inference、L3待确认。当前只支持文本，不在冻结内核中拦截或递归改写请求；旧material1/compose30/extract6回放保持，默认未启用material2。调用示例见双语README。

- 可选材料分析：`organize@2 / material_analysis@1 / extract@6` 已注册，默认 `organize@1 / extract@5` 保持。`v2.material_analysis.run_analysis` 复用 `OrganizeTurns`，先规划角度，按自然段组/句界拆重点段，每个分析和时间子模型接收完整可信正文、重点段及绝对坐标；实际辅助路由容量计入全文与重点段，缺容量明确失败，本机串行、远端最多两个。多段综合必须完整覆盖原claim，原条目保留L1，派生综合标inference；时间复用确定计算器并按expression真实位置选择最近记录头，保留计划/未知与引语边界。`read_document_analysis_sources` 独立核实际Document、发布快照、来源区段与只读原组织内核，不依赖可替换分析返回；旧canonical/legacy根均沿原store路径。`save_reviewed_draft` 在原人工编辑CAS事务核旧分析，再同步合法人工稿，保留可重建generated_draft。`v2.material_insights.resolve_material_comment_candidate_inputs` 与 `source_sections.comment_source_for_candidate` 依据实际单轮immutable生成及动态manifest验证@6评论显示；@3–5原路径保持。`extract@6` 动态提待确认认识，不自动发布；成功检查点恢复不重复，aux配置变化明确失败。真实同12题效果与耗时待复测，自动化传输替身不代表模型语义正确。

- 当前动态问答与冻结证明：默认 `compose@33/ladder@15/retrieve@8/rerank@2`，复用内部 `FocusedReferencedFactsOutput/FocusedReviewedScopeOutput` 和原公开AskOutput。`inspect_referenced_first_draft/reviewed_referenced_answer` 以 `compose_version='@33'` 保留原始首末结果，首稿诊断按位置给出字段、条件及修复要求，末轮逐项纠正或排除。`resolve_date_refs` 核对真实引用，普通fact/inference的附带refs按无计算权限处理；v5只增加同源明确会话日期上下文资格，事件日期、原话、角色、完整计算及剩余时间指代继续原核验。`answer_proof.read_answer_input/select_answer_input` 复验冻结策略、Schema、首末输出、来源及公开正文，供回执、信号、归属反馈与缺口共用。模型合同沿原4个嵌套句柄和2次主要调用，agentic组合按冻结retrieve策略使用9个嵌套句柄；旧13–32可显式回放。

- 全文与项目双组历史对照（2026-10-11，动态默认激活前）：`tools/rag_compare.py` 复用 pilot 的真实问答/向量/重排，完整同源原文直问用独立标签与实际引用，当时项目选材使用16k窗口对应的4500预算；完整原文wire单独使用已核验DeepSeek 1M窗口。这是原批次配置，不是当前默认。`tools/rag_compare_validate.py` 只对冻结答案补复核，新目录/合同、承接原wire预算、不重答或加载向量。`rag_judge_validation.schema_instruction` 显式附Schema与结构例子适配JSON mode，仍严格校验各答案自己的出处。实测与同模型漏判边界见 `docs/rag-pilot.md`；不从原7/9或各5个合同通过推导总体正确率。

- RAG 动态选材：`rank@4` 提供稀有词加权与缓存向量评分；默认 `ladder@15` 的 demand/progress、连续正文与关系链规则按问题缺口、边际信息和实际余额选择资料，不固定普通来源、窗口数量或宽度。普通topic已确认认识和非对话正文缺末标点时仍可贡献新增信息；只在内部比较标准化句末标点，原文窗口不改，问句、说话者metadata、duration/meaning与关联链资格沿旧边界。关系链资格由原文 collector 绑定，独立重排准入后才按来源聚合，union不继承已评分表示资格。默认 `retrieve@8` 由模型按实际结果继续搜索、阅读、回答或追问，空层下钻复用同次查询；旧 `retrieve@5` 的一次缺口补查路径保留。停止理由保持启发式；画像专门预算保留，连接按动态增量和预算准入。可信官方路由总容量200000，未知路由16000；扣除输出预留与实际Schema/消息/历史/画像等成本后校验完整输入。`policies.date_calculation` 与 `date_quote_boundaries.quote_spans` 保留连续原文坐标、引语身份和完整日期区间，记录锚点不能作为事件日期。旧 `ladder@5`/`rank@4.contextual` 的固定上限仍可显式回放，不代表当前默认。`tools.rag_judge_validation` 与 `rag_pilot.audit_answer_consistency` 复核各自冻结答案的分句、矛盾及真实摘录，原分与复核结果分列；同12题原文审查、耗时和评分边界见 `docs/rag-pilot.md`，不推广为总体质量。

- 本机向量能力探测：`local_vectors.loaded_dependencies_available` 只复用同目录、完整策略和当前健康编码器的成功加载事实；`EmbeddingSettings.local` 返回前复验代际。`local_vector_assets.installed_assets` 仅在一次探测内共用祖先路径检查，每次调用仍检查文件链接/大小。来源、私密、遗忘和修订检查保持，真实12题速度与冷启动单列见 `docs/rag-pilot.md`。

- T16.4 v2 原资源归属：`external_process._Owner` 复用现有有界采集器，统一管理原 Job、Popen HANDLE、流、描述符及读取/写入/watch 线程；资源创建纳入与关闭共用原清理锁，关闭意图阻止后续分配，清理尝试共用截止时间。原 Job 终止后查询活动数，并等待实际捕获的原进程对象退出；原 CloseHandle 成功后才清空身份，失败保留同一 owner 重试。`HostAdmission` / `HostLease` 在原映射中强持版本探测、进行中及待清理资源，关闭后接纳待清理资源只授予清理归属，不恢复执行权限。`execute_external` 仅在原资源确认关闭后，通过原 immutable payload、回执与 ExternalRuns CAS 保存终态和释放槽；物理清理失败保留原槽，领域收口仍由原 caller 回调负责。启动包 EOF 可开闸后，缺少私有 started 回报不能证明无副作用；内部 may_have_started 只校准原效果确定性，不改 started_at、旧 DTO 展示或持久化字段。验证 `test_external_process_cleanup` 与原 process/host/dispatch/execution/runtime 调用方；当前 Windows 原生故障与模拟 CLI 证据不代签真实登录、完整产品/MCP 或服务器隔离。

- T16.4 原生管道与清理归属：`core.plugin_hands.windows_appcontainer.launch_in_appcontainer` 复用原零网络 AppContainer、单进程 Job 和既有限额。默认 `stderr_reader="internal"` 保持原读取方式；可信宿主选择 `host` 后自行读取两条输出流并结束自己的读取线程，进程所有者继续管理原进程、Job、句柄和流。原 `_AnonymousStdio` 在 raw HANDLE、CRT descriptor 与 FileIO 转交期间保留当前资源身份；失败后只通过原 process/profile 活动项保留待回收资源，成功关闭后才清空。原 `WindowsContainedPluginHandsHost` 在清理成功后释放 profile 和活动项，失败允许同一所有者重试。验证 `test_plugin_hands_appcontainer_stdio`、`test_plugin_hands_contained_host` 与原 Windows AppContainer/ACL 调用方；该接点尚未接入 v2 双流采集，不证明真实 CLI 登录、MCP、研究或服务器隔离。

- T16.4 冻结执行接点：`ExternalContext.qualified_delivery` 回读原 Kernel 终态、effect、交付首修订及当前来源资格，返回脱离副本并脱敏。`external_runner.ExternalRunner.bind` 将原保存的任务、真实交付、控制文件及宿主准入绑定到原 Turn 不可变记录；`invoke` 核原持久 intent、精确原生契约和 frozen authorization facts，实际派发前再次复验材料和外发资格。`ProductTaskPlanner.handles` 仅让严格外部 task@2 避开内置模型路由。`external_execution.execute_external` 复用原工具控制、进程 owner、每用户 CAS 槽及原 Turn payload store，保存完整有界消息、终态与 operation receipt；启动证据在 CAS 之前记录，失败回放保留真实 effect certainty，不再次启动。两个原数据库不组成跨库事务，材料缺失时拒绝重跑。可信宿主须在原应用启动前注入；`external_runtime.install_external_runner` 沿原 installer 回调登记，复用同一 Context、records、Turn store、runtime 与冻结授权。默认应用保持未注册；启动后替换宿主会拒绝准备。
- T16.4 原应用授权与记忆准入：`ExternalExecutionAuthority` 回读原归档和交付，通过原扫描器核 TASK 与结构交接正文，以原项目 profile 修订签当轮批准；宿主版本探测前后使用短 `ensure_current`，不持根 profile 锁等待 CLI。`ExternalRunner.prepare` 由原 Kernel 接受与绑定，新的接受若准备失败沿原 `fail_accepted_turn` 收口，已终态回放保持。首次准备在原 records 的旁路集合 `v2_external_task_preparations` 以修订 0 原子占位，SDK 期间释放写事务；同 Turn 第二次准备不会再探测，失败占位保留，重试使用新 Turn。成功回放精确核调用输入并只读原绑定。`external_memory_admission.check_memory_configuration` 先检查真实依赖，缺依赖不占位；`require_memory_service` 以官方 SDK 探测一次目录交付，证明绑定同一原根的完成记录和回执，后续只读复验，不重复扣目录配额。唯一 Python MCP 参数含 `-I`，拒绝当前目录包覆盖；缺模块、路由、SDK或安全进程条件时在任务 CLI 启动前拒绝。完整 facts→CLI→Kernel 成功链仍未验收，T16.2 服务整合、已有登录、指定文件夹、附件和服务器隔离仍待完成。

- T16.4 MCP批准环境接线：`HostAdmission._approved_credentials`复用原可信秘密映射校验，`_memory_environment`只按原记忆准入设备钥匙白名单返回脱离副本，不交模型钥匙或继承环境；`ExternalRunner`的配置预检与实际准入两接点消费该投影，仍由原`external_memory_admission._environment`解析设备别名并屏蔽SDK默认继承项。错误保持固定码。空路由夹具只证明两个caller的环境实参，真实SDK参数和模拟CLI只证明环境消费与脱敏；缺模块/路由/安全进程条件仍原拒绝，不代签正式服务资格、握手、已有登录或完整产品运行。

- T16.4 宿主租约：`external_host.HostAdmission` 只接收应用固定的部署根、原生 CLI、认证根与内存秘密，重建 canonical argv，检查真实版本、许可修订及配置来源；`HostLease.accepted_turn` 是脱离副本，环境使用固定白名单且只留内存，caller 在 finally 关闭。`external_workspace.validate_task_path` 复用原符号链接与 Windows reparse 检查。许可读取集合为 `v2_external_host_permissions`，本接点没有新建许可写入界面。租约是时点复验，不提供 OS 原子路径锁；已有登录配置未知时拒绝，缺真实隔离启动器时 research、server 与 sandboxed commands 在版本探测前拒绝。本机空认证根及模拟 CLI 的通过证据不能证明已有登录、系统级沙箱或服务器隔离。

- T16.4 原内核执行契约：`project.task@2` 只选择 `external.task.execute@1`，绑定当前 Turn 的 `external-task-run-v1` 不可变引用，关闭三类自动上下文；原 `project.task@1` 保持。`external_execute` 仅接受精确原生工具契约，可信宿主通过 `external_execution_authority` 返回当轮 `BoundaryGrant`，原边界引擎保留硬拒绝、原 profile 修订与扫描要求，授权不写回 profile。`ai_tooling.contracts.is_external_task_execution_contract` 共用于原生构造与 manifest，只让此契约并行调用，原不可逆工具的独占规则保持；宿主仍以每用户运行槽和目录边界控制外部任务。元数据和引用格式不证明材料、用户、目录或启动权限；真实 immutable 绑定、宿主准入、外发复验及产品装配由后续运行器负责。

- T16.4 调用控制：`v2.external_dispatch.dispatch_external` 将原 `ToolExecutionContext` 的取消令牌和剩余期限传给既有进程 owner，CLI 默认最多 20 分钟；`ExternalEventParser.finished` 提供只读协议终态。结束事件在进程树清理后投影，未知用量保持空值，事件和输出保留容量上限与脱敏。调用方须先完成宿主准入，并依据最终返回结果写回执和释放运行槽，进度回调失败须避免发布未提交事实；此函数不授予外发或文件权限，也未安装产品执行器。验证采用原 Kernel 控制对象和真实模拟 CLI，真实登录与服务器隔离留集中验收。

- T16.4 版本适配器：`v2.external_adapters.build_launch_plan` 生成 `codex@1`、`claude-code@1` 的固定 argv 和文本 stdin，区分三个档位与命令请求，关闭扩权功能和会话保留；Claude 只预批准七个指定记忆工具。`v2.external_workspace.validate_memory_mcp_config` 与目录写入共用唯一 MCP 来源白名单，凭据保持环境引用，别名交给宿主解析。`LaunchPlan` 不授予外发、文件或命令权限；宿主仍须验证实际版本、托管配置、冻结 Turn、指定文件夹授权及 OS 隔离。本叶尚未启用产品运行器。验证 external_adapters、external_mcp_config、external_adapter_process 和原目录测试；模拟 CLI 覆盖真实进程、三档位、中文 cwd/stdin 与脱敏，集中 CLI 配置诊断绑定本机版本和合成 provider，不能推及已有登录或服务器环境。

- T16.4 运行底座：`v2.external_workspace.create_task_workspace` 保留原 `handoff@1` 的完整编号正文、任务及中文附件，MCP 使用固定绝对 Python 入口或宿主给定 HTTP 端点，凭据仅写环境引用；Windows 复用 `WindowsHandleTreeIo.write_new_tree`，POSIX 使用目录描述符和 `O_NOFOLLOW`，不覆盖旧任务。`v2.external_events.ExternalEventParser` 将 Codex/Claude JSONL 投影为有限事件和实际已报告用量；文字到终态统一脱敏后切片，开始、步骤及工具摘要即时输出。`v2.external_process.run_process` 以受控启动闸先绑定进程 owner，Windows Job 关闭全部后代，POSIX 使用进程组；双管道计原始字节、限额、超时及取消，返回有界脱敏尾部。进程 owner 不提供文件沙箱。这些底座尚未接入产品运行器；原交接资格、服务器 OS 隔离、版本适配器、并发与记录的产品接线由 T16.4 后续接点负责。验证 external_workspace、external_events、external_process 及 external_cli_pipeline；当前实测环境是 Windows 和模拟 CLI，POSIX 与真实 CLI 留集中验收。

- T16.4 运行记录：`v2.external_runs.ExternalRuns` 在原 `records.begin()` 事务内维护 `v2_external_runs` 与每用户运行槽，默认上限 1，由宿主传入可配置上限。`reserve` 仅首次占位返回 `reservation_created=True`，开始时间保持空；可信私有启动管道触发 `run_process(on_started=...)` 后才调用 `mark_started`。调用方在进程 owner 清理完毕并返回以后调用 `finish`，终态 CAS 与匹配槽释放同事务完成。崩溃后不按时间自动释放；同一终态回放只读返回，不释放后继任务的槽。用量只保存已报告的整数计数，未知为 `null`，不接受正文、环境和输出尾部。这是运行事实底座，不授予外发或执行权限，不改变原 Kernel 的事实责任；宿主需绑定真实用户、冻结 Turn 和 CLI 准入。验证 external_runs、external_process_started、external_run_process，以及受影响的原进程和模拟 CLI 集成测试。
- T16.8 桌面代理：`v2.external_proxy` 装配 `/api/v2/external-agent/proxy/{client}/v1/{chat/completions,responses,messages}`，原 socket 地址须为 loopback；服务器独立用户领域未就绪时拒绝。`external_proxy_protocol.last_user_text/insert_context` 处理最后用户消息，以独立 user 上下文保留原协议字段。`external_proxy_handoff.ProxyHandoff` 沿原范围解析、Query、画像、2000 token 阶梯和 Kernel 交接写回执，发送紧前复验原绑定；外发关闭、停用或失败保留客户端原 HTTP 字节。`external_proxy_transport.ProxyTransport` 用已有 HTTPX 向可信固定上游透传，凭据只用于当次内存请求，不继承默认认证或 cookies，不跟随重定向，SSE、压缩和错误字节保持，取消时关闭上游。客户端配置基址为 `/proxy/claude`（Messages）或 `/proxy/codex/v1`（OpenAI）；实际客户端验收另登记。
- T16.8 录制与保护：`external_proxy_settings` 独立旁路 CAS 保存两客户端的录制开关，默认关；设置沿原 Row/Switch 和 mono。`external_proxy_recording.ConversationRecorder` 旁观完整响应，显式 `proxy_record@1` 判断三协议终态、整段长度和短会话；整段脱敏后由原 WorkspaceIntake 创建原件，不发布认识。`proxy_context@1` 只管预算和资料标注，不改变 ACTIVE。原 `contextual_chunk_vectors.embedding_input_validation` 在可选向量缓存和 MemoryTurn 输入冻结前校验；原 `ExternalContext.prepare(validate_archive=...)` 在同事务归档前校验真实拟复制内容，回调仅收到副本。两接点默认关闭，原使用方保持原流程。

- T14.12 日志与请求编号：`shared.runtime_logging.install_runtime_logging` 在原应用工厂安装惰性 ASGI 外层，按部署根复用应用日志处理器，ContextVar 与引用租约覆盖请求、线程和后台任务；`bind_turn_id` 绑定实际 ASK/干活及幂等重放身份。`redact_log_text` 复用共享密钥规则并移除 URL 查询串，不采集正文；UTF-8 分段不超过 10 MiB，保留最近 14 天且拒绝符号链接与 Windows reparse point。原 `access_log` 使用同一脱敏函数；打包仅排除数据目录并保留 Python runtime。验证 runtime_logging、package_data_exclusion、原访问日志及实际 Turn/计时。

- T14.12 备份自检（第一阶段）：`shared/deployment.runtime_backup_roots` 统一原设置的数据库、快照与恢复操作目录；`memory_app.backup.backup_runtime` 复用原 SQLite 在线快照并启用临时恢复验证。`core/storage_provider/vault_backup_restore.verify_runtime_backup` 逐表比对记录数与最大修订，`verification_metadata` 读取旁路结果，`read_backup_catalog/write_backup_catalog` 复用原目录契约，`prune_automatic_backups` 只清理归属与结构可证的旧自动快照并保护恢复操作。`v2.daily.DailyBackup` 使用原进程间锁和事务 CAS，每日期一次，稳定 job_id/current snapshot 保持失败投影与并发重试幂等；`v2.jobs` 和 AppRouter 复用原托盘失败样式与设备传输。`tools/backup.py --verify` 独立验证已有快照；SettingsData 复用 Row、--ink2 ✓ 与 --red ✕，原因码仅 title。验证 backup_verification、jobs、daily、vault_transactional_restore_api、settingsData 与 appRouter；日志落盘和请求编号属于第二阶段。

- T12.8 纯下钻选材（第一叶）：`v2.ladder.start_ladder` 返回请求内 `LadderSelection`，在 L2 暂停并沿用同一预算、去重与上层 trace 续行；`WorkspaceQuery.prepare_drilldown/resume_drilldown/collect_lower_candidates` 复用原 collector、来源权限和时间资格，`v2.multi_query.expand_drilldown` 只融合已给定缺口问句的真实 L1/L0 结果，不发送 aux。策略 `retrieve@4` 经 get() 提供数值缺口判断、提示词、严格问句解码与下层 RRF 排序，ACTIVE 仍为 @3。新17控制分批及原42调用方通过；正式材料 aux、来源证明与质量验收仍待后叶。

- T16.1 交接能力：`v2.external_context.ExternalContext` 通过原 Kernel 的 `external.context.execute` 交付已选择材料，冻结 handoff@1、对象修订和来源权限，`report_use` 将已交付编号与原 UsageService 事实在同一事务去重写入；`delivery_receipts` 只投影实际内核完成结果。最新合入175f025664，344后端、32前端、构建和12导入契约通过。当前本机owner与显式selection，MCP和自动召回由T16.2复用；共享入库脱敏复用shared.secret_detection，设置由external_agent_settings唯一CAS owner负责。
- T15.8 评论能力：`v2.source_sections` 在实际 WorkspaceItems 创建和原文写入事务内维护区段、owner birth/run 与等值证明，供整理稿字面评论区、`insight_generation` 和可选显示投影复用；它只证明 WorkspaceItems 代际，不代替 SQL experience/recognition/document 身份。B站保持原网络边界并对原提取器返回集取点赞前30；小红书只合并同次链接截图。默认 `extract@3` 沿原 MemoryTurn/SourceEgress 提待确认候选，显式 @1/@2 保留；三编辑入口与 MarkdownBody 复用 CommentSection 的只读计数，InsightChip/CandidateHint 显示评。双版本78题对照评论2/6→6/6、原66检索与6比较语义保持；原普通稿历史修订兼容与绑定评论漂移拒绝均已测试。浏览器集中验收另登记。
- `WorkspaceItems.with_records(records)` 复用现有 processing lease 和 keyed lock，供 favorites 在原事务内切换 reader，避免重新构造 owner 形成反向导入；原事务和 revision 校验保持。
- T14.5 治理模型续读数据接点：`ProviderStoreActivation.resume_source` 冻结无正文 source 及 typed cursor，限定 primary；`ModelConfiguration.complete_governed` 使用原 `ProviderResumeOnlyOptions`，在原 Handle 执行帧内、创建 HTTP client 前绑定来源，仅 GET 读取原响应。绑定拒绝沿原 failed_transport/UNKNOWN、observer 和外发 lease 收尾，默认 OFF 与辅助用途保持。验证：六个新治理结构化流节点、三个原 background configuration 节点及三个精确 no-cache 导入契约通过；外部 HTTP 用 MockTransport 隔离。产品调用方尚未注入数据，闭合胶囊、动作 CAS、完整正文/frames/引用及用量接入未验，此数据选项不授予继续权限。

- T14.5 跨尝试检查点绑定：`SQLiteAITurnStore.resolve_model_provider_resume_source` 只读核对原失败尝试、UNKNOWN Effect、不可变路由和完整游标链；原 physical Handle 的 `bind_provider_resume` 在新实际 Handler、当前 strict run lease 与 INFLIGHT Effect 内复验并追加无正文血缘。复用原不可变集合及 checkpoint 所有权检查，不重建旧租约、不改旧终态，也不授予产品继续权限。验证：`test_ai_model_provider_resume` 的22个新节点与原 checkpoint 35个节点共57项通过，三个精确 no-cache 导入契约通过；本阶段未接 native HTTP、闭合产品胶囊或完整响应消费者。

- T14.5 Route 后台恢复（独立叶）：`kernel.provider_store_binding.route_provider_store_activation` 复验原独立choice与immutable路由、canonical双身份、实际快模型和typed原适配器；`v2.route` 仅有效ON新accepted调用取得自己的原strict run lease，并交原Runtime记录实际checkpoint，终态原接口释放。原4秒预算与400token、OFF/历史、忙租约不接管、权限撤回和UNKNOWN费用保持。新26按4/12/9/1分批、原bindings25/caller5及3精确契约通过；完整跨attempt/回执与取消接线仍待。

- T16.2 来源发送接点：`research_sources.ReadControl` 复用原来源快照、读取证明与完整来源闭包，在 SQL→JSON 资格作用域内创建原 durable wire handle；返回的委托接点在原 executor claim 与价格落盘后再次复验，退出作用域后调用原模型 handler。拒发时在原 claimed frame 保存原失败回执和 Effect 终态；`shared.llm.litellm_gateway` 的原幂等终态完成 observer 和 lease，不新建执行账本。发送中来源变化仍由事后复验拒绝逻辑结果，保留真实成功 wire 回执；最后复验退出到网络调用之间有短间隙，不提供整个传输期间的来源不变保证。验证 `test_source_wire_boundary` 的六个真实 Source/Runtime/SQLite 场景及原模型费用、网关调用方；仅模型传输为替身，完整产品 planner、派生证明和 MCP 工厂集成仍另验。

- T16.2 本机 MCP 接点：`python -m backend.memory_app.mcp` 使用 SDK stdio 和数字 loopback HTTP，不直接打开数据库；握手客户端固定为 Claude Code 或 Codex。`v2.mcp_memory` 编排原 `ExternalCatalog` / `ExternalRecall` / `ExternalContext` 与编号使用回报；`v2.mcp_intake` 将原 WorkspaceIntake、RecognitionService 和 `ExternalAgentGuard.reserve_write` 纳入同一真实事务。`v2.external_snapshot.generate_snapshot` 复用完整资格冻结与原 Turn 交付，生成带版本起止标记、时间和回执的复制快照；连接命令由 `mcp_connection.connection_metadata` 生成。当前叶已验证目录、召回、无证据投入与快照，非空证据需原域消费者闭环；完整 T16.2 尚未合入，不能用客户端编号或游标代替权限。

- T15.2部署与备份：`shared/deployment.resolve_deployment`只解析新部署形态与目录，`memory_app.serve.create_application`复用既有应用、根解析器和静态挂载，默认desktop、server同源前端及单用户根，CLI仅监听loopback。`memory_app.backup.backup_runtime/restore_runtime`及`tools/backup.py`复用现有完整快照owner与在线SQLite备份，只恢复新目录；`deploy/`提供Caddy/systemd/每日备份模板。验证test_server_deployment、test_server_backup及旧根/静态/备份测试。
- T15.2平台密钥：`security/secrets.build_model_secret_store/build_secret_store`保留Windows原DPAPI位置，非Windows选择`ServerFileSecretStore`，复用既有generation/tombstone、KeyedLockManager与interprocess_file_lock。`restrict_server_secret_file`以真实fd检查已知密钥文件并收紧权限，供读密钥和新目录恢复复用；不处理普通原件。缺主密钥/解密/锁/权限错误为固定安全码，应用沿既有detail响应返回503。验证test_server_secrets及原密钥/模型/设置/识图消费者，Linux实机Q44待验。

- T13.2 多部分工作台：`v2.multipart` 复用 `TurnExecutionService` 与既有记住、问、干活路径，按依赖并发，旁路父子 Turn 聚合回执；每个逻辑幂等键为请求键加部分序号。`v2.part_context` 将已入库原件和已完成问题的首次外发来源闭包绑定到不可变 Turn refs，主执行者、管家、专家及恢复均复验。`SourceEgressService.snapshot_original_content/validate_original_content` 只为该依赖保存完整原件身份与内容坐标，允许整理状态修订，旧严格 snapshot 接口保持。非文本原件采用冻结父子输入坐标；附件绑定第一个记住部分。`WorkspaceIntake.add_text(preserve_text=True)` 仅保存已校验片段的首尾空白，默认行为保持。`overviews/bookshelf` 暴露既有守卫的冻结事实及恢复检查，完整来源权限经私有 multipart answer RESULT 继承。可选 situation 只进问和干活冻结请求。验证：test_workbench_multipart、test_multipart_sources、test_part_context 与现有工作台、来源和契约测试。

- O1 附件依赖：`v2.attachments.OriginalReadiness` 复用 `auto_confirm` 与工作台后台任务的同进程通知，登记后读取权威状态并在原件就绪或真实失败时唤醒。`allocate_attachment_windows` 复用 `dynamic_contextual_windows`，先为每份附件保留完整非空候选，再按整组真实消息预算扩展，供 ASK 与 DO 共用。`v2.task_attachment_input.TaskAttachmentInput` 沿原 `ProductTaskPlanner` 注入最终消息、Schema 与既有包装的逐 attempt 容量校验，根授权与实际发送窗口分别保留；证明绑定原生 `model_request_id`、`attempt_id` 和冻结路由。`source_egress` 经原只读 authority owner 复验发送证明及原件、冻结 ASK、历史 multipart 的来源闭包，来源图保持无正文元数据。`attachment_context@1` 保存附件引用指令，旧 `item_id` 与旧坐标模式保持。零模型验证覆盖真实 SQLite、原生失败尝试、no-wire 问答、私密拒绝、冻结绑定和多份长附件的真实消息预算，见 `test_attachment_dependencies`、`test_attachment_windows`、`test_attachment_answer_proof`、`test_task_attachment_input`、`test_task_attachment_projection`。

- M4 订阅接入：`memory_app.chatgpt_subscription.ChatGPTSubscriptions` 管理 OIDC/PKCE、本机回调、DPAPI 令牌、跨实例刷新租约与待验证轮换、退出及官方模型目录；`shared.llm.openai_responses.ResponsesCompletion` 将原网关请求交给原生 Responses，始终消费完整流并统计用量，无自动重发；`ModelConfiguration.select_subscription` 使用新旁路选择及账号修订，保留 API/local 配置并复用冻结外发守卫。`v2.subscriptions` 只提供交付适配，`shared/ui/ChatGPTSubscriptionSettings` 与 `subscriptionApi` 复用 Row/Switch、桌面后台 URL 与少字规范。验证：test_chatgpt_subscription.py、chatgptSubscription.test.jsx 及直接相关回归。
- M4.1 订阅兼容：`ChatGPTSubscriptions.close` 与刷新共用生命周期锁，等待在途轮换落盘后关闭 HTTP；明确临时刷新失败保留授权，终态失效只保留 client_id，回复丢失不重发。`shared.llm.openai_responses.ResponsesError` 仅提供安全 `status_code/code/category/output_started/retryable`，适用于订阅 Responses 的 HTTP 与失败流，诊断正文有界读取且不保留。`model_config._model_request_failure` 为普通、流式与受管生成保留这些内部事实和原公开错误文案；它们供 Turn 重试判断，不执行重试。验证：`test_chatgpt_subscription.py`、`test_subscription_responses_errors.py`、`test_model_config.py`、`test_governed_generation.py`。
- M4.2 繁忙错误交接：`openai_responses._provider_error` 共用于原生 Responses 与网关中的结构化 SDK 错误分类，永久错误优先于繁忙提示；`litellm_gateway._model_transport_failure` 将安全分类交给已有 `ModelRetryControl` 和冻结 `retry` 策略，正文或工具输出开始后拒绝重新派发。诊断正文不写入回执或公开错误，分类器不执行重试。适用性与上游来源见 `docs/models.md`。
- M4.3 协议兼容：`openai_responses._provider_error` 识别结构化临时网关故障，保留永久错误及输出阶段保护；`litellm_gateway._ToolArgumentBuffer` 供完整返回、同步流、异步流和结构化流共同保存工具参数分片、核对单一工具身份及真实终态，并使用标准 JSON 解析完整对象。语义校验失败通过原 `StructuredResponseDecodeError` 交付，已完成运输的用量、缓存观察和请求回执继续保留。适用范围见 `docs/models.md`。

- T14.5 背景响应启用：`ModelConfiguration` 的内部 `ProviderStoreActivation` 绑定原 typed Responses adapter、当前复验及严格 primary/aux 用途；`kernel.provider_store_binding` 分别从原 Main binding 与 ASK 的同轮冻结辅助选择生成 activation。ASK 保留 Main 与 fast 各自模型、配置和 canonical 路由身份；每次 GET 复用原 physical Handle/Effect/lease、授权与价格观察，不新增外发许可。历史缺绑定保持 OFF，不晚捕获；Do 管家与 worker 在此叶保持原路由。验证：test_main_provider_background、test_aux_provider_background 及原 fast 调用方；跨尝试恢复与完整 T14.5 尚未完成。

> 2026-09-30 重构说明：目标形态见 [ARCHITECTURE.md](../ARCHITECTURE.md)。
> - 新的产品接口只放在 `src/backend/memory_app/v2/`，新的前端组件只放在 `src/frontend/src/shared/ui/`，都登记在文末的"v2 与 shared/ui"一节。
> - 下面各节描述的是现存能力。阶段 7 删除某个模块时，要同时删掉本索引中对应的条目。

编写实现前先查本索引，再读取对应源码及调用方。已有能力满足需求时直接调用；需要扩展时保持原契约。新的公共能力应有明确复用对象，统一登记用途、入口、边界和验证，不为单次代码片段创建通用框架。

组件保留在对应运行层的现有目录。本索引连接前端组件、共享工具、核心服务与桌面运行组件，不复制它们的实现。
