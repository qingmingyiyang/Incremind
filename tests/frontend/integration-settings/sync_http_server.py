import os
from pathlib import Path
import sys


def main():
    repository = Path(__file__).resolve().parents[3]
    root = Path(sys.argv[1]).resolve(strict=True)
    if not root.is_relative_to((repository / 'work' / 'r').resolve()):
        raise ValueError('同步设置检查必须使用当前工作树的 work/r 目录')
    backend = Path(os.environ.get('CHRIPTMAS_SYNC_BACKEND_SRC', repository / 'src')).resolve(strict=True)
    sys.path.insert(0, str(repository))
    from tests.memory_app.v2.test_server_product_composition import environment

    isolated = environment(root, root)
    isolated.update(PYTHONPATH=str(backend), APPDATA=str(root / 'appdata'),
                    CODEX_HOME=str(root / 'codex'), CLAUDE_CONFIG_DIR=str(root / 'claude'),
                    LITELLM_LOCAL_MODEL_COST_MAP='True')
    binaries = root / 'bin'
    binaries.mkdir(exist_ok=True)
    isolated['PATH'] = str(binaries)
    os.environ.clear()
    os.environ.update(isolated)
    sys.path.insert(0, str(backend))
    from cryptography.fernet import Fernet
    os.environ['CHRIPTMAS_SERVER_MASTER_KEY'] = Fernet.generate_key().decode('ascii')
    from backend.memory_app.app import create_server_app
    from backend.shared.deployment import DeploymentLayout
    import uvicorn

    application = create_server_app(layout=DeploymentLayout('server', root / 'users/local-user', root), port=8001)
    registry = application.state.device_registry
    bootstrap = registry.exchange(registry.issue_pairing(user_id='local-user', actor='install')['code'], name='界面验收管理员')
    actor = registry.authenticate(bootstrap['key'])
    application.state.server_users.create(actor, name='同步设置验收', login_name='sync-ui', password='Y3-ui-test-password')
    uvicorn.run(application, host='127.0.0.1', port=8001, access_log=False, log_level='info', use_colors=False)


if __name__ == '__main__':
    main()
