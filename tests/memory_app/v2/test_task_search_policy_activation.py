import json

from backend.memory_app.kernel.ai_runtime import RecallFirstLocalPlanner
from backend.memory_app.kernel.policy_runtime import ProductPolicyRuntime
from backend.memory_app.kernel.turn_requests import freeze_turn_request
from backend.memory_app.v2.memory_turn import MemoryTurn
from backend.memory_app.v2.policies import get, override
from backend.memory_app.v2.policies.search import results
from core.ai_kernel.registry import ScopedCapabilityRegistry
from core.storage_provider import SQLiteStructuredRecordStore


def test_task_search_policy_is_frozen_only_for_new_requests(tmp_path):
    records = SQLiteStructuredRecordStore(tmp_path / 'records.sqlite3')
    store = MemoryTurn.store_for(records)
    runtime = ProductPolicyRuntime(planner=RecallFirstLocalPlanner(), registry=ScopedCapabilityRegistry(),
                                   events=store, payloads=store, state=store)
    for index, historical in enumerate((False, True)):
        turn = f'task-policy-{index}'
        with override(search='@2'):
            request = freeze_turn_request('project.task', turn_id=turn, session_id=f'session-{index}',
                operation_id=f'op-{index}', idempotency_key=turn, project_id='project-1',
                created_at='2026-11-14T00:00:00Z', text=json.dumps({'task': 'latest policy'}),
                privacy={'mode': 'local_only', 'allow_remote': False, 'pii': 'possible',
                         'consent_refs': [], 'retention': 'session'})
        assert request['policy_versions']['search'] == '@2'
        if historical:
            request['policy_versions'].pop('search')
        runtime.accept_turn(request)
        with override(search='@1'), runtime._policy_scope(turn):
            assert get('search') is get('search', version='@1' if historical else '@2')
        assert store.get_request(turn) == request


def test_normalization_keeps_three_distinct_bounded_web_sources():
    def row(url, *, text='policy text'):
        return {'url': url, 'title': '', 'text': text}

    candidates = [
        row('javascript:alert(1)'),
        row('https://user@example.test/ambiguous'),
        row('https://example.test/secret?value=fixture-credential'),
        row('https://example.test/oversize', text='x' * 2401),
        row('https://example.test/a'),
        row('https://example.test/a'),
        row('https://example.test/b'),
        row('https://example.test/c'),
        row('https://example.test/d'),
    ]
    actual = results(candidates, credentials=('fixture-credential',))
    assert actual == [{'url': f'https://example.test/{name}', 'title': f'来自搜索 https://example.test/{name}',
                       'text': 'policy text'} for name in 'abc']
