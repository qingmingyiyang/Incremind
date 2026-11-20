import json
from threading import RLock

import pytest

from backend.memory_app.kernel.ai_runtime import RecallFirstLocalPlanner
from backend.memory_app.kernel.memory_turn import _OUTPUT
from backend.memory_app.kernel.turn_requests import freeze_turn_request
from backend.memory_app.processing_lease import ProcessingLease
from backend.memory_app.transaction_records import TransactionRecords
from backend.memory_app.v2.memory_turn import MemoryTurn
from backend.memory_app.v2.policies import get
from backend.memory_app.v2.search import _native_search_snapshot, _search_facts, task_search_facts
from backend.memory_app.v2.shared_search_input import validate_search_input_value
from backend.memory_app.v2.task_drafts import TaskDrafts
from backend.memory_app.v2.task_search_admission import KIND, TaskSearchAdmission, read_task_search_parent
from backend.memory_app.v2.task_web_evidence import (
    INPUT, PUBLICATION, REFERENCE, _binding, _ordinal, _write_publication, append_links, read_published,
)
from backend.memory_app.workspace_items import WorkspaceItems
from backend.recognition import RecognitionConflict
from core.ai_kernel.agent_store import SQLiteAgentStore
from core.ai_kernel.product_admission import MANIFEST_KIND, ProductAdmissionItem, seal_admission
from core.ai_kernel.registry import ScopedCapabilityRegistry
from core.ai_kernel.runtime import SynchronousAIRuntime
from core.document_engine import SQLiteDocumentRepository
from core.storage_provider import SQLiteStructuredRecordStore


@pytest.mark.parametrize('settled', (False, True))
def test_native_task_search_history_requires_settled_receipt(tmp_path, settled):
    records, store, runtime, request, admission = _accepted_task(tmp_path)
    child = freeze_turn_request('web.search', turn_id='search-1', session_id='aux-search-1',
        operation_id='op-search-1', idempotency_key='search-1', project_id=request['scope']['project_id'],
        created_at='2026-11-14T00:00:00Z', text=admission.question, capabilities=[],
        privacy={'mode': 'remote_allowed', 'allow_remote': True, 'pii': 'possible',
                 'consent_refs': ['crp://personal-model-settings/search'], 'retention': 'session'})
    child_id = child['turn_id']
    identity = {'kind': 'web.search', 'project': child['scope']['project_id'], 'key': admission.key, 'purpose': 'search'}
    with records.begin() as tx:
        tx.put('v2_memory_turn_keys', child_id, {'identity': identity, 'request': child}, expected_revision=0)
        tx.commit()
    runtime.accept_turn(child)
    runtime._append(child_id, 'model.requested', 'running', 'planner step requested',
                    step_id='step-search', model_request_id='model-search', model_call_purpose='aux')
    control = runtime._begin_planner_control(child_id, step_id='step-search', model_request_id='model-search',
                                             purpose='aux', timeout_ms=30000)
    store.get_or_create_immutable_payload(child_id, KIND, admission.fact)
    route = {'provider': 'brave', 'model': 'web', 'purpose': 'search'}
    route_ref = store.get_or_create_immutable_payload(child_id, 'memory-model-route-v1', route)
    policy = get('search', version=child['policy_versions']['search'])
    wire_ref = store.get_or_create_immutable_payload(child_id, 'shared-search-wire-input-v1',
        {'schema_version': 1, 'turn_id': child_id, 'question': admission.question,
         'policy_version': child['policy_versions']['search'], 'parameters': policy.parameters(),
         'messages': policy.messages(admission.question), 'route_ref': route_ref})
    store.get_or_create_immutable_payload(child_id, 'shared-search-wire-binding-v1',
        {'schema_version': 1, 'turn_id': child_id, 'model_request_id': control.model_request_id,
         'input_ref': wire_ref, 'route_ref': route_ref})
    control.model_call_routed(snapshot_ref=route_ref, snapshot_revision='1' * 64,
        prompt_cache_scope_identity='2' * 64, provider='brave', model='web', execution_location='local_loopback',
        purpose='aux')
    control.model_call_started(provider='brave', model='web')
    if settled:
        attempt = control.begin_model_wire_attempt()

        def replay_ledger_action():
            assert store.get_request(child_id) == child
            attempt.succeeded(usage={}, cache_observation=None)

        attempt.invoke_wire(replay_ledger_action)
    control.model_call_completed(usage={})
    assert not runtime._record_planner_model_terminal(child_id, control, fallback_status='completed',
                                                      fallback_error_code=None)
    # 回放固定搜索片段并核对本地事务，未连接提供方。
    normalized = policy.results([
        {'title': '采用', 'url': 'https://example.org/used', 'text': '验收采用这段。'},
        {'title': '未采用', 'url': 'https://example.org/unused', 'text': '验收略过这段。'},
    ])
    payload = {'output': normalized, 'metadata': {}}
    output_ref = store.get_or_create_immutable_payload(child_id, _OUTPUT, payload)
    runtime._append_turn_terminal(child_id, 'turn.completed', 'completed', 'recorded search',
                                  payload_ref=output_ref, step_id='step-search', model_request_id='model-search')
    legacy_facts = _search_facts(records, child_id)
    assert legacy_facts['output'] == [output_ref, payload]
    assert 'search_input' not in legacy_facts
    if settled:
        facts = task_search_facts(records, child_id)
        assert facts['task_source'] == admission.fact
        assert facts['output'] == [output_ref, payload]
        assert facts['wire']['receipt_ref']
        with records.begin_read() as transaction:
            assert task_search_facts(records, child_id, reader=TransactionRecords(transaction)) == facts
        other = SQLiteStructuredRecordStore(tmp_path / 'another.sqlite3')
        with other.begin() as transaction:
            transaction.put('v2_memory_turn_keys', child_id, {'identity': identity, 'request': child}, expected_revision=0)
            transaction.commit()
        with other.begin_read() as transaction, pytest.raises(RecognitionConflict, match='route_correction_reader_changed'):
            task_search_facts(records, child_id, reader=TransactionRecords(transaction))
        _assert_selected_source_transaction(records, store, runtime, request, facts)
    else:
        with pytest.raises(RecognitionConflict, match='task_search_wire_receipt_missing'):
            task_search_facts(records, child_id)


def _assert_selected_source_transaction(records, store, runtime, request, facts):
    turn = request['turn_id']
    project = request['scope']['project_id']
    references = [store.get_or_create_immutable_payload(turn, REFERENCE + str(index), _ordinal(facts, index))
                  for index in range(2)]
    selected = references[:1]
    evidence = {'schema_version': 1, 'child': facts['request']['turn_id'], 'output_ref': facts['output'][0],
                'receipt_ref': facts['wire']['receipt_ref'], 'count': 2}
    evidence_ref = store.get_or_create_immutable_payload(turn, INPUT, evidence)
    binding = _binding(records, store, request, (evidence_ref, evidence))
    markdown = append_links('已整理', binding, selected)
    runtime._append_turn_terminal(turn, 'turn.completed', 'completed', markdown, evidence_refs=selected,
                                  step_id='step-1', model_request_id='model-1')
    items = WorkspaceItems(records, ProcessingLease(records, 'workspace_items', 'search-proof'), RLock())
    documents = SQLiteDocumentRepository(records, namespace_id='default')
    drafts = TaskDrafts(records, documents)
    for commit in (False, True):
        with records.begin() as transaction:
            delivered = drafts.create_in_uow(transaction, turn_id=turn, project=project, operation='deliver-' + turn,
                title='验收稿件', markdown=markdown, source_request=request)
            document = delivered['document_id']
            _write_publication(items, transaction, request, 'task-public', document, binding, selected)
            if commit:
                transaction.commit()
            else:
                transaction.rollback()
        if not commit:
            assert not records.list(PUBLICATION) and not records.list('workspace_items')
            assert documents.read(document) is None
    with records.begin_read() as transaction:
        entries = read_published(records, project, 'task-public', document, turn, reader=TransactionRecords(transaction))
    original, = records.list('workspace_items')
    assert entries == [{'layer': 'source', 'id': original.object_id, 'title': '来自搜索 采用',
                        'url': 'https://example.org/used', 'object_revision': 1}]
    assert original.payload['source_text'] == '验收采用这段。'
    assert documents.markdown(document, revision=1) == markdown and '/unused' not in markdown


def _accepted_task(tmp_path):
    records = SQLiteStructuredRecordStore(tmp_path / 'recognition.sqlite3')
    store = MemoryTurn.store_for(records)
    SQLiteAgentStore(store._path)
    kind = 'workbench-steer-binding-v1'
    request = freeze_turn_request('project.task', turn_id='task-1', session_id='session-1',
        operation_id='op-1', idempotency_key='task-1', project_id='project-1',
        created_at='2026-11-14T00:00:00Z', text=json.dumps({'task': 'latest policy'}),
        privacy={'mode': 'local_only', 'allow_remote': False, 'pii': 'possible',
                 'consent_refs': [], 'retention': 'session'})
    turn_id = request['turn_id']
    item = ProductAdmissionItem(kind,
        {'kind': 'session_event', 'object_id': turn_id, 'uri': store.immutable_payload_reference(turn_id, kind)},
        {'turn_id': turn_id, 'project_id': 'project-1', 'owner_user_id': 'local-user',
         'namespace_id': 'default', 'origin_kind': 'personal'}, {})
    bundle = seal_admission(request, (item,), store)
    runtime = SynchronousAIRuntime(planner=RecallFirstLocalPlanner(), registry=ScopedCapabilityRegistry(),
                                   events=store, payloads=store, state=store)
    runtime.accept_turn(request, admission_bundle=bundle)
    runtime._append(turn_id, 'model.requested', 'running', 'planner step requested',
                    step_id='step-1', model_request_id='model-1', model_call_purpose='primary')
    control = runtime._begin_planner_control(turn_id, step_id='step-1', model_request_id='model-1',
                                             purpose='primary', timeout_ms=30000)
    admission = TaskSearchAdmission(records, request, control)
    return records, store, runtime, request, admission


def test_native_task_search_parent_is_usable_after_completion_but_no_longer_live(tmp_path):
    records, store, runtime, request, admission = _accepted_task(tmp_path)
    turn_id = request['turn_id']
    fact = {'schema_version': 1, 'producer': 'task', 'parent_turn_id': turn_id,
            'question': 'latest policy', 'key': turn_id + ':task-search',
            'manifest_ref': store.immutable_payload_reference(turn_id, MANIFEST_KIND),
            'model_request_id': 'model-1', 'step_id': 'step-1'}
    validate_search_input_value(fact)
    assert admission.fact == fact
    assert admission.shared is False
    snapshot = _native_search_snapshot(records, turn_id)
    assert read_task_search_parent(snapshot, fact, live=True) == request
    with pytest.raises(RecognitionConflict, match='task_search_parent_changed'):
        read_task_search_parent(snapshot, {**fact, 'question': 'different query'}, live=True)
    with pytest.raises(RecognitionConflict, match='task_search_parent_changed'):
        read_task_search_parent(snapshot, {**fact, 'model_request_id': 'extra-model'}, live=True)
    runtime._append_turn_terminal(turn_id, 'turn.cancelled', 'cancelled', 'cancelled')
    closed = _native_search_snapshot(records, turn_id)
    assert read_task_search_parent(closed, fact) == request
    with pytest.raises(RecognitionConflict, match='task_search_parent_closed'):
        read_task_search_parent(closed, fact, live=True)
