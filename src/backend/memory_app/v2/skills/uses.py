from datetime import datetime, timezone
import re
from uuid import NAMESPACE_URL, uuid5

from backend.recognition import RecognitionError
from ...transaction_records import TransactionRecords
from ..policies import get
from ..policies.types import StrengthInput
from ..usage import UsageService
from .preferences import preferences
from .use_history import UseHistory, event_time

COLLECTION = 'v2_agent_skill_uses'


def validated_uses(values):
    if not isinstance(values, list) or len(values) > 1000:
        raise ValueError('invalid_skill_use')
    result = []
    for value in values:
        if (not isinstance(value, dict) or set(value) != {'name', 'time', 'target'}
                or not isinstance(value['name'], str) or len(value['name']) > 64
                or re.fullmatch(r'[a-z0-9]+(?:-[a-z0-9]+)*', value['name']) is None
                or not isinstance(value['target'], str) or value['target'] not in {'codex', 'claude'}):
            raise ValueError('invalid_skill_use')
        at = event_time(value['time'])
        if at > datetime.now(timezone.utc):
            raise ValueError('invalid_skill_use')
        result.append({**value, 'time': at.isoformat()})
    return result


class AgentSkillUses:
    def __init__(self, publications):
        self.publications = publications
        self.records = publications.records

    def process(self, tx, device, values):
        uses = validated_uses(values)
        result = {'uses_received': len(uses), 'uses_recorded': 0, 'uses_duplicates': 0, 'uses_unknown': 0}
        if uses and not preferences(tx)['usage_enabled']:
            raise ValueError('skill_usage_disabled')
        if not uses:
            return result
        history = UseHistory(tx)
        seen = {(row.payload['target'], row.payload['name']): row.payload for row in tx.list('v2_skill_sync_states')
            if row.payload.get('kind') in {'manifest', 'report'} and row.payload.get('owner_id') == 'local-user'
            and row.payload.get('device_id') == device}
        for use in uses:
            interval = history.resolve(use)
            state = seen.get((use['target'], use['name']))
            binding = {'export_id': interval['export_id'], 'revision': interval['revision']} if interval else None
            if (interval is None or state is None
                    or binding not in state.get('seen_publications', [])):
                result['uses_unknown'] += 1
                continue
            identity = 'agent-use-' + uuid5(NAMESPACE_URL, '/'.join((use['name'], use['time'], use['target']))).hex
            current = tx.read(COLLECTION, identity)
            if current is not None:
                if dict(current.payload) != use or current.revision != 1:
                    raise ValueError('skill_use_binding_invalid')
                result['uses_duplicates'] += 1
                continue
            tx.put(COLLECTION, identity, use, expected_revision=0)
            self._enhance(tx, interval, use)
            result['uses_recorded'] += 1
        return result

    def _enhance(self, tx, interval, use):
        # 导入技能没有认识来源，使用事实保留，但不建立或增强认识。
        if interval.get('source_type') == 'import':
            return
        project = interval['project_id']
        for source in interval['sources']:
            row = tx.read('recognitions', source['id'])
            if row is None or row.revision != source['revision']:
                continue
            from ..insights import insight_view
            from backend.recognition import WorkScope
            view = insight_view(tx, WorkScope('local-user', project), source['id'],
                service=self.publications.service, source_owner=self.records)
            if view is None:
                continue
            try:
                self.publications._current_sources(tx, project, [source], view['scene'], published=True,
                    scope_version=interval['policy_versions']['scope'],
                    export_version=interval['policy_versions']['skill_export'])
            except RecognitionError:
                continue
            except ValueError as error:
                if str(error) not in {'skill_source_unavailable', 'skill_source_private'}:
                    raise
                continue
            now = datetime.now(timezone.utc)
            previous = tx.read('v2_usage_insight', source['id'])
            baseline = previous.payload if previous else {'count': 1, 'agent_count': 0}
            agent_count = baseline.get('agent_count', 0)
            # 迟到的事实按真实发生时间衰减，不把认识最近使用时间倒退到过去。
            weight = get('strength')(StrengthInput(baseline['count'] - agent_count, project,
                1.0, event_time(use['time']), now, agent_count=agent_count)).score

            def recorded(reader, canonical, target, at):
                current = reader.read('v2_usage_insight', target.object_id)
                reader.put('v2_usage_insight', target.object_id,
                    {**current.payload, 'agent_count': current.payload.get('agent_count', 0) + 1},
                    expected_revision=current.revision)

            UsageService(TransactionRecords(tx), source_owner=self.records, now=lambda: now).record_usage(
                'insight', source['id'], project, weight, event_kind='use', on_recorded=recorded)
