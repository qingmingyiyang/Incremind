import asyncio
import json
import os
from pathlib import Path
import sys
from threading import Thread


repository = Path(__file__).resolve().parents[3]
root = Path(sys.argv[1]).resolve(strict=True)
if not root.is_relative_to((repository / 'work').resolve()):
    raise ValueError('app_acceptance_requires_owned_work_directory')
sys.path.insert(0, str(repository))
from tests.memory_app.v2.test_server_product_composition import environment

isolated = environment(root, root)
isolated.update(APPDATA=str(root / 'appdata'), CODEX_HOME=str(root / 'codex'),
    CLAUDE_CONFIG_DIR=str(root / 'claude'), TEMP=str(root / 'temp'), TMP=str(root / 'temp'),
    HF_HOME=str(root / 'hf'), HF_HUB_OFFLINE='1', LITELLM_LOCAL_MODEL_COST_MAP='True', CHRIPTMAS_DEPLOY=sys.argv[3])
for directory in ('bin', 'temp', 'profile', 'codex', 'claude', 'appdata', 'local'):
    (root / directory).mkdir(exist_ok=True)
isolated['PATH'] = str(root / 'bin')
os.environ.clear()
os.environ.update(isolated)
sys.path.insert(0, str(repository / 'src'))
from cryptography.fernet import Fernet

os.environ['CHRIPTMAS_SERVER_MASTER_KEY'] = Fernet.generate_key().decode('ascii')


def isolate(event, arguments):
    if event == 'subprocess.Popen':
        raise RuntimeError('app_acceptance_external_process_forbidden')
    if event == 'socket.getaddrinfo' and arguments[0] not in {'127.0.0.1', '::1', 'localhost'}:
        raise RuntimeError('app_acceptance_external_name_resolution_forbidden')
    if event == 'socket.connect':
        address = arguments[1]
        if not isinstance(address, tuple) or address[0] not in {'127.0.0.1', '::1'}:
            raise RuntimeError('app_acceptance_external_connection_forbidden')


sys.addaudithook(isolate)
import uvicorn
from backend.memory_app.app import app as desktop_entry, create_server_app

port = int(sys.argv[2])
application = create_server_app(port=port) if sys.argv[3] == 'server' else desktop_entry
if sys.argv[3] == 'server':
    pairing = application.state.device_registry.issue_pairing(user_id='local-user', actor='install')
    print('PAIRING:' + json.dumps(pairing['code']), flush=True)
server = uvicorn.Server(uvicorn.Config(application, host='127.0.0.1', port=port, log_level='warning',
    limit_concurrency=48 if len(sys.argv) > 4 and sys.argv[4] == 'routing' else None))


def shutdown_on_eof():
    sys.stdin.buffer.read()
    server.should_exit = True


async def serve():
    if len(sys.argv) > 4:
        if sys.argv[3] != 'desktop' or sys.argv[4] not in {'library', 'routing'}:
            raise ValueError('app_fixture_dataset_invalid')
        if sys.argv[4] == 'routing':
            from routing_data import seed_routing
            samples = await seed_routing(application, root)
        else:
            from app_data import seed_library
            samples = await seed_library(application, root)
        print('SAMPLES:' + json.dumps(samples), flush=True)
    Thread(target=shutdown_on_eof, daemon=True).start()
    await server.serve()


asyncio.run(serve())
