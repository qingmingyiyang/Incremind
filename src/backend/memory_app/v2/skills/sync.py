from datetime import datetime, timezone
from uuid import NAMESPACE_URL, uuid5
from .import_records import manifest_adoptions, relative_path, report_directories
from .preferences import preferences
from .uses import AgentSkillUses

STATES = 'v2_skill_sync_states'
_NO_USES = object()


class SkillSync:
    def __init__(self, publications):
        self.publications = publications
        self.records, self.owner = publications.records, publications.owner

    def _identity(self, device, target, name):
        return 'skill-sync-' + uuid5(NAMESPACE_URL, '/'.join([self.owner, device, target, name])).hex

    def _device_state(self, tx, device, *, synced=False, conflict=False):
        identity = self._identity(device, 'device', 'status')
        previous = tx.read(STATES, identity)
        now = datetime.now(timezone.utc).isoformat()
        payload = dict(previous.payload) if previous else {
            'kind': 'device', 'owner_id': self.owner, 'device_id': device, 'at': None, 'result': None}
        payload['seen_at'] = now
        if synced:
            payload.update(at=now, result='conflict' if conflict else 'synced')
        tx.put(STATES, identity, payload, expected_revision=previous.revision if previous else 0)

    def manifest(self, device):
        with self.records.begin() as tx:
            items = self.publications.manifest_items(tx)
            self._device_state(tx, device)
            # 设备见过的名字留在同一旁路集合，撤回后的移除回报仍能验证归属。
            for item in items:
                identity = self._identity(device, item['target'], item['name'])
                previous = tx.read(STATES, identity)
                binding = {'export_id': item['export_id'], 'revision': item['revision']}
                if previous is None:
                    tx.put(STATES, identity, {'kind': 'manifest', 'owner_id': self.owner, 'device_id': device,
                        'target': item['target'], 'name': item['name'], 'result': None,
                        'revision': item['revision'], 'seen_revisions': [item['revision']],
                        'directory_names': [], 'at': None}, expected_revision=0)
                    previous = tx.read(STATES, identity)
                if (item['revision'] not in previous.payload['seen_revisions']
                        or binding not in previous.payload.get('seen_publications', [])):
                    tx.put(STATES, identity, {**previous.payload,
                        'seen_revisions': sorted(set(previous.payload['seen_revisions']) | {item['revision']}),
                        'seen_publications': [*previous.payload.get('seen_publications', []), binding]},
                        expected_revision=previous.revision)
            usage_enabled = preferences(tx)['usage_enabled']
            adoptions = manifest_adoptions(tx, self.owner, items)
            tx.commit()
        return {'items': items, 'usage_enabled': usage_enabled, 'adoptions': adoptions}

    def reports(self, device, items, *, uses=_NO_USES):
        if not isinstance(items, list) or len(items) > 120:
            raise ValueError('invalid_skill_request')
        accepted, conflict = 0, False
        with self.records.begin() as tx:
            use_result = AgentSkillUses(self.publications).process(tx, device, [] if uses is _NO_USES else uses)
            for item in items:
                if (not isinstance(item, dict) or set(item) != {
                        'name', 'target', 'revision', 'result', 'directory_names'}
                        or not isinstance(item['name'], str) or not isinstance(item['target'], str)
                        or item['target'] not in {'codex', 'claude'}
                        or type(item['revision']) is not int or item['revision'] < 1
                        or not isinstance(item['result'], str) or item['result'] not in {'written', 'conflict', 'removed'}
                        or not isinstance(item['directory_names'], list)
                        or len(item['directory_names']) > 60
                        or any(not isinstance(name, str) for name in item['directory_names'])):
                    raise ValueError('invalid_skill_request')
                identity = self._identity(device, item['target'], item['name'])
                previous = tx.read(STATES, identity)
                if previous is None or item['revision'] not in previous.payload['seen_revisions']:
                    continue
                directories = []
                for directory in item['directory_names']:
                    try:
                        directories.append(relative_path(directory))
                    except ValueError:
                        raise ValueError('invalid_skill_request') from None
                tx.put(STATES, identity, {**previous.payload, 'kind': 'report', 'result': item['result'],
                    'revision': item['revision'], 'directory_names': sorted(set(directories)
                        & report_directories(tx, self.owner, item['target'], item['name'])),
                    'at': datetime.now(timezone.utc).isoformat()}, expected_revision=previous.revision)
                accepted += 1
                conflict = conflict or item['result'] == 'conflict'
            self._device_state(tx, device, synced=True, conflict=conflict)
            tx.commit()
        return {'accepted': accepted, **use_result}


def sync_settings(records, registry, user_id):
    if registry is None or user_id is None:
        return {'devices': []}
    devices = {device['device_id']: device for device in registry.list_devices(user_id)
        if device.get('revoked_at') is None}
    result = []
    for row in records.list(STATES):
        value = row.payload
        device = devices.get(value.get('device_id'))
        if value.get('kind') == 'device' and value.get('owner_id') == 'local-user' and device:
            result.append({'device_id': device['device_id'], 'name': device['name'],
                'last_sync_at': value.get('at'), 'result': value.get('result')})
    return {'devices': sorted(result, key=lambda device: device['device_id'])}
