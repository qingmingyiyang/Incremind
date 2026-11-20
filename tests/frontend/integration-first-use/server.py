import os
from pathlib import Path
import sys
from threading import Thread


def main():
    repository = Path(__file__).resolve().parents[3]
    root = Path(sys.argv[1]).resolve(strict=True)
    if not root.is_relative_to(repository / 'work' / 'first-use'):
        raise ValueError('首次使用验收必须使用仓库内的 work/first-use')
    sys.path.insert(0, str(repository))
    from tests.memory_app.v2.test_server_product_composition import environment
    isolated = environment(root, root)
    for name in ('temp', 'bin'):
        (root / name).mkdir(exist_ok=True)
    isolated.update(APPDATA=str(root / 'appdata'), CODEX_HOME=str(root / 'codex'),
                    CLAUDE_CONFIG_DIR=str(root / 'claude'), PATH=str(root / 'bin'),
                    TEMP=str(root / 'temp'), TMP=str(root / 'temp'),
                    LITELLM_LOCAL_MODEL_COST_MAP='True')
    os.environ.clear()
    os.environ.update(isolated)
    sys.path.insert(0, str(repository / 'src'))
    from cryptography.fernet import Fernet
    os.environ['CHRIPTMAS_SERVER_MASTER_KEY'] = Fernet.generate_key().decode('ascii')
    from backend.memory_app.app import create_server_app
    from backend.shared.deployment import DeploymentLayout
    import uvicorn

    application = create_server_app(layout=DeploymentLayout('server', root / 'users/local-user', root), port=8164)
    registry = application.state.device_registry
    installed = registry.exchange(registry.issue_pairing(user_id='local-user', actor='install')['code'], name='首次使用验收管理')
    actor = registry.authenticate(installed['key'])
    for index in range(2):
        application.state.server_users.create(actor, name=f'首次使用 {index}',
            login_name=f'y8-{index}', password='Y8-isolated-sample-password')
    server = uvicorn.Server(uvicorn.Config(application, host='127.0.0.1', port=8164,
        access_log=False, log_level='warning', use_colors=False))

    def stop():
        sys.stdin.buffer.read()
        server.should_exit = True

    Thread(target=stop, daemon=True).start()
    print('Y8_SERVER_READY', flush=True)
    server.run()


if __name__ == '__main__':
    main()
