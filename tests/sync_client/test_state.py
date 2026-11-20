import json
import os
from pathlib import Path
import subprocess
import sys

from incremind_sync.state import LocalState


def test_real_process_lock_rejects_concurrent_command_without_changing_status(tmp_path, monkeypatch):
    monkeypatch.setenv('APPDATA', str(tmp_path / 'appdata'))
    repository = Path(__file__).resolve().parents[2]
    state = LocalState.from_environment()
    state.write('last-run.json', {'result': 'completed', 'at': '2026-11-18T00:00:00+00:00', 'code': None})
    before = (state.root / 'last-run.json').read_bytes()
    with state.lock():
        result = subprocess.run([sys.executable, '-m', 'incremind_sync', 'run'],
            env={**os.environ, 'PYTHONPATH': str(repository / 'apps/sync') + os.pathsep + str(repository / 'src')},
            cwd=repository, capture_output=True, timeout=30)
        assert result.returncode == 1
        assert json.loads(result.stdout)['code'] == 'sync_busy'
    assert (state.root / 'last-run.json').read_bytes() == before


def test_dpapi_roundtrip_does_not_write_plaintext(tmp_path):
    from secrets import token_urlsafe

    state = LocalState(tmp_path / 'state')
    value = token_urlsafe(32)
    store = state.secrets()
    store.set('sample-device', value)
    assert store.get_snapshot('sample-device').value == value
    assert not any(value.encode() in path.read_bytes() for path in state.root.iterdir() if path.is_file())
    store.delete('sample-device')
    assert store.get_snapshot('sample-device').value == ''
