# 设置面板真实集成检查

在仓库的 `src/frontend` 目录执行：

```powershell
npm test -- --config ../../tests/frontend/integration-settings/vitest.config.mjs --maxWorkers=1
```

使用 Windows 项目 `.venv`、真实生产 ASGI 工厂、SQLite 和设置接口。脚本在 `work/S1-live-*` 创建独立资料根，复制公开配置示例，保存专用验证值，禁止外发且不调用模型。仅在自有 Uvicorn 确认绑定 8001 后开始请求，结束后关闭自有服务。8001 已被占用时直接失败。普通前端测试不自动收集 `.real.jsx`。

覆盖单价独立保存、模型与快模型及单价的顺序提交、部分成功后的修正重试、真实第二客户端的价格与快模型 CAS 冲突、冲突后重复保存、已观察父模型变化后的停止，以及首项失败后不提交后续字段。订阅账号在 GET 与 PATCH 之间变化的原子保护受既有接口字段限制，本检查只验证已经观察到的变化。

## 原生剪贴板验证

`mcpConnection.test.jsx` 的复制用例使用真实 SettingsPage、生产 HTTP 服务和 Chromium 原生 clipboard API。每次创建两个私有 Xvfb display，使用 xclip 核对目标内容和控制内容。浏览器通过独立 X11 连接运行，原 Wayland、WSLg 显示连接与 Windows 剪贴板不参与。四项复制用例核对真实复制结果，三个元数据用例另核对原生写入次数为零；调用次数通过浏览器调试协议观察，原生方法保持原状。

### 正常安装

在仓库根目录的 Windows PowerShell 中安装独立测试依赖，项目依赖文件保持原值：

```powershell
npm --prefix work/browser-tools install playwright-core@1.65.1
```

在选定的 Ubuntu WSL 发行版中安装系统依赖。下列命令在 Linux 本地的项目工作目录执行，生成的浏览器与 Node 目录可以放在任意专用工作目录：

```bash
sudo apt-get update
sudo apt-get install -y --no-install-recommends xvfb xclip xauth curl unzip ca-certificates libnss3 libatk-bridge2.0-0 libxkbcommon0 libgbm1 libasound2t64 libgtk-3-0 libxcomposite1 libxdamage1 libxrandr2 libcups2 libpangocairo-1.0-0
taskRoot="$PWD/work/native-clipboard"
mkdir -p "$taskRoot"
curl -fL https://nodejs.org/dist/v22.16.0/node-v22.16.0-linux-x64.tar.xz -o "$taskRoot/node.tar.xz"
tar -xf "$taskRoot/node.tar.xz" -C "$taskRoot"
curl -fL https://storage.googleapis.com/chrome-for-testing-public/158.0.8127.36/linux64/chrome-linux64.zip -o "$taskRoot/chrome.zip"
unzip -q "$taskRoot/chrome.zip" -d "$taskRoot"
```

### 显式配置与执行

在 Windows PowerShell 中设置以下五项。示例路径需要替换为上述实际安装位置，Playwright 入口使用该仓库在 WSL 中的绝对路径：

```powershell
$env:CHRIPTMAS_TEST_WSL_DISTRO='Ubuntu-24.04'
$env:CHRIPTMAS_TEST_LINUX_NODE='/path/to/work/native-clipboard/node-v22.16.0-linux-x64/bin/node'
$env:CHRIPTMAS_TEST_LINUX_BROWSER='/path/to/work/native-clipboard/chrome-linux64/chrome'
$env:CHRIPTMAS_TEST_LINUX_WORK='/path/to/work/native-clipboard/samples'
$env:CHRIPTMAS_TEST_PLAYWRIGHT_CORE='/mnt/c/path/to/repository/work/browser-tools/node_modules/playwright-core/index.mjs'
cd src/frontend
npm test -- ../../tests/frontend/mcpConnection.test.jsx
```

缺少配置、执行文件或模块时直接失败，不提供替代剪贴板。后端会使用仓库 `work/` 下的新样例目录，也可通过 `CHRIPTMAS_TEST_SETTINGS_ORIGIN` 指定已启动的本任务隔离后端。Vite 使用 8128 端口，WSL 通过默认路由访问 Windows 的这个临时页面端口。该端口需要能够从 WSL 访问。

仅复验四项复制用例时添加 `-t 'loads the actual client|shows copy failure|ignores late clipboard'`。其余七项由完整文件执行覆盖。两组服务均通过 stdin EOF 请求正常退出，各自的正常退出期限为 20 秒；文件的清理 hook 预留 30 秒，两个退出过程并行执行。
