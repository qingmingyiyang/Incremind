from pathlib import Path
import subprocess

from .errors import SyncError


TASK_NAMES = ('Incremind Skill Sync', 'Incremind Skill Sync Login')


def _execute(command):
    try:
        return subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, timeout=30)
    except subprocess.TimeoutExpired:
        raise SyncError('sync_task_timeout') from None


def task_commands(repository):
    repository = Path(repository)
    executable = repository / '.venv/Scripts/pythonw.exe'
    entry = repository / 'apps/sync/incremind_sync/__main__.py'
    command = subprocess.list2cmdline([str(executable), str(entry), 'run'])
    return [
        ['schtasks', '/Create', '/TN', TASK_NAMES[0], '/SC', 'MINUTE', '/MO', '30', '/TR', command],
        ['schtasks', '/Create', '/TN', TASK_NAMES[1], '/SC', 'ONLOGON', '/TR', command],
    ]


def install(repository):
    repository = Path(repository)
    if not (repository / '.venv/Scripts/pythonw.exe').is_file():
        raise SyncError('sync_pythonw_missing')
    commands = task_commands(repository)
    created = []
    try:
        for command in commands:
            result = _execute(command)
            if result.returncode:
                raise SyncError('sync_task_install_failed')
            created.append(command[3])
    except (OSError, subprocess.TimeoutExpired, SyncError):
        for name in created:
            _remove_owned(repository, name)
        raise SyncError('sync_task_install_failed') from None


def uninstall(repository):
    for name in TASK_NAMES:
        _remove_owned(repository, name)


def _remove_owned(repository, name):
    import xml.etree.ElementTree as ET

    repository = Path(repository)
    query = _execute(['schtasks', '/Query', '/TN', name, '/XML'])
    if query.returncode:
        raise SyncError('sync_task_query_failed')
    try:
        root = ET.fromstring(query.stdout)
    except ET.ParseError:
        raise SyncError('sync_task_invalid') from None
    ns = {'t': 'http://schemas.microsoft.com/windows/2004/02/mit/task'}
    actions = root.find('t:Actions', ns)
    if actions is None or len(actions) != 1 or actions[0].tag != '{' + ns['t'] + '}Exec':
        raise SyncError('sync_task_conflict')
    action = actions[0]
    command = action.findtext('t:Command', namespaces=ns)
    if not command:
        raise SyncError('sync_task_conflict')
    arguments = action.findtext('t:Arguments', default='', namespaces=ns)
    expected_arguments = subprocess.list2cmdline([str(repository / 'apps/sync/incremind_sync/__main__.py'), 'run'])
    if (Path(command.strip('"')).resolve() != (repository / '.venv/Scripts/pythonw.exe').resolve()
            or arguments != expected_arguments):
        raise SyncError('sync_task_conflict')
    result = _execute(['schtasks', '/Delete', '/TN', name, '/F'])
    if result.returncode:
        raise SyncError('sync_task_remove_failed')
