# Windows skill sync

Use Python 3.12 on Windows. From a clean repository root:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-web.txt -r apps\sync\requirements.txt pytest
```

Pairing and usage reporting use the repository's normal HTTP service and Windows
DPAPI. User instructions and the supported official session formats are in
[docs/agents.md](../../docs/agents.md#本机使用记录).

Run the parser and real HTTP tests with a dedicated data root:

```powershell
$syncTestRoot = Join-Path (Get-Location) 'work/client-http'
New-Item -ItemType Directory -Force $syncTestRoot | Out-Null
$env:CHRIPTMAS_APP_ROOT = (Resolve-Path $syncTestRoot).Path
$env:PYTHONPATH = 'apps/sync;src'
.\.venv\Scripts\python.exe -m pytest tests/sync_client/test_uses.py tests/sync_client/test_usage_server.py -q
```

The HTTP test requires free loopback ports 8141 and 8142. It starts the production
server with self-created users, sources, publications and session records. A local
forwarding port relays real requests and responses, then closes after the first
usage acknowledgement to verify a real connection failure. All reports must be
acknowledged before cursors are committed. Cleanup requests normal Uvicorn
shutdown and checks that its thread exits. The test never reads personal client
directories, invokes a model, or requires a browser installation. Missing runtime
dependencies fail during import rather than substituting responses.

Set `CHRIPTMAS_APP_ROOT` to an existing directory inside the checkout's `work`
directory. Use a short checkout and data path on Windows so capability packages
can be materialized within system path limits.
