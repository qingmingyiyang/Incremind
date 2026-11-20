from contextlib import contextmanager
import json
import os
from pathlib import Path
from uuid import uuid4

from .errors import SyncError
from .paths import check_path
from .protocol import TARGETS, valid_directory, valid_name


def atomic_json(path, value):
    check_path(path)
    temporary = path.with_name('.' + uuid4().hex + '.tmp')
    try:
        with temporary.open('x', encoding='utf-8', newline='\n') as output:
            json.dump(value, output, ensure_ascii=False, allow_nan=False)
            output.write('\n')
            output.flush()
            os.fsync(output.fileno())
        check_path(path)
        os.replace(temporary, path)
    finally:
        if temporary.exists():
            temporary.unlink()


class LocalState:
    def __init__(self, root):
        self.root = check_path(Path(root))

    @classmethod
    def from_environment(cls):
        value = os.environ.get('APPDATA')
        if not value or not Path(value).is_absolute():
            raise SyncError('sync_appdata_missing')
        return cls(Path(value) / 'Incremind/sync')

    def prepare(self):
        check_path(self.root)
        self.root.mkdir(parents=True, exist_ok=True)
        check_path(self.root)

    def read(self, name, default=None):
        path = check_path(self.root / name)
        try:
            return json.loads(path.read_text(encoding='utf-8'))
        except FileNotFoundError:
            return default
        except (json.JSONDecodeError, UnicodeError):
            raise SyncError('sync_state_invalid') from None

    def write(self, name, value):
        self.prepare()
        atomic_json(self.root / name, value)

    def delete(self, name):
        path = check_path(self.root / name)
        path.unlink(missing_ok=True)

    def pending(self):
        value = self.read('pending-reports.json', [])
        if (not isinstance(value, list) or any(
                not isinstance(row, dict) or set(row) != {'name', 'target', 'revision', 'result', 'directory_names'}
                or not valid_name(row['name']) or row['target'] not in TARGETS
                or type(row['revision']) is not int or row['revision'] < 1
                or not isinstance(row['result'], str) or row['result'] not in {'written', 'conflict', 'removed'}
                or not isinstance(row['directory_names'], list) or len(row['directory_names']) > 1
                or any(not valid_directory(directory) for directory in row['directory_names']) for row in value)):
            raise SyncError('sync_state_invalid')
        return value

    def enqueue(self, report):
        values = {(row['target'], row['name']): row for row in self.pending()}
        values[report['target'], report['name']] = report
        self.write('pending-reports.json', list(values.values()))

    def secrets(self):
        if os.name != 'nt':
            raise SyncError('sync_windows_required')
        from backend.security.secrets import DPAPIFileSecretStore
        self.prepare()
        return DPAPIFileSecretStore(check_path(self.root / 'secrets.json'))

    @contextmanager
    def lock(self):
        if os.name != 'nt':
            raise SyncError('sync_windows_required')
        import msvcrt

        self.prepare()
        path = check_path(self.root / 'run.lock')
        with path.open('a+b') as handle:
            if handle.seek(0, os.SEEK_END) == 0:
                handle.write(b'0')
                handle.flush()
            handle.seek(0)
            try:
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError:
                raise SyncError('sync_busy') from None
            try:
                yield
            finally:
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
