import asyncio
import json
import logging
import os
from pathlib import Path
from shutil import copyfile
import sys
from time import monotonic
from uuid import uuid4

import pytest


def test_failure_diagnostic_preserves_type_without_exception_path(tmp_path, caplog):
    from backend.shared.runtime_logging import log_task_failure
    private_path = tmp_path / '不进入日志的样例正文'
    with caplog.at_level(logging.ERROR):
        try:
            private_path.read_text(encoding='utf-8')
        except FileNotFoundError as error:
            log_task_failure(error, stage='projection')
    record, = [item for item in caplog.records if item.name == 'chriptmas.turn']
    assert record.failure_exception_type == 'FileNotFoundError'
    assert record.failure_stage == 'projection'
    assert 'FileNotFoundError' in record.getMessage()
    assert str(private_path) not in record.getMessage()
    assert '不进入日志的样例正文' not in record.getMessage()
    assert record.exc_info is None


@pytest.fixture(scope='module')
def domain(tmp_path_factory):
    isolation = Path(os.environ['CHRIPTMAS_APP_ROOT']).resolve(strict=True)
    assert isolation.is_relative_to(Path(__file__).resolve().parents[3] / 'work')
    root = tmp_path_factory.mktemp('failure')
    assert root.is_relative_to(isolation)
    values = {'CHRIPTMAS_APP_ROOT': str(root), 'CHRIPTMAS_DEPLOY': 'desktop',
        'LITELLM_LOCAL_MODEL_COST_MAP': 'True', 'CHRIPTMAS_COMPANION_MODE': 'development'}
    for name in ('CODEX_HOME', 'CLAUDE_CONFIG_DIR', 'APPDATA', 'LOCALAPPDATA', 'USERPROFILE'):
        directory = root / name.lower()
        directory.mkdir()
        values[name] = str(directory)
    keys = set(values) | {'OPENAI_API_KEY', 'DEEPSEEK_API_KEY', 'ANTHROPIC_API_KEY',
                         'AZURE_OPENAI_API_KEY', 'CHRIPTMAS_MODEL_API_KEY'}
    previous = {key: os.environ.get(key) for key in keys}
    for key in keys:
        os.environ.pop(key, None)
    os.environ.update(values)
    (root / 'config').mkdir()
    copyfile(Path(__file__).resolve().parents[3] / 'config/settings.toml.example', root / 'config/settings.toml')
    attempts, active = [], [True]

    def audit(event, arguments):
        if not active[0]:
            return
        if event == 'socket.connect' and isinstance(arguments[1], tuple) and arguments[1][0] in {'127.0.0.1', '::1'}:
            return
        if event in {'socket.connect', 'subprocess.Popen'}:
            attempts.append(event)
            raise RuntimeError('task_failure_test_external_operation_forbidden')

    sys.addaudithook(audit)
    from backend.memory_app.app import create_app
    application = create_app(runtime_root=root)
    loop = asyncio.new_event_loop()
    lifetime = application.router.lifespan_context(application)
    loop.run_until_complete(lifetime.__aenter__())
    try:
        yield application, loop, attempts
    finally:
        try:
            loop.run_until_complete(lifetime.__aexit__(None, None, None))
        finally:
            loop.close()
            active[0] = False
            for key, value in previous.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value


def prepare(application):
    from backend.memory_app.v2.policies import get
    from backend.memory_app.v2.turn_frames import TurnFrames
    from backend.memory_app.v2.workbench_receipts import persist_workbench_turn
    from backend.memory_app.workspace_contracts import _now
    service = application.state.workbench_research_service
    identity, thread = 'failure-' + uuid4().hex, 'thread-' + uuid4().hex
    text = '整理自建样例的方案'
    receipt, state = service.initial(identity, 'default', text, None)
    now = _now()
    with service.records.begin() as transaction:
        persist_workbench_turn(transaction, turn_id=identity, project='default', thread_id=thread,
            cleaned=text, now=now, created_at=now, intent='do', receipt={'do': receipt}, item_id=None,
            item=None, instance=application.state.workbench_instance, run_id=None, title_prefix='',
            replace_turn=None, research_state=state)
        transaction.commit()
    public = service.records.read('v2_turns', identity)
    frames = TurnFrames(service.records, turn_id=identity, project_id='default',
        recipe=get('retry', version='@1'), schedule=False, request=state['request'],
        turn={'id': identity, **{key: public.payload[key] for key in ('thread_id', 'intent', 'user_text', 'created_at')}})
    assert frames.start()
    return service, identity, state


def test_actual_cancelled_main_closes_failed_product_stream(domain):
    application, loop, attempts = domain

    async def scenario():
        from backend.memory_app.workspace_contracts import _now
        from backend.memory_app.v2.turn_frames import STREAMS
        from core.ai_kernel import validate_turn_action
        from core.ai_kernel.product_admission import bundle_from_payload
        service, identity, state = prepare(application)
        assert service.organization.available()
        runtime = application.state.ai_runtime
        binding = bundle_from_payload(state['admission_bundle']) if state.get('admission_bundle') is not None else None
        application.state.agent_runtime_composition.coordinator.accept_and_register_main(state['request'], admission_bundle=binding)
        native_id = state['request']['turn_id']
        action = validate_turn_action({'schema_version': '1.0.0', 'action_id': 'action-' + uuid4().hex,
            'turn_id': native_id, 'type': 'cancel', 'target_event_id': None,
            'reason': 'cancel isolated accepted task', 'actor': 'user',
            'expected_sequence': len(tuple(runtime.events_after(native_id))),
            'idempotency_key': 'cancel-' + uuid4().hex, 'created_at': _now()})
        await asyncio.to_thread(application.state.ai_turn_runner.apply_action_and_wait, action)
        assert runtime.receipt_for(native_id).status == 'cancelled'
        await service.advance(identity)
        public = service.records.read('v2_turns', identity)
        assert public.payload['receipt']['do']['state'] == 'failed'
        stream = service.records.read(STREAMS, identity).payload
        assert stream['terminal'] is not None
        assert stream['events'][-1]['kind'] == 'done'
        assert stream['events'][-2] == {'sequence': stream['terminal'] - 1, 'kind': 'status', 'state': 'completed'}
        saved_stream = service.records.read(STREAMS, identity)
        saved_events = tuple(runtime.events_after(native_id))
        await service.advance(identity)
        assert service.records.read(STREAMS, identity) == saved_stream
        assert tuple(runtime.events_after(native_id)) == saved_events
        assert not attempts

    loop.run_until_complete(scenario())


def test_disabled_model_revision_change_preserves_legal_partial(domain, caplog):
    application, loop, attempts = domain

    async def scenario():
        from backend.memory_app.v2.task_do import TASK_EXECUTIONS
        from backend.memory_app.v2.turn_frames import STREAMS
        from core.ai_kernel.product_admission import bundle_from_payload
        service, identity, state = prepare(application)
        assert service.organization.available()
        binding = bundle_from_payload(state['admission_bundle']) if state.get('admission_bundle') is not None else None
        service.organization.start(state['request'], agent_turn_mode=True, admission_bundle=binding)
        runtime = application.state.ai_runtime
        deadline = monotonic() + 15
        while runtime.receipt_for(state['request']['turn_id']).status not in {'completed', 'failed'}:
            assert monotonic() < deadline
            await asyncio.sleep(.05)
        assert runtime.receipt_for(state['request']['turn_id']).status == 'completed'
        from backend.memory_app.v2.outcomes import COMPOSITION
        store = application.state.ai_turn_store
        native_id = state['request']['turn_id']
        prior_events = tuple(store.events_after(native_id))
        prior_composition = store.get_immutable_payload(native_id, COMPOSITION)
        projection = service.organization._projection()
        assert projection.turn_store is store
        observed = projection.read(native_id, 'default')
        assert observed['status'] == 'completed'
        completed = next(event for event in reversed(prior_events) if event['type'] == 'turn.completed')
        assert observed['summary'] == completed['data']['summary']
        if prior_composition is None:
            assert 'outcome' not in observed
        else:
            assert observed['outcome'] == prior_composition
        assert tuple(store.events_after(native_id)) == prior_events
        assert store.get_immutable_payload(native_id, COMPOSITION) == prior_composition
        (application.state.recognition_runtime_root / 'projection-evidence.json').write_text(
            json.dumps({'native_status': observed['status'], 'has_immutable_composition': prior_composition is not None,
                'original_store_unchanged': True, 'events_unchanged': True}), encoding='utf-8')
        models = application.state.recognition_models
        generation = models.public()['generation']
        assert generation['enabled'] is False
        models.update('generation', {'expected_revision': generation['revision'], 'enabled': False, 'allow_remote': False})
        with caplog.at_level(logging.ERROR):
            await service.advance(identity)
        public = service.records.read('v2_turns', identity)
        assert public.payload['receipt']['do']['state'] == 'partial'
        assert service.records.read(TASK_EXECUTIONS, identity).payload['failures'] == 0
        assert service.records.read(STREAMS, identity).payload['terminal'] is not None
        failures = [item for item in caplog.records if getattr(item, 'failure_stage', None) == 'projection']
        assert failures == []
        assert not attempts

    loop.run_until_complete(scenario())


def test_completed_main_delivery_conflict_is_terminal_without_overwriting_draft(domain, caplog):
    application, loop, attempts = domain

    async def scenario():
        from backend.memory_app.v2.task_do import TASK_EXECUTIONS
        from backend.memory_app.v2.turn_frames import STREAMS
        from core.ai_kernel.product_admission import bundle_from_payload
        service, identity, state = prepare(application)
        assert service.organization.available()
        binding = bundle_from_payload(state['admission_bundle']) if state.get('admission_bundle') is not None else None
        service.organization.start(state['request'], agent_turn_mode=True, admission_bundle=binding)
        runtime = application.state.ai_runtime
        native_id = state['request']['turn_id']
        deadline = monotonic() + 15
        while runtime.receipt_for(native_id).status not in {'completed', 'failed'}:
            assert monotonic() < deadline
            await asyncio.sleep(.05)
        assert runtime.receipt_for(native_id).status == 'completed'
        operation = 'deliver-' + native_id
        public = service.records.read('v2_turns', identity)
        prior = service.drafts.create(turn_id=native_id, project='default', operation=operation,
            title=public.payload['receipt']['do']['title'], markdown='已存在的样例稿。',
            source_request=runtime._state.get_request(native_id))
        saved = service.drafts.get_operation(operation)
        with caplog.at_level(logging.ERROR):
            await service.advance(identity)
        assert runtime.receipt_for(native_id).status == 'completed'
        current = service.records.read('v2_turns', identity)
        assert current.payload['receipt']['do']['state'] == 'failed'
        assert service.records.read(TASK_EXECUTIONS, identity).payload['failures'] == 1
        assert service.records.read(STREAMS, identity).payload['terminal'] is not None
        assert service.drafts.get_operation(operation) == saved
        assert service.drafts.documents.markdown(prior['document_id']) == '已存在的样例稿。'
        failures = [item for item in caplog.records if getattr(item, 'failure_stage', None) == 'projection']
        assert failures and failures[-1].failure_exception_type == 'ValueError'
        assert failures[-1].failure_reason == 'task_draft_operation_changed'
        assert all(item.exc_info is None for item in failures)
        assert not attempts

    loop.run_until_complete(scenario())
