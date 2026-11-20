# 上下文操作真实 HTTP 验证

沿项目正常环境安装 Python 3.12、`requirements-web.txt` 与 `requirements-dev.txt`，在 `src/frontend` 执行 `npm ci`。无需个人模型配置、密钥或 Codex/Claude 会话目录。缺少必需依赖时服务启动失败，保留原始错误。

在仓库的 `src/frontend` 目录执行：

```powershell
npm test -- ../../tests/frontend/contextMethods.test.jsx --maxWorkers=1 --no-file-parallelism
```

执行前将 `HOME`、`USERPROFILE`、应用数据目录、`CODEX_HOME`、`CLAUDE_CONFIG_DIR`、XDG 目录及临时目录指向本任务 `work` 下的独立样例，移除模型密钥和已有测试 origin。测试自动在本仓库 `work/CTX-*` 创建隔离应用数据，子进程导入应用前核对 `CHRIPTMAS_APP_ROOT` 的绝对路径。端口由操作系统动态分配，不复用既有服务。

入口使用生产 `create_app`、SQLite 事务库和既有 `context-feedback` 路由。自建历史会话只作为既有资料的显示输入，不执行模型生成。验收覆盖划掉后的持久记录、原回执不变、重开后的真实读回、切换对话后旧请求完成不影响新条目。

晚请求场景暂停真实请求的调度，释放后仍执行原生产路由及事务；没有替换 fetch、组件、模型或路由响应。测试观察接口仅返回自建记录、实际请求和真实反馈。正常结束先释放等待请求，再关闭监督管道，等待 Uvicorn 正常退出。
