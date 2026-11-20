from pathlib import Path
import subprocess
import sys

from incremind_sync.tasks import task_commands


def test_scheduler_commands_use_pythonw_and_both_triggers():
    root = Path('E:/Sample Repository')
    commands = task_commands(root)
    assert len(commands) == 2
    schedules = {command[command.index('/SC') + 1] for command in commands}
    assert schedules == {'MINUTE', 'ONLOGON'}
    minute = next(command for command in commands if 'MINUTE' in command)
    assert minute[minute.index('/MO') + 1] == '30'
    for command in commands:
        action = command[command.index('/TR') + 1]
        assert 'pythonw.exe' in action
        assert 'incremind_sync' in action
        assert action.endswith(' run')
        assert '/F' not in command


def test_scheduled_script_entry_loads_outside_the_repository(tmp_path):
    root = Path(__file__).resolve().parents[2]
    completed = subprocess.run([sys.executable, str(root / 'apps/sync/incremind_sync/__main__.py'), '--help'],
        cwd=tmp_path, capture_output=True, timeout=30)
    assert completed.returncode == 0
    assert b'{pair,run,status,install,uninstall}' in completed.stdout
