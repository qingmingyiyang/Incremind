import os
import sys
from contextlib import contextmanager
from pathlib import Path
from shutil import copyfile
from uuid import uuid4

import pytest


@pytest.fixture
def real_group_http():
    from fastapi.testclient import TestClient
    repository = Path(__file__).resolve().parents[3]
    assigned = Path(os.environ['CHRIPTMAS_APP_ROOT']).resolve(strict=True)
    assert assigned.is_relative_to(repository / 'work')
    root = assigned / ('g-' + uuid4().hex[:6])
    root.mkdir()
    previous = dict(os.environ)
    audit = {'active': True, 'external': 0}

    def observe(event, arguments):
        if audit['active'] and event == 'socket.connect':
            address = arguments[1]
            if not isinstance(address, tuple) or address[0] not in {'127.0.0.1', '::1', 'localhost'}:
                audit['external'] += 1
                raise RuntimeError('image_group_external_connection_refused')

    try:
        kept = {key: os.environ[key] for key in ('SYSTEMROOT', 'WINDIR', 'COMSPEC', 'PATHEXT') if key in os.environ}
        os.environ.clear()
        os.environ.update(kept)
        os.environ.update(CHRIPTMAS_APP_ROOT=str(root), CHRIPTMAS_DEPLOY='server',
            HOME=str(root / 'profile'), USERPROFILE=str(root / 'profile'),
            APPDATA=str(root / 'appdata'), LOCALAPPDATA=str(root / 'local'), PATH=str(root / 'bin'),
            TEMP=str(root / 'temp'), TMP=str(root / 'temp'),
            CODEX_HOME=str(root / 'codex'), CLAUDE_CONFIG_DIR=str(root / 'claude'),
            CHRIPTMAS_COMPANION_MODE='development', LITELLM_LOCAL_MODEL_COST_MAP='True')
        (root / 'config').mkdir()
        (root / 'temp').mkdir()
        copyfile(repository / 'config/settings.toml.example', root / 'config/settings.toml')
        sys.addaudithook(observe)
        from backend.memory_app.app import create_app
        os.environ['CHRIPTMAS_DEPLOY'] = 'desktop'
        application = create_app(runtime_root=root)
        with TestClient(application) as client:
            yield root, application.state.recognition_records, client
        assert audit['external'] == 0
    finally:
        audit['active'] = False
        os.environ.clear()
        os.environ.update(previous)


@contextmanager
def observed_model_wires():
    calls = []

    def observe(code, offset):
        if code.co_name == 'begin_model_wire_attempt':
            calls.append(code.co_name)

    tool = next(identity for identity in range(6) if sys.monitoring.get_tool(identity) is None)
    sys.monitoring.use_tool_id(tool, 'local-workbench-wire-observation')
    try:
        sys.monitoring.register_callback(tool, sys.monitoring.events.PY_START, observe)
        sys.monitoring.set_events(tool, sys.monitoring.events.PY_START)
        yield calls
    finally:
        sys.monitoring.set_events(tool, 0)
        sys.monitoring.register_callback(tool, sys.monitoring.events.PY_START, None)
        sys.monitoring.free_tool_id(tool)
