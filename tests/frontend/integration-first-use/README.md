# Y8 真实首次使用验收

在仓库根目录执行，使用生产 create_server_app、正常非管理员账号、真实 HTTP、实际目录选择与 Edge 独立上下文。样例、用户空间和浏览器临时资料位于 `work/first-use/run-*`。后端使用 8164，Vite 使用 8165，两端口必须预先空闲。

每种布局使用新的 space-* 生产数据根、两个普通账号，分别走导入与示例路径；布局之间正常关闭上一后端，避免累积用户应用。浏览器上下文独立，样例不会影响下一画面的首次使用判定。

准备本仓库的 `.venv`、匹配锁文件的前端依赖以及 Playwright Core。下面的示例使用安装在 `work/browser-tools` 的 Playwright Core。

```powershell
$env:CHRIPTMAS_TEST_PLAYWRIGHT_CORE = (Resolve-Path 'work/browser-tools/node_modules/playwright-core/index.mjs').Path
node tests/frontend/integration-first-use/browser-check.mjs
node tests/frontend/integration-first-use/browser-check.mjs --panels-only
```

`--red` 只验证首屏导入技能入口的缺失。正常完整运行检查三处画面与四种布局，共 12 张截图；还检查真实导入结果、导入不增加原件、同步行可达、真实示例原件与 `samples/agent-methods.md` 一致、第一次提问的纠正动作在更多菜单中且原面板可达。

导入面板另记 importPanel 并截图至 panels/，不与三屏 12 张混计。面板打开时核对背景真实不可见、不可聚焦、不可命中、原生 Chromium 辅助访问树中没有背景节点，并检查初始与 Tab 焦点、关闭后的焦点恢复及布局保留。inert、aria-hidden 作为原始属性观测值保留；统一清点整个工作区的 8/40 预算和面板边界。单项失败累计到 failures，继续收集其余可达画面，任何失败都会使总结果失败。

`--panels-only` 单独复验四种布局的面板、背景真实隐藏、手动关闭后的焦点恢复及其预算，输出 browser-panels.json。完整普通路径保留实际的两步导入，不加入手动关闭并重开的探针动作。两个入口分别保留结果；仅面板变化且三屏和字体 CSS 未变化时，可与同一候选链已通过的三屏证据分别交付。

预算沿用产品 countRestBudget，检查 8 控件、40 字；首屏字号为桌面 52px、手机 30px，字重 700。每处报告保存实际清点、可见控件字号、主题、溢出、错误和步骤记录。登录的三个表单动作单独登记，内容路径的 click 与 file-selection 分开记录；目录选择为浏览器自动化提交真实目录，不将操作系统文件选择器内部动作宣称为实测点击。

控制台和资源错误的检查范围为正常登录后的工作台首次使用路径；报告保留 observationScope。每次运行同时保留带时间的 JSON 和最新结果，不覆盖早前失败证据。

服务器环境移除模型凭据并使用空的自建工具目录，每个账号核对生成模型未配置。本入口不调用真实模型，不自动确认认识，不接管或发布技能，不读取个人技能、会话目录和剪贴板。登录后设备钥匙仅由产品保存在独立浏览器上下文中，不写验收输出。

`browser-green.json` 与 `browser-panels.json` 的 passed 都必须为 true，三个静止画面的 count、字体与截图应一致。进程退出错误或清理失败也判定失败。结束后自有后端通过 stdin EOF 正常关闭，Vite 结束；Node 的 signalCode 与 exitCode 都用于核对退出。
