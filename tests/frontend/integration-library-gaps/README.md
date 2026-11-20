# 历史待补读取的真实 HTTP 验证

在 Windows 仓库根目录使用项目正常依赖：

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt -r requirements-dev.txt
npm --prefix src/frontend ci
Set-Location src/frontend
npm test -- ../../tests/frontend/libraryGapsHttp.test.jsx
npm test -- ../../tests/frontend/libraryGapsRouter.test.jsx ../../tests/frontend/libraryGapsComposer.test.jsx
```

入口复用 integration-settings/realSettingsServer.js 的动态端口、原生 HTTP 与监督退出，只通过 serverScript 选择本目录的独立样例应用。默认设置页夹具保持原入口。依赖缺失直接报错。

server.py 在导入生产应用前，核对本仓库 work 下的解析后绝对目录，并隔离个人目录、Codex/Claude 配置、模型缓存和 PATH。外部连接及外部进程被禁止，监督管道关闭后正常退出 Uvicorn。

样例只写普通项目、三条没有回答回执的公开历史 ASK 行和一个已存历史待补分组。分组锚点的修订取自真实仓储返回值。生产 Gaps.current 按已有历史读取合同核对这些记录；没有写冻结内核、原生请求或新待补生成证明。测试控制接口只重建自有样例、移除该历史分组及读取自有状态。

八个同名用例验证历史列表、空列表、实际无正文 204、显式丢弃、重复点击、请求中止、迟到读取和真实并发变更后的安全错误反馈。真实 404 来自并发移除历史分组后执行原生产丢弃路由。请求屏障只控制原生请求调度，不替换响应。

Router 六项保留原来的项目交接、输入焦点、跨页草稿、重复项目名称、跨项目接受与拒绝、上传期间切换项目断言。文件使用项目 undici 原生 FormData；普通 remember 实际写入私密样例项目。拒绝场景先以相同实际 Idempotency-Key 提交另一正文，随后原始请求收到生产 409，精确核对两次服务端请求及唯一前端发送。上传完成后的页面切换只控制响应交付时刻，仍使用实际上传回执，不构造响应。

旧 libraryGaps.test.jsx 的 17 个原名场景分别由 Composer 三项、历史 HTTP 八项和 Router 六项承接。旧 fetch 替代夹具随最后四项迁出后删除。

这些结果不证明新待补生成。新生成所需冻结 ASK 证据、模型效果和外发场景继续由对应测试或验收负责。
