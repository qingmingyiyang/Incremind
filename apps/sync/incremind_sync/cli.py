import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
from uuid import uuid4

from .errors import SyncError
from .files import synchronize
from .http import Client, server_origin
from .paths import skill_roots
from .protocol import parse_manifest
from .session_formats import event_time
from .state import LocalState
from .tasks import install, uninstall
from .uses import scan


USE_ACK = ('uses_received', 'uses_recorded', 'uses_duplicates', 'uses_unknown')


def report_ack(result, items, uses=0, *, legacy=False):
    if (not isinstance(result, dict) or type(result.get('accepted')) is not int
            or not 0 <= result['accepted'] <= items):
        raise SyncError('sync_report_response_invalid')
    if legacy and set(result) == {'accepted'}:
        return {}
    if (set(result) != {'accepted', *USE_ACK}
            or any(type(result.get(key)) is not int or result[key] < 0 for key in USE_ACK)
            or result['uses_received'] != uses
            or sum(result[key] for key in USE_ACK[1:]) != uses):
        raise SyncError('sync_report_response_invalid')
    return {key: result[key] for key in USE_ACK}


def device_time(client, device):
    settings = client.request('/api/v2/settings')
    sync = settings.get('skill_sync') if isinstance(settings, dict) else None
    devices = sync.get('devices') if isinstance(sync, dict) else None
    current = [row for row in devices if isinstance(row, dict) and row.get('device_id') == device] if isinstance(devices, list) else []
    if len(current) != 1:
        raise SyncError('sync_server_time_unknown')
    value = current[0].get('last_sync_at')
    reference = event_time(value)
    if value is not None and reference is None:
        raise SyncError('sync_server_time_unknown')
    return reference


def report_uses(client, batch, state, device, previous):
    reference = device_time(client, device)
    if reference is None or reference == previous:
        raise SyncError('sync_server_time_unknown')
    # 调用前当次文件回报已成功，使用本设备事务时间作为服务器已达到的下界。
    batch = batch.ready(datetime.fromisoformat(reference))
    counts = dict.fromkeys(USE_ACK, 0)
    for start in range(0, max(1, len(batch.uses)), 120):
        chunk = batch.uses[start:start + 120]
        result = client.request('/api/v2/skill-sync/reports', {'items': [], 'uses': list(chunk)})
        for key, value in report_ack(result, 0, len(chunk)).items():
            counts[key] += value
    batch.commit(state)
    return {**counts, 'uses_deferred': len(batch.cursor['deferred']), 'usage_unknown_records': batch.unknown}


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise SyncError('sync_arguments_invalid')


def parser():
    result = Parser(prog='incremind-sync')
    commands = result.add_subparsers(dest='command', required=True)
    pair = commands.add_parser('pair')
    pair.add_argument('--server', required=True)
    pair.add_argument('--code', required=True)
    for name in ('run', 'status', 'install', 'uninstall'):
        commands.add_parser(name)
    return result


def default_roots():
    home = Path.home()
    return {'codex': str(Path(os.environ.get('CODEX_HOME', home / '.codex')) / 'skills'),
        'claude': str(Path(os.environ.get('CLAUDE_CONFIG_DIR', home / '.claude')) / 'skills')}


def pair(state, server, code):
    if os.name != 'nt':
        raise SyncError('sync_windows_required')
    client = Client(server)
    roots = skill_roots(default_roots())
    exchanged = client.request('/api/v2/devices/exchange', {'code': code, 'name': 'Incremind sync'})
    if (not isinstance(exchanged, dict) or not isinstance(exchanged.get('key'), str)
            or re.fullmatch(r'[A-Za-z0-9_-]{43}', exchanged['key']) is None
            or not isinstance(exchanged.get('device'), dict)
            or not isinstance(exchanged['device'].get('device_id'), str)):
        raise SyncError('sync_pair_response_invalid')
    key, device = exchanged['key'], exchanged['device']['device_id']
    reference = 'sync-device-' + uuid4().hex
    previous = state.read('config.json')
    secrets = state.secrets()
    try:
        secrets.set(reference, key)
        state.write('config.json', {'server': client.server, 'roots': {name: str(path) for name, path in roots.items()},
            'key_ref': reference, 'device_id': device})
    except (OSError, ValueError, RuntimeError):
        Client(server, key).request('/api/v2/devices/logout', {})
        secrets.delete(reference)
        raise SyncError('sync_pair_save_failed') from None
    if isinstance(previous, dict) and isinstance(previous.get('key_ref'), str):
        secrets.delete(previous['key_ref'])
    try:
        saved = secrets.get_snapshot(reference)
        parse_manifest(Client(server, saved.value).request('/api/v2/skill-sync/manifest'))
    except SyncError as error:
        return {'result': 'paired', 'registration': 'pending', 'code': error.code}
    return {'result': 'paired', 'registration': 'seen', 'code': None}


def configuration(state):
    value = state.read('config.json')
    if (not isinstance(value, dict) or set(value) != {'server', 'roots', 'key_ref', 'device_id'}
            or not all(isinstance(value[key], str) and value[key] for key in ('server', 'key_ref', 'device_id'))):
        raise SyncError('sync_not_paired')
    server_origin(value['server'])
    return value


def run(state):
    value = configuration(state)
    secret = state.secrets().get_snapshot(value['key_ref'])
    if not secret.value:
        raise SyncError('sync_device_key_missing')
    client = Client(value['server'], secret.value)
    manifest = parse_manifest(client.request('/api/v2/skill-sync/manifest'))
    previous = device_time(client, value['device_id']) if manifest.usage_enabled else None
    reports = synchronize(manifest, value['roots'], state)
    counts = {result: sum(row['result'] == result for row in reports) for result in ('written', 'removed', 'conflict')}
    while reports:
        chunk = reports[:120]
        result = client.request('/api/v2/skill-sync/reports', {'items': chunk})
        report_ack(result, len(chunk), legacy=not manifest.usage_enabled)
        reports = reports[120:]
        state.write('pending-reports.json', reports)
    if not any(counts.values()):
        result = client.request('/api/v2/skill-sync/reports', {'items': []})
        report_ack(result, 0, legacy=not manifest.usage_enabled)
    if manifest.usage_enabled:
        counts.update(report_uses(client, scan(manifest, value['roots'], state), state, value['device_id'], previous))
    return counts


def main(arguments=None):
    state, command = None, None
    try:
        args = parser().parse_args(arguments)
        command = args.command
        state = LocalState.from_environment()
        with state.lock():
            if command == 'pair':
                result = pair(state, args.server, args.code)
            elif command == 'run':
                counts = run(state)
                result = {'at': datetime.now(timezone.utc).isoformat(), 'result': 'completed', 'code': None, **counts}
                state.write('last-run.json', result)
            elif command == 'status':
                result = state.read('last-run.json', {'result': 'never', 'code': None})
            else:
                repository = Path(__file__).resolve().parents[3]
                (install if command == 'install' else uninstall)(repository)
                result = {'result': command + 'ed'}
        print(json.dumps(result, ensure_ascii=False))
        return 1 if result.get('registration') == 'pending' else 0
    except (SyncError, OSError, ValueError, RuntimeError) as error:
        code = error.code if isinstance(error, SyncError) else 'sync_local_error'
        if command == 'run' and state is not None and code != 'sync_busy':
            try:
                state.write('last-run.json', {'at': datetime.now(timezone.utc).isoformat(), 'result': 'failed', 'code': code})
            except (OSError, SyncError):
                pass
        print(json.dumps({'result': 'failed', 'code': code}))
        return 1
