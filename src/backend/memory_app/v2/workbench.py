"""Durable workbench turns orchestrating the existing intake domains."""
from core.storage_provider.connection_scope import with_connection_scope
import asyncio
from dataclasses import dataclass, replace
import logging
from contextlib import ExitStack, contextmanager, nullcontext
from contextvars import ContextVar
from functools import partial
from time import monotonic
from typing import Any
from uuid import uuid4

from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from starlette.concurrency import run_in_threadpool
from starlette.responses import JSONResponse

from backend.recognition import WorkScope, RecognitionError, RecognitionConflict
from core.storage_provider.observability import current_observation, stage
from .turn_timings import turn_timing
from .audio_positions import AudioPositions
from backend.shared.runtime_logging import bind_turn_id
from backend.shared.llm.model_transport import ModelInterrupted
from .share_capture import install_share_capture
from ..workspace_contracts import _now, _project, _text, SharedProjectError
from ..model_config import ModelConfigurationError
from ..model_billing_errors import model_billing_code, model_billing_status
from .auto_confirm import RememberPipeline
from .do import DoPipeline, read_task as read_task
from .task_do import TaskDo, TASK_EXECUTIONS
from .task_drafts import TaskDrafts
from .intent import parse_scope_tag, route_intent
from .policies import PINNED_VERSIONS, get, override, version
from .policies.pipelines import versions_for_turn
from .policies.types import PlaceInput
from .privacy import is_private_project, egress_allowed
from .turn_execution import TurnExecutionService
from .usage import record_answer_usage
from .followup import read_history, condense, validate_history, sum_usage
from .multi_query import expand_plan, expand_gap_plan
from .bookshelf import consult_bookshelf, relearn_cited
from .outcome_corrections import record_redo
from ..transaction_records import TransactionRecords
from core.document_engine import SQLiteDocumentRepository
from core.storage_provider import SQLiteUnitOfWorkConflict
from .workbench_transport import WorkbenchRequests
from .workbench_stream import WorkbenchReadModels, read_turn_stream as _read_turn_stream, scoped as read_scoped
from .route import RouteService
from .multipart import RoutedTurnPipeline
from .attachments import OriginalReadiness

from .workbench_receipts import (
    WorkbenchReceipts,
    ITEM_STATES as ITEM_STATES,
    _ASK_LAYERS as _ASK_LAYERS,
    _ERRORS as _ERRORS,
    _ask_receipt,
    _safe_error as _safe_error,
    persist_workbench_turn,
    has_receipt_sources as has_receipt_sources,
    _shared_stopped_ask as _shared_stopped_ask,
)


_LOGGER = logging.getLogger(__name__)


def _quick_outcome(records, body, *, project, tag, text, accepted_at, acceptance):
    thread_id = body.get('thread_id')
    if (not isinstance(thread_id, str) or not thread_id or tag is not None
            or body.get('intent') not in (None, 'auto') or body.get('executor', 'builtin') != 'builtin'
            or {'continue_from', 'item_id', 'item_ids', 'context_ids'} & body.keys()
            or get('route', version=PINNED_VERSIONS['route_requires_model']['version']).requires_model_routing(text)):
        return None
    policy = get('steer', version=PINNED_VERSIONS['steer_ask']['version'])
    if policy(text)['category'] not in {'correction', 'addition'}:
        return None
    previous_id = acceptance.get('previous_id') if acceptance else None
    if previous_id is not None:
        previous = records.read('v2_turns', previous_id)
    else:
        # 旧线程没有消息顺序记录时，沿用已保存的公开轮次顺序。
        previous = max((row for row in records.list_matching('v2_turns', project_id=project, thread_id=thread_id)
                        if row.payload.get('parent_turn_id') is None),
                       key=lambda row: (row.payload['created_at'], row.object_id), default=None)
    if previous is None:
        return None
    value = previous.payload
    if (value.get('intent') != 'do' or value.get('project_id') != project or value.get('thread_id') != thread_id
            or value.get('parent_turn_id') is not None or not policy.followup(value.get('updated_at'), accepted_at)):
        return None
    receipt = value.get('receipt', {}).get('do', {})
    identity = receipt.get('document_id')
    if receipt.get('state') == 'done' and not receipt.get('executor') and isinstance(identity, str) and identity:
        return identity
    return None


@contextmanager
def stopped_answer_scope(admission):
    from .shared_auxiliary import _qualified_commit
    with ExitStack() as stack:
        try:
            qualification = stack.enter_context(_qualified_commit(admission))
        except (RecognitionConflict, SharedProjectError):
            qualification = None
        yield qualification


def shared_stop_receipt(query, paused, original, tx, qualification, *, prior=''):
    partial = prior
    if qualification is not None and original['partial']:
        try:
            _restored_answer_plan(query, paused)
            query.project_constraint_input.validate_public_answer(paused.object_id, reader=tx)
        except (ValueError, KeyError):
            pass
        else:
            partial = original['partial']
    return _shared_stopped_ask(original, partial=partial)


def entry_versions():
    return {**versions_for_turn('memory.organize'), **versions_for_turn('project.answer')}


@dataclass(frozen=True)
class WorkbenchPipeline:
    application: Any
    records: Any
    workspace: Any
    documents: Any
    research: Any
    instance: Any
    accepted_clock: Any
    accepted_message: Any
    project_for_tag: Any
    scoped: Any
    original_readiness: Any
    shared_remember: Any
    reminders: Any
    executions: Any
    validate_public_task: Any
    record_shared_answer_usage: Any
    complete_route_example: Any
    start: Any
    start_research: Any
    running: Any
    remember: Any
    do_pipeline: Any
    view: Any

    def incoming_query(self, project, *, scope_kind='personal'):
        application, workspace = self.application, self.workspace
        factory = getattr(application.state, 'shared_query_factory', None)
        if factory is None:
            if scope_kind == 'shared':
                raise HTTPException(409, 'shared_scope_unavailable')
            return workspace.query
        try:
            return factory.incoming_query(application, project, scope_kind=scope_kind)
        except SharedProjectError as error:
            raise HTTPException(error.status, str(error)) from None

    def record_stop(self, turn_id, project, generation):
        application, = (self.application,)
        signal = application.state.memory_signals
        prepared = signal.prepare({'project_id': project, 'kind': 'stop',
            'client_id': 'stop-' + turn_id + '-' + str(generation), 'turn_id': turn_id}, server=True)
        signal.safe_record(prepared)

    def shared_stop_proof(self, query, result, turn_id):
        application, = (self.application,)
        if query.origin_admission is None or result['receipt']['ask'].get('interruption') != 'stopped':
            return None
        from .turn_logical_scope import TurnLogicalScope
        runtime = application.state.ai_runtime
        paused = query.answer_turns.paused(turn_id)
        native = application.state.ai_turn_store.get_request(turn_id)
        if (paused is None or paused.payload['result'] != result or native is None
                or runtime.product_stops.state(turn_id) != 'stopped'
                or TurnLogicalScope(application).request(native) != 'shared'):
            raise RecognitionConflict('answer_stop_product_binding_changed')
        return paused

    async def prepare_ask(self, body, *, project, cleaned, instruction, scene, thread_id, turn_id,
                          on_started, on_delta, part_context, parent_turn_id, on_frame, situation,
                          tag, forced_project, accepted_at):
        incoming_query, workspace, records, application, documents, shared_stop_proof = (
            self.incoming_query, self.workspace, self.records, self.application, self.documents, self.shared_stop_proof)
        answer_query = incoming_query(project, scope_kind=body.get('scope_kind', 'personal'))
        answer_workspace = replace(workspace, query=answer_query)
        cleaned = _text(cleaned, "text")
        question = _text(instruction or cleaned, 'text')
        if len(question) > 1000:
            raise HTTPException(400, "question_too_long")
        from .elsewhere import selected_version
        elsewhere_version = selected_version()
        from ..workbench_identity_binding import capture_identity
        workbench_identity = capture_identity(application,records,documents,project=project,scene=scene,
            thread_id=thread_id,turn_id=turn_id,parent_turn_id=parent_turn_id)
        origin = answer_query.origin_admission
        answered = await answer_query.answer_turns.run(turn_id=turn_id, project=project, question=question,
            situation=situation, part_context=part_context,workbench_identity=workbench_identity,
            **({'admission_prepare': origin.prepare, 'privacy_prepare': answer_query.freeze_answer_privacy}
               if origin is not None else {}),
            operation=lambda: _answer_workbench(answer_workspace, records, project, question, scene,
                thread_id, turn_id, on_started, on_delta, part_context=part_context,
                parent_turn_id=parent_turn_id, on_frame=on_frame, situation=situation,
                tagged=tag is not None or forced_project is not None, elsewhere_version=elsewhere_version,
                message_accepted_at=accepted_at, public_text=cleaned))
        receipt, chosen = answered["receipt"], answered["chosen"]
        stopped_generation = (application.state.ai_runtime.product_stops.current(turn_id).payload['generation']
            if receipt['ask'].get('interruption') == 'stopped' else None)
        stopped_shared_answer = shared_stop_proof(answer_query, answered, turn_id)
        from ..kernel.receipt_projection import question_receipt
        receipt = {"ask": question_receipt(workspace.query.answer_turns.root, turn_id,
                                           project, receipt["ask"], records=records)}
        item_id = None
        return answer_query, cleaned, receipt, chosen, stopped_generation, stopped_shared_answer, item_id

    async def save_answer_outcome(self, turn_id: str, body: dict):
        documents, records, application, workspace = (
            self.documents, self.records, self.application, self.workspace)
        if set(body) != {'project_id'}:
            raise HTTPException(400, 'invalid_outcome_save_fields')
        project, identity = _project(body['project_id']), _project(turn_id)

        def save():
            from .outcomes import ANSWER_OUTCOMES, save_answer_outcome_in_uow
            freshness = getattr(workspace.query, 'outcome_freshness', None)
            native = application.state.ai_turn_store.get_request(identity) if freshness is not None else None
            sources = freshness.source_scope(request=native) if freshness is not None else nullcontext()
            with sources, records.begin() as tx:
                public = tx.read('v2_turns', identity)
                if public is None or public.payload.get('project_id') != project:
                    raise HTTPException(404, 'workbench_not_found')
                already_saved = tx.read(ANSWER_OUTCOMES, identity) is not None
                result = save_answer_outcome_in_uow(tx, documents, TaskDrafts(records, documents),
                    project=project, turn_id=identity, now=_now())
                freshness = getattr(workspace.query, 'outcome_freshness', None)
                if freshness is not None and not already_saved:
                    from ..answer_proof import completed_answer_evidence
                    evidence = completed_answer_evidence(tx, WorkScope('local-user', project), identity)
                    native = application.state.ai_turn_store.get_request(identity)
                    freshness.capture_actual_outcome_inputs(tx, project=project,
                        document_id=result['document_id'], public_turn_id=identity, native_request=native,
                        evidence_refs=evidence['cited_refs'],
                        basis_refs=freshness.completion_basis_refs(native, reader=TransactionRecords(tx)))
                    freshness.rebuild_fresh_in_uow(tx, project=project, document_id=result['document_id'])
                tx.commit()
                return result
        try:
            return await run_in_threadpool(with_connection_scope(save))
        except (RecognitionConflict, SQLiteUnitOfWorkConflict):
            raise HTTPException(409, 'saved_answer_unavailable') from None

    async def continue_answer(self, turn_id: str, body: dict, request: Request):
        (scoped, view, workspace, records, shared_stop_proof,
         executions, application, record_shared_answer_usage) = (
            self.scoped, self.view, self.workspace, self.records,
            self.shared_stop_proof, self.executions, self.application, self.record_shared_answer_usage)
        if set(body) != {'project_id'}:
            raise HTTPException(400, 'invalid_turn_fields')
        project = _project(body['project_id'])
        turn = scoped('v2_turns', _project(turn_id), project)
        key = request.headers.get('idempotency-key')
        from .turn_execution import _REQUEST_KEY
        if not isinstance(key, str) or not _REQUEST_KEY.fullmatch(key):
            raise HTTPException(400, 'invalid_idempotency_key')
        if turn.payload.get('intent') == 'do':
            return await self.do_pipeline.continue_request(turn_id, project, key, turn, view=view)
        if turn.payload.get('intent') != 'ask':
            raise HTTPException(409, 'turn_interrupted')
        if view(turn)['receipt']['ask'].get('error'):
            raise HTTPException(409, 'turn_interrupted')
        service = workspace.query.answer_turns
        try:
            original = service.store_request(turn_id)
            if original is None:
                raise RecognitionConflict('answer_continuation_native_unavailable')
            continuation_query = workspace.query._query_for_native_request(original)
        except ValueError:
            raise HTTPException(409, 'source_changed_retry') from None
        continuation_workspace = replace(workspace, query=continuation_query)
        def validate_current(row):
            from ..kernel.answer_continuations import plan_binding
            if 'parameters' in plan_binding(continuation_query, row):
                continuation_query.validate_answer_request(continuation_query.models, service.store_request(turn_id))
            else:
                _restored_answer_plan(continuation_query, row)
        async def operation(row, invocation):
            from ..kernel.answer_continuations import plan_binding, decode
            binding = plan_binding(continuation_query, row)
            if 'parameters' in binding:
                return await _answer_workbench(continuation_workspace, records, on_started=None, on_delta=None,
                    **decode(binding['parameters']))
            return await _continue_answer_workbench(continuation_query, records, turn, row, invocation, items=workspace.items)
        try:
            result = await service.continue_on_request(identity=turn_id, project=project, key=key,
                operation=operation, validate_current=validate_current)
        except ValueError as failure:
            billing = model_billing_code(failure, ModelConfigurationError)
            if billing is not None:
                raise HTTPException(model_billing_status(billing), billing) from None
            raise HTTPException(409, 'source_changed_retry') from None
        from ..kernel.receipt_projection import question_receipt
        receipt = {'ask': question_receipt(service.root, turn_id, project, result['receipt']['ask'], records=records)}
        stopped_shared_answer = shared_stop_proof(continuation_query, result, turn_id)
        if 'interruption' not in turn.payload.get('receipt', {}).get('ask', {}):
            # 只允许服务已经保存的继续动作回放，不重复累计引用使用。
            if receipt != turn.payload.get('receipt'):
                raise HTTPException(409, 'turn_interrupted')
            return view(turn)
        from .shared_auxiliary import _qualified_commit
        source_scope = (_qualified_commit(continuation_query.origin_admission)
            if continuation_query.origin_admission is not None else nullcontext(None))
        if stopped_shared_answer is not None:
            source_scope = stopped_answer_scope(continuation_query.origin_admission)
        with source_scope as qualification, records.begin() as tx:
            current = scoped('v2_turns', turn_id, project, read=tx.read)
            if current != turn:
                raise HTTPException(409, 'turn_in_progress')
            constraint_input = getattr(continuation_query, 'project_constraint_input', None)
            if stopped_shared_answer is not None:
                receipt['ask'] = shared_stop_receipt(continuation_query, stopped_shared_answer, receipt['ask'],
                    tx, qualification, prior=current.payload['receipt']['ask'].get('partial', ''))
            elif constraint_input is not None:
                constraint_input.validate_public_answer(turn_id, reader=tx)
            row = tx.put('v2_turns', turn_id, {**current.payload, 'receipt': receipt, 'updated_at': _now()},
                expected_revision=current.revision)
            executions.complete(tx, None, {'thread_id': row.payload['thread_id'],
                'turn': {'id': row.object_id, **row.payload}})
            if qualification is not None:
                qualification._actor_reader(TransactionRecords(tx))
            tx.commit()
        learning = getattr(application.state, 'product_steer_learning', None)
        if learning is not None:
            learning.observe_public(row.payload.get('parent_turn_id') or turn_id)
        if 'interruption' not in receipt['ask']:
            if continuation_query.origin_admission is not None:
                record_shared_answer_usage(continuation_query, result['chosen'], receipt['ask']['citations'], turn_id=turn_id)
            else:
                record_answer_usage(records, result['chosen'], receipt['ask']['citations'], project,
                    turn_id=turn_id, thread_id=row.payload['thread_id'])
                relearn_cited(records, result['chosen'], receipt['ask']['citations'])
        return view(row)


    @with_connection_scope
    async def execute_one(self, body, *, request_key=None, on_started=None, on_delta=None, on_frame=None, replace_turn=None, title_prefix="", division_override=None, redo_from=None, outcome_selection=None, **part_options):
        records, execute_one_measured = self.records, self.execute_one_measured
        context = (nullcontext() if current_observation() is not None
                   else turn_timing(records, "workbench"))
        with override(**versions_for_turn('memory.organize')), context:
            return await execute_one_measured(body, request_key=request_key, on_started=on_started,
                on_delta=on_delta, on_frame=on_frame, replace_turn=replace_turn, title_prefix=title_prefix,
                division_override=division_override, redo_from=redo_from, outcome_selection=outcome_selection, **part_options)

    async def execute_one_measured(self, body, *, request_key=None, on_started=None, on_delta=None, on_frame=None, replace_turn=None, title_prefix="", division_override=None,
                                   redo_from=None, outcome_selection=None,
                                   forced_turn_id=None, parent_turn_id=None, forced_scene=None,
                                   instruction=None, situation=None, dependency_turns=(), forced_project=None, route_meta=None, prepared_reminder=None,
                                   data_operation=None, forced_thread_id=None, remember_stage_created=None, message_origin='user',
                                   shared_redo=None):
        (workspace, accepted_clock, accepted_message, project_for_tag, records, incoming_query,
         scoped, original_readiness, running, shared_remember, research, reminders, instance,
         documents, application, executions, validate_public_task, start, record_shared_answer_usage,
         complete_route_example, record_stop, start_research) = (
            self.workspace, self.accepted_clock, self.accepted_message, self.project_for_tag,
            self.records, self.incoming_query, self.scoped, self.original_readiness, self.running,
            self.shared_remember, self.research, self.reminders, self.instance, self.documents,
            self.application, self.executions, self.validate_public_task, self.start,
            self.record_shared_answer_usage, self.complete_route_example, self.record_stop, self.start_research)
        answer_query = workspace.query
        accepted_at = accepted_clock.get() or _now()
        acceptance = accepted_message.get() if parent_turn_id is None and replace_turn is None and message_origin != 'favorites_expansion' else None
        if set(body).difference({"project_id", "scope_kind", "thread_id", "text", "item_id", "item_ids", "intent", "continue_from", "executor", "context_ids"}):
            raise HTTPException(400, "invalid_turn_fields")
        text = body.get("text", "")
        if not isinstance(text, str) or len(text) > 60000:
            raise HTTPException(400, "invalid_text")
        tag, scene, cleaned = parse_scope_tag(text)
        if parent_turn_id or redo_from is not None:
            if tag is not None and (project_for_tag(tag) != body.get('project_id') or scene != forced_scene):
                raise HTTPException(400, 'invalid_part_scope')
            scene = forced_scene
        if outcome_selection is not None:
            scene = outcome_selection['scene']
        intent = body['intent'] if 'intent' in body else get('route')(route_intent, text, bool(body.get('item_id')))
        if not isinstance(intent, str):
            raise HTTPException(400, "invalid_intent")
        executor = body.get('executor', 'builtin')
        if not isinstance(executor, str) or executor not in {'builtin', 'claude-code', 'codex', 'deepseek-harness'}:
            raise HTTPException(400, 'invalid_executor')
        if executor != 'builtin' and (intent != 'do' or body.get('intent') != 'do'
                or body.get('item_id') is not None or body.get('continue_from') is not None
                or division_override is not None or parent_turn_id is not None):
            raise HTTPException(400, 'invalid_executor_request')
        if intent not in {"remember", "inspiration", "ask", "do"}:
            raise HTTPException(400, "invalid_intent")
        if 'continue_from' in body and intent != 'do':
            raise HTTPException(400, 'invalid_continue_from')
        current_project = _project(body.get("project_id", "default"))
        thread_id = body.get("thread_id")
        reserved_thread = acceptance is not None and thread_id is None
        if acceptance is not None:
            if thread_id is not None and thread_id != acceptance['thread_id']:
                raise RecognitionConflict('turn_message_acceptance_binding_changed')
            thread_id = acceptance['thread_id']
        if forced_thread_id is not None and thread_id != forced_thread_id:
            raise HTTPException(409, 'route_correction_planned_scope_changed')
        if thread_id is not None:
            _project(thread_id)
        item_id = body.get('item_id') if intent == 'remember' else None
        if item_id is not None:
            _project(item_id)
        initial_rows = records.read_batch({
            'v2_projects': None if tag else (),
            'v2_threads': (thread_id,) if thread_id else (),
            'workspace_items': (item_id,) if item_id else (),
        })
        initial = {collection: {row.object_id: row for row in rows} for collection, rows in initial_rows.items()}
        def initial_read(collection, identity):
            return initial[collection].get(identity)
        project = get('place')(PlaceInput(
            project_for_tag(tag, rows=initial_rows['v2_projects']) if tag else forced_project,
            intent, current_project))
        if (acceptance is not None and tag is not None
                and project != acceptance['requested_project_id']):
            raise RecognitionConflict('turn_message_acceptance_binding_changed')
        if intent == 'do' and body.get('scope_kind') == 'shared':
            answer_query = incoming_query(project, scope_kind='shared')
        update_basis, scene = self.do_pipeline.prepare_update(body, intent=intent, executor=executor,
            parent_turn_id=parent_turn_id, division_override=division_override, redo_from=redo_from,
            answer_query=answer_query, project=project, cleaned=cleaned, scene=scene)
        placement_version = version('place')
        scope = WorkScope("local-user", project)
        if thread_id and not reserved_thread:
            scoped("v2_threads", thread_id, project, read=initial_read)
        elif thread_id is None:
            thread_id = "thread-" + uuid4().hex
        if acceptance is not None and forced_turn_id is not None and forced_turn_id != acceptance['public_id']:
            raise RecognitionConflict('turn_message_acceptance_binding_changed')
        turn_id = forced_turn_id or replace_turn or (acceptance['public_id'] if acceptance is not None else "turn-" + uuid4().hex)
        if parent_turn_id and parent_turn_id.startswith('turn-route-'):
            from ..route_correction_scopes import planned_child_scope
            planned = planned_child_scope(records, parent_turn_id, turn_id)
            if (planned is None or planned['target']['project_id'] != project
                    or planned['target']['scene'] != scene or planned['target']['thread_id'] != thread_id):
                raise HTTPException(409, 'route_correction_planned_scope_changed')
        bind_turn_id(turn_id)
        timing = current_observation()
        if timing is not None:
            timing.set_turn_id(turn_id)
            timing.operation = "task" if intent == "do" else intent
        run_id = uuid4().hex
        parent = records.read('v2_turns', parent_turn_id) if parent_turn_id else None
        if dependency_turns and parent is not None and parent.payload.get('attachment_item_ids'):
            from time import monotonic
            timeout = getattr(get('route'), 'dependency_timeout', get('route', version=PINNED_VERSIONS['route_dependency_timeout']['version']).dependency_timeout)
            deadline = monotonic() + timeout
            waits = []
            for dependency in dependency_turns:
                child = records.read('v2_turns', dependency)
                if child is not None and child.payload.get('intent') == 'remember':
                    waits.append(asyncio.create_task(original_readiness.wait(records, project,
                        child.payload['receipt']['remember']['item_id'], deadline,
                        turn_id=dependency, active=lambda dependency=dependency: dependency in running)))
            try:
                await asyncio.gather(*waits)
            finally:
                for waiter in waits:
                    if not waiter.done():
                        waiter.cancel()
                await asyncio.gather(*waits, return_exceptions=True)
        from .part_context import prepare_context
        part_context = prepare_context(records, answer_query, project, parent_turn_id, dependency_turns,
            recipient=turn_id)
        if intent == "do" and executor == 'builtin':
            await self.do_pipeline.require_available()
        research_state = None
        stopped_shared_answer = None
        candidate_hint = None
        remember_query = remember_binding = None
        if intent == 'remember':
            cleaned, item, item_id, receipt, remember_query, remember_binding = await self.remember.prepare_remember(
                body, project=project, turn_id=turn_id, scene=scene, cleaned=cleaned, acceptance=acceptance,
                parent_turn_id=parent_turn_id, replace_turn=replace_turn, prepared_reminder=prepared_reminder,
                title_prefix=title_prefix, tag=tag, request_key=request_key, route_meta=route_meta,
                initial_read=initial_read, remember_stage_created=remember_stage_created)
        elif intent == 'do':
            cleaned, initial, receipt, item_id, research_state, outcome_selection, data_operation = await self.do_pipeline.prepare_do(
                body, project=project, turn_id=turn_id, scene=scene, cleaned=cleaned, executor=executor,
                instruction=instruction, situation=situation, part_context=part_context, update_basis=update_basis,
                thread_id=thread_id, parent_turn_id=parent_turn_id, division_override=division_override,
                outcome_selection=outcome_selection, data_operation=data_operation, shared_redo=shared_redo,
                answer_query=answer_query)
        elif intent == 'ask':
            answer_query, cleaned, receipt, chosen, stopped_generation, stopped_shared_answer, item_id = await self.prepare_ask(
                body, project=project, cleaned=cleaned, instruction=instruction, scene=scene,
                thread_id=thread_id, turn_id=turn_id, on_started=on_started, on_delta=on_delta,
                part_context=part_context, parent_turn_id=parent_turn_id, on_frame=on_frame, situation=situation,
                tag=tag, forced_project=forced_project, accepted_at=accepted_at)
        else:
            cleaned, receipt, item_id, candidate, candidate_hint = self.remember.prepare_inspiration(
                scope=scope, project=project, cleaned=cleaned, scene=scene, tag=tag, placement_version=placement_version)
        now = _now()
        created_at = scoped("v2_turns", replace_turn, project).payload["created_at"] if replace_turn else now
        response = {"thread_id": thread_id, "turn": {"id": turn_id, "thread_id": thread_id,
            "intent": intent, "user_text": cleaned, "created_at": created_at, "receipt": receipt}}
        response['turn']['scope_kind'] = ('shared' if remember_binding is not None
            or intent in {'ask', 'do'} and answer_query.origin_admission is not None else 'personal')
        from .shared_auxiliary import _qualified_commit
        answer_scope = (_qualified_commit(answer_query.origin_admission)
            if intent in {'ask', 'do'} and answer_query.origin_admission is not None and not stopped_shared_answer
            else nullcontext(None))
        if stopped_shared_answer:
            answer_scope = stopped_answer_scope(answer_query.origin_admission)
        if remember_query is not None:
            answer_scope = shared_remember.qualified(remember_query)
        with stage("persist"), answer_scope as qualification, records.begin() as tx:
            if stopped_shared_answer:
                receipt['ask'] = shared_stop_receipt(answer_query, stopped_shared_answer, receipt['ask'], tx, qualification)
            elif intent == 'ask' and prepared_reminder is None:
                constraint_input = getattr(answer_query, 'project_constraint_input', None)
                if constraint_input is not None:
                    constraint_input.validate_public_answer(turn_id, reader=tx)
            if outcome_selection is not None:
                from .outcomes import validate_selection
                validate_selection(tx, project=project, scene=scene, selection=outcome_selection)
                if update_basis is not None:
                    workspace.query.outcome_freshness.validate_update_basis(project=project,
                        document_id=outcome_selection['document_id'], basis=update_basis, reader=TransactionRecords(tx))
            if redo_from is not None:
                research.validate_redo_source(tx, project, redo_from)
            if prepared_reminder is not None:
                # 提醒、Turn 与幂等完成记录同一次提交；stage 不另开写事务。
                actual = reminders.stage(tx, project_id=project, scene=scene, turn_id=turn_id,
                                         parsed=prepared_reminder)
                receipt['reminder'] = {key:actual[key] for key in
                    ('id','at','state','revision','project_id','scene','turn_id')}
            saved = persist_workbench_turn(tx, turn_id=turn_id, project=project, thread_id=thread_id,
                cleaned=cleaned, now=now, created_at=created_at, intent=intent, receipt=receipt,
                item_id=item_id, item=item if intent == 'remember' else None,
                instance=instance, run_id=run_id, title_prefix=title_prefix,
                replace_turn=replace_turn, research_state=research_state,
                parent_turn_id=parent_turn_id, route_meta=route_meta,
                track_item=prepared_reminder is None and remember_binding is None)
            if remember_binding is not None:
                shared_remember.bind_turn(tx, qualification, remember_query, saved, remember_binding)
            if redo_from is not None:
                enlisted = SQLiteDocumentRepository(TransactionRecords(tx), namespace_id=documents.namespace_id)
                record_redo(tx, enlisted, scope=scope, turn_id=redo_from['turn_id'], new_turn_id=turn_id, now=now)
            if intent == "remember" and prepared_reminder is None and remember_binding is None:
                if placement_version != '@1':
                    old_input = tx.read('v2_place_inputs', turn_id)
                    frozen_input = {'project_id': project, 'tagged': tag is not None,
                        'policy_version': placement_version}
                    if old_input is not None and dict(old_input.payload) != frozen_input:
                        raise RecognitionConflict('placement_inputs_changed')
                    if old_input is None:
                        tx.put('v2_place_inputs', turn_id, frozen_input, expected_revision=0)
            if candidate_hint is not None:
                current = tx.read('recognition_candidates', candidate.id)
                if current is None or current.revision != candidate_hint['candidate_revision']:
                    raise RecognitionConflict('placement_candidate_changed')
                tx.put('v2_place_hints_candidate', candidate.id, candidate_hint, expected_revision=0)
            learning = getattr(application.state, 'product_steer_learning', None)
            if (learning is not None and parent_turn_id is None and replace_turn is None and intent != 'ask'
                    and message_origin != 'favorites_expansion'):
                learning.record_message(tx, public_id=turn_id, project_id=project, thread_id=thread_id,
                    text=cleaned, accepted_at=accepted_at,
                    origin='outcome_update' if update_basis is not None else 'redo' if redo_from is not None else message_origin,
                    ordering_only=remember_binding is not None)
            executions.complete(tx, request_key, response)
            if intent == 'do' and answer_query.origin_admission is not None:
                validate_public_task(answer_query, tx.read(TASK_EXECUTIONS, turn_id).payload, reader=tx)
            if qualification is not None:
                qualification._actor_reader(TransactionRecords(tx))
            tx.commit()
        if remember_binding is not None:
            start(turn_id, project, item_id, run_id, shared=True)
        if learning is not None and remember_binding is None:
            learning.observe_public(parent_turn_id or turn_id)
        if intent == "remember" and prepared_reminder is None and remember_binding is None:
            start(turn_id, project, item_id, run_id)
        elif intent == 'inspiration':
            from .stats import record_activity
            record_activity(records, 'remember', project, candidate.id,
                            event_id='remember-' + candidate.id)
        elif intent == "ask" and not receipt["ask"]["no_match"] and 'interruption' not in receipt['ask']:
            if answer_query.origin_admission is not None:
                record_shared_answer_usage(answer_query, chosen, receipt['ask']['citations'], turn_id=turn_id)
            else:
                record_answer_usage(records, chosen, receipt["ask"]["citations"], project,
                    turn_id=turn_id, thread_id=thread_id)
                relearn_cited(records, chosen, receipt["ask"]["citations"], turn_id=turn_id if parent_turn_id else None)
        if remember_binding is None:
            complete_route_example(turn_id)
        if intent == 'ask' and receipt['ask'].get('interruption') == 'stopped':
            record_stop(turn_id, project, stopped_generation)
        if research_state is not None:
            start_research(turn_id)
        if title_prefix:
            response['turn']['receipt']['remember']['title'] = title_prefix + response['turn']['receipt']['remember']['title']
        return response


def install_workbench_routes(application, *, records, models, documents, service, workspace, organization=None, research_reader=None, topology_reader=None, usage_reader=None, reminders=None, experimental, instance):
    router = APIRouter(prefix="/api/v2/workbench")
    experimental.install_outcomes(router, application)
    from .placement import PlacementSuggestions
    from .overviews import ScopeOverviews
    from ..research_sources import ReadControl
    from .turn_frames import TurnFrames
    from .route_example_origins import RouteExampleOrigins
    from .route_examples import RouteExamples
    from .route_correction_routes import install_route_correction_routes
    from ..route_correction_originals import RouteOriginalBinding
    placement = PlacementSuggestions(records, documents, service, ScopeOverviews(records, documents, models))
    shared_remember = experimental.shared_remember
    tasks, running, item_locks = set(), set(), {}
    accepted_clock = ContextVar('workbench_message_accepted_at', default=None)
    accepted_message = ContextVar('workbench_message_acceptance', default=None)
    original_readiness = OriginalReadiness()
    application.state.workbench_tasks = tasks
    application.state.workbench_instance = instance
    application.state.product_task_read_control_type = ReadControl
    application.state.product_task_frame_factory = TurnFrames
    research = TaskDo(records, models, TaskDrafts(records, documents), organization, research_reader, topology_reader,
        query=workspace.query, service=service,
        execution_getter=lambda: (getattr(application.state, 'ai_runtime', None),
                                  getattr(application.state, 'ai_turn_runner', None)))
    application.state.workbench_research_service = research
    origins = RouteExampleOrigins(application)
    examples = RouteExamples(records, models, origin_for=origins)
    routes = RouteService(records, models, examples=examples)
    application.state.workbench_route_examples = examples
    application.state.workbench_route_origins = origins
    scoped = partial(read_scoped, records)

    async def execute_one(body, *, request_key=None, on_started=None, on_delta=None, on_frame=None, replace_turn=None, title_prefix="", division_override=None, redo_from=None, outcome_selection=None, **part_options):
        return await pipeline.execute_one(body, request_key=request_key, on_started=on_started,
            on_delta=on_delta, on_frame=on_frame, replace_turn=replace_turn, title_prefix=title_prefix,
            division_override=division_override, redo_from=redo_from, outcome_selection=outcome_selection, **part_options)

    async def execute_turn(body, *, request_key=None, on_started=None, on_delta=None, on_plan=None, on_frame=None,
                           acceptance=None):
        return await routed.execute_turn(body, request_key=request_key, on_started=on_started,
            on_delta=on_delta, on_plan=on_plan, on_frame=on_frame, acceptance=acceptance)

    do_pipeline = DoPipeline(application=application, records=records, research=research,
        external_research=experimental.external_research, instance=instance,
        publication_scope=experimental.publication_scope, examples=examples, research_running=set(),
        tasks=tasks, logger=_LOGGER, scoped=scoped, require_redo_query=experimental.require_redo_query,
        execute_one=execute_one, workspace=workspace, models=models, documents=documents,
        continuation_candidates=experimental.continuation_candidates, experimental=experimental,
        routes=routes, organization=organization)
    application.state.workbench_task_observer = do_pipeline.observe_task
    read_models = WorkbenchReadModels(application=application, records=records, workspace=workspace,
        models=models, documents=documents, service=service, usage_reader=usage_reader,
        running=running, instance=instance, shared_remember=shared_remember, experimental=experimental,
        reminder_view=experimental.reminder_view, observe_task=do_pipeline.observe_task, turn_stream_reader=_read_turn_stream,
        scoped=scoped, external_research=experimental.external_research, research=research,
        task_service=do_pipeline.task_service, start_research=do_pipeline.start_research)
    view, project_for_tag = read_models.view, read_models.project_for_tag
    receipts = WorkbenchReceipts(application=application, records=records,
        complete_route_example=do_pipeline.complete_route_example, project_for_tag=project_for_tag,
        scoped=scoped, shared_remember=shared_remember)
    application.state.workbench_remember_observer = lambda row: view(row)['receipt']['remember']
    remember = RememberPipeline(application=application, records=records, workspace=workspace, placement=placement,
        documents=documents, service=service, models=models, save=receipts.save, scoped=scoped,
        original_readiness=original_readiness, running=running, item_locks=item_locks,
        shared_remember=shared_remember, tasks=tasks, logger=_LOGGER, reminders=reminders,
        accepted_clock=accepted_clock, accepted_message=accepted_message, project_for_tag=project_for_tag,
        instance=instance, view=view, execute_one=execute_one)
    executions = TurnExecutionService(records, execute_turn, instance=instance, accept=receipts.accept_turn,
        replay=shared_remember.replay)
    application.state.workbench_turn_execution = executions
    pipeline = WorkbenchPipeline(application=application, records=records, workspace=workspace,
        documents=documents, research=research, instance=instance, accepted_clock=accepted_clock,
        accepted_message=accepted_message, project_for_tag=project_for_tag, scoped=scoped,
        original_readiness=original_readiness, shared_remember=shared_remember, reminders=reminders,
        executions=executions, validate_public_task=experimental.validate_public_task,
        record_shared_answer_usage=experimental.record_shared_answer_usage,
        complete_route_example=do_pipeline.complete_route_example, start=remember.start,
        start_research=do_pipeline.start_research, running=running, remember=remember,
        do_pipeline=do_pipeline, view=view)
    routed = RoutedTurnPipeline(accepted_clock=accepted_clock, accepted_message=accepted_message,
        entry_versions=entry_versions, execute_redo=do_pipeline.execute_redo, project_for_tag=project_for_tag,
        shared_remember=shared_remember, execute_one=execute_one, workspace=workspace,
        incoming_query=pipeline.incoming_query, records=records, reminders=reminders, routes=routes,
        shared_routes=experimental.shared_routes, instance=instance, executions=executions,
        application=application, complete_route_example=do_pipeline.complete_route_example,
        execute_favorites=remember.execute_favorites, quick_outcome=_quick_outcome)
    requests = WorkbenchRequests(application=application, records=records, workspace=workspace,
        project_for_tag=project_for_tag, shared_remember=shared_remember, experimental=experimental,
        shared_answer_delivery_visible=read_models.shared_answer_delivery_visible, executions=executions,
        entry_versions=entry_versions, public_task_stream=read_models.public_task_stream,
        request_memory_identity=experimental.request_memory_identity, view=view, record_stop=pipeline.record_stop,
        research=research, scoped=scoped, running=running, start=remember.start, favorites_retry_locks={},
        execute_favorites=remember.execute_favorites, instance=instance, save=receipts.save)
    @router.post("/files")
    async def upload(project_id: str = Form("default"), file: UploadFile = File(...),
                     files: list[UploadFile] | None = File(None)):
        if files:
            return await workspace.intake.add_images(project_id, [file, *files])
        return await workspace.intake.add_file(project_id, file)

    @router.get('/items/{item_id}/images')
    def list_images(item_id: str, project_id: str = 'default'):
        return read_models.list_images(item_id, project_id)

    @router.get('/items/{item_id}/images/{ordinal}')
    def download_image(item_id: str, ordinal: int, project_id: str = 'default'):
        return read_models.download_image(item_id, ordinal, project_id)

    experimental.install_commands(router, application, executions)
    install_share_capture(router, records=records, workspace=workspace, executions=executions, instance=instance, project_for_tag=project_for_tag)
    application.state.workbench_route_corrections = install_route_correction_routes(router,
        application=application, records=records, instance=instance, execute=execute_one,
        view=view, examples=examples, classify_do=do_pipeline.classify_correction_do,
        remember_binding_factory=lambda operation, index: RouteOriginalBinding(records, origins, operation, index))

    @router.post("/turns")
    async def create(request: Request):
        return await requests.create(request)

    @router.post('/turns/{turn_id}/stop')
    async def stop_turn(turn_id: str, body: dict):
        return await requests.stop_turn(turn_id, body)

    @router.post('/turns/{turn_id}/save-outcome')
    async def save_answer_outcome(turn_id: str, body: dict):
        return await pipeline.save_answer_outcome(turn_id, body)

    @router.post('/turns/{turn_id}/lexicon-action')
    async def decide_lexicon(turn_id: str, body: dict, request: Request):
        return await do_pipeline.decide_lexicon(turn_id, body, request, view=view)

    @router.post('/turns/{turn_id}/continue')
    async def continue_answer(turn_id: str, body: dict, request: Request):
        return await pipeline.continue_answer(turn_id, body, request)

    @router.get("/threads")
    def threads(project_id: str = "default", scope_kind: str | None = None):
        return read_models.threads(project_id, scope_kind)

    @router.get('/turns/{turn_id}/stream')
    async def turn_stream(turn_id: str, request: Request, project_id: str = 'default', after: str | None = None):
        return await read_models.turn_stream(turn_id, request, project_id, after)

    @router.get("/threads/{thread_id}")
    async def thread(thread_id: str, project_id: str = "default", scope_kind: str | None = None):
        return await read_models.thread(thread_id, project_id, scope_kind)

    @router.get('/turns/{turn_id}/division')
    async def division(turn_id: str, project_id: str = 'default', for_redo: bool = False):
        return await do_pipeline.division(turn_id, project_id, for_redo)

    @router.patch('/turns/{turn_id}/division')
    async def change_division(turn_id: str, request: Request):
        return await do_pipeline.change_division(turn_id, request)

    @router.delete('/turns/{turn_id}/division')
    async def delete_division(turn_id: str, request: Request):
        return await do_pipeline.delete_division(turn_id, request)

    @router.post('/turns/{turn_id}/redo')
    async def redo_division(turn_id: str, request: Request):
        return await do_pipeline.redo_division(turn_id, request, executions=executions)

    @router.get('/remember-commands/{key}')
    def shared_remember_command(key: str, project_id: str, scope_kind: str):
        if scope_kind != 'shared':
            raise HTTPException(400, 'invalid_scope_kind')
        return JSONResponse(shared_remember.discover(key, _project(project_id)), headers={'Cache-Control': 'no-store'})

    @router.post("/turns/{turn_id}/retry")
    async def retry(turn_id: str, request: Request):
        return await requests.retry(turn_id, request)

    application.include_router(router)


async def _answer_workbench(workspace, records, project, cleaned, scene, thread_id, turn_id, on_started, on_delta,
                            part_context=None, parent_turn_id=None, *, on_frame=None, situation=None, tagged=False, elsewhere_version=None,
                            message_accepted_at=None, public_text=None):
    query = workspace.query
    if query.ask_target()["execution_location"] == "remote" and is_private_project(query.records, project):
        raise HTTPException(409, "private_project_remote_blocked")
    from ..kernel.answer_continuations import save_preparation
    from ..kernel.answer_turns import ACTIVE_ANSWER
    from .turn_frames import FrameProducerOwner, TurnFrames, STREAMS
    active_request, active_store, _, _ = ACTIVE_ANSWER.get()
    original_request = active_store.get_request(active_request['turn_id'])
    runtime = query.answer_turns.application.state.ai_runtime
    steers = getattr(runtime, 'product_steers', None)
    lease = runtime._run_lease_context.get()
    if lease is None or lease.turn_id != active_request['turn_id']:
        raise ValueError('answer_frame_producer_owner_unavailable')
    query.validate_answer_request(query.models, original_request)
    from .situation_packs import attach as attach_situation_pack, observe as observe_situation
    observe_situation(query, project, scene, situation, turn_id)
    with records.begin() as tx:
        thread = tx.read('v2_threads', thread_id)
        if thread is not None and thread.payload.get('project_id') != project:
            raise HTTPException(404, 'workbench_not_found')
        if thread is None:
            now = _now()
            tx.put('v2_threads', thread_id, {'project_id': project, 'title': cleaned[:40],
                'created_at': now, 'updated_at': now}, expected_revision=0)
        learning = getattr(query.answer_turns.application.state, 'product_steer_learning', None)
        if learning is not None and parent_turn_id is None:
            message = learning.order.read(tx, turn_id)
            learning.record_message(tx, public_id=turn_id, project_id=project, thread_id=thread_id,
                text=cleaned, accepted_at=message.payload['accepted_at'] if message is not None
                    else message_accepted_at or original_request['created_at'], native_request=original_request)
        tx.commit()
    stream = records.read(STREAMS, turn_id)
    turn = stream.payload['turn'] if stream is not None else {
        'id': turn_id, 'thread_id': thread_id, 'intent': 'ask',
        'user_text': cleaned if public_text is None else public_text, 'created_at': _now()}
    def answer_frame_visible():
        return query.origin_admission is None or not runtime.product_stops.cancellation_requested(turn_id)
    def deliver_frame(sequence, event, value):
        if event in {'delta', 'reset'} and not answer_frame_visible():
            return
        if event == 'started':
            value = {**value, 'turn': {**value['turn'],
                'scope_kind': 'shared' if query.origin_admission is not None else 'personal'}}
        on_frame(sequence, event, value)
    frames = TurnFrames(records, turn_id=turn_id, project_id=project, recipe=get('retry'), turn=turn,
        request=original_request, on_frame=deliver_frame if on_frame is not None else None,
        producer_owner=lambda: FrameProducerOwner(turn_id=active_request['turn_id'], lease=lease, store=active_store),
        text_prefix='' if query.answer_turns.active[turn_id].get('continuation') is not None else None)
    stream_bound = frames.start()
    if steers is not None and steers.registered(turn_id):
        steers.bind_delivery(turn_id, frames.deliver_control)
        query.answer_turns.active[turn_id]['steer_reset'] = frames.reset_for_steer
    save_preparation(query, turn_id, {'project': project, 'cleaned': cleaned, 'scene': scene,
        'thread_id': thread_id, 'turn_id': turn_id, 'part_context': part_context, 'parent_turn_id': parent_turn_id,
        'situation': situation, 'tagged': tagged, 'elsewhere_version': elsewhere_version},
        request=active_request, store=active_store, runtime=query.answer_turns.application.state.ai_runtime)
    if on_started and (on_frame is None or not stream_bound):
        on_started({'thread_id': thread_id, 'turn': {'id': turn_id, 'intent': 'ask', 'user_text': turn['user_text'],
            'scope_kind': 'shared' if query.origin_admission is not None else 'personal'}})
    target, budget, overhead = query.ask_budget()
    history = read_history(records, project, thread_id, cleaned, budget=budget,
        prompt_overhead=overhead, excluded_turn=turn_id, query=query)
    rewritten = await condense(query, project, cleaned, history, turn_id=turn_id)
    retrieval_question = rewritten["question"] or cleaned
    agentic = getattr(get('retrieve'), 'agentic', False)
    initial_memory, initial_route = None, None
    if agentic and getattr(get('retrieve'), 'initial_memory_probe', False):
        evidence_probe = getattr(get('retrieve'), 'evidence_answer_probe', False)
        raw_probe = getattr(get('retrieve'), 'raw_evidence_probe', False)
        if evidence_probe:
            parse_question = None
        elif raw_probe:
            from .raw_answer import parse_question
        else:
            from .initial_answer import parse_question
        initial_route = {'route': 'investigate', 'reason': 'unsupported_question',
            'probe_collections': 0, 'remainder_collections': 0, 'reused_queries': 0,
            'decision_invocations': 0, 'probe_seconds': 0.0}
        if raw_probe or evidence_probe:
            initial_route.update(generation_invocations=0, generation_usage_complete=True,
                                 generation_physical_attempts=0, generation_seconds=0.0,
                                 conflict_scope='retrieved_evidence_only')
        if not evidence_probe and (history['text'] or history.get('clarification') or part_context is not None or situation is not None):
            initial_route['reason'] = 'unsupported_context'
        elif not evidence_probe and retrieval_question != cleaned:
            initial_route['reason'] = 'rewritten_question'
        elif evidence_probe or parse_question(cleaned) is not None:
            started = monotonic()
            initial_memory = await run_in_threadpool(query.collect_initial_candidates, project,
                retrieval_question, scene=scene, policy_versions=versions_for_turn('project.answer'))
            initial_route.update(reason='initial_evidence_insufficient' if raw_probe or evidence_probe else 'upper_evidence_insufficient', probe_collections=1,
                                 probe_seconds=round(monotonic() - started, 6))
    collected = (initial_memory if initial_memory is not None else
        {'candidates': [], 'excluded_sources': [], 'policy_versions': versions_for_turn('project.answer')}
        if agentic else query.collect_candidates(project, retrieval_question, scene=scene,
            **({'situation':situation} if situation is not None else {})))
    retrieval = get('retrieve', version=collected['policy_versions']['retrieve'])
    gap = getattr(retrieval, 'drilldown', False) is True and not agentic
    prepare = query.prepare_drilldown if gap else query.prepare_ask
    plan = prepare(project, cleaned, scene=scene, collected=collected,
        retrieval_question=retrieval_question, history=history["text"], situation=situation, part_context=part_context)
    if history["text"] or history.get('clarification'):
        try:
            validate_history(query, project, history, target)
        except RecognitionError:
            raise HTTPException(409, "source_changed_retry") from None
    if history["text"] or history.get('clarification'):
        plan["history_guard"] = lambda: validate_history(query, project, history, target)
    if agentic:
        from .agentic_rag import investigate
        try:
            plan, expanded, rewrite = await investigate(query, project, retrieval_question, plan,
                turn_id=turn_id, scene=scene, history=history,
                initial_memory=initial_memory, initial_route=initial_route)
            if expanded['status'] == 'failed':
                raise HTTPException(502, 'answer_generation_failed')
        except RecognitionError:
            raise HTTPException(409, 'source_changed_retry') from None
    elif gap:
        try:
            plan, expanded, rewrite = await expand_gap_plan(query, project, retrieval_question, plan, collected,
                turn_id=turn_id, scene=scene)
        except RecognitionError:
            raise HTTPException(409, 'source_changed_retry') from None
        except ModelConfigurationError as failure:
            billing = model_billing_code(failure, ModelConfigurationError)
            if billing is not None:
                raise HTTPException(model_billing_status(billing), billing) from None
            code = str(failure)
            _LOGGER.warning("ask model configuration failure: %s", 'answer_generation_failed')
            if target['execution_location'] == 'remote' and code in {
                'model_configuration_changed_before_request', 'model_egress_remote_not_consented'
            }:
                if not egress_allowed(records, query.models, project, 'generation'):
                    code = 'private_project_remote_blocked' if is_private_project(records, project) else 'remote_disabled'
                elif code == 'model_configuration_changed_before_request' or query.ask_target() != target:
                    code = 'ask_model_target_changed'
            if code in {'ask_model_target_changed', 'remote_disabled', 'private_project_remote_blocked'}:
                raise HTTPException(409, code) from None
            raise HTTPException(502, 'answer_generation_failed') from None
    else:
        plan, expanded, rewrite = await expand_plan(query, project, retrieval_question, plan, collected,
            turn_id=turn_id, scene=scene)
    try:
        if not agentic:
            await run_in_threadpool(consult_bookshelf, query, project, retrieval_question, plan, scene=scene)
    except RecognitionError:
        raise HTTPException(409, "source_changed_retry") from None
    from .search import supplement
    wordings = [retrieval_question, *rewrite['queries']] if rewrite['used'] else [retrieval_question]
    try:
        if not agentic:
            await supplement(query, plan, cleaned, wordings, key=turn_id)
    except RecognitionError:
        raise HTTPException(409, 'source_changed_retry') from None
    plan["history_count"] = len(history["turns"])
    plan["trace"][0].update(rewrite=rewrite, rewrite_status=expanded["status"],
        rewrite_receipt_ids=expanded["receipt_ids"],
        condensed_question=rewritten["question"],
        condense_receipt_ids=rewritten["receipt_ids"], condense_status=rewritten["status"], condense_usage_known=bool(rewritten["usage"]),
        history_turn_ids=[{"id": turn["id"], "revision": turn["revision"]} for turn in history["turns"]])
    if agentic:
        plan['trace'][0]['agentic'] = plan['_rag_summary']
    if initial_route is not None:
        name = ('evidence_fast_path' if getattr(get('retrieve'), 'evidence_answer_probe', False) else
                'raw_fast_path' if getattr(get('retrieve'), 'raw_evidence_probe', False) else 'initial_memory')
        plan['trace'][0][name] = dict(initial_route)
    clarifying = agentic and plan['_rag_summary'].get('status') == 'clarify'
    if not clarifying:
        attach_situation_pack(plan)
    # execute_ask releases its evidence after completion; retain only mapping metadata.
    chosen = tuple({"layer": candidate["layer"], "persona": bool(candidate.get("persona")),
        **({'inspiration': True} if candidate.get('inspiration') else {}),
        **({'situation_pack': candidate['situation_pack']} if candidate.get('situation_pack') else {}),
        "bookshelf": bool(candidate.get("bookshelf")), "bookshelf_restore": candidate.get("bookshelf_restore"),
        "temporal": bool(candidate.get("temporal")), "validity": dict(candidate.get("validity") or {}),
        "stale": bool(candidate.get("stale")),
        "project_id": candidate["scope"].project_id,
        **({'url':candidate['href']} if candidate['kind'] == 'search' else {}),
        "entry": {key: candidate["entry"].get(key) for key in ("id", "document_id", "item_id", "source_id", "revision", "item_revision")}}
        for candidate in plan["chosen"])
    plan['search_materials'] = {index: dict(candidate) for index, candidate in enumerate(plan['chosen'], 1)
                                if candidate['kind'] == 'search'}
    try:
        plan["bookshelf_guard"]()
    except RecognitionError:
        raise HTTPException(409, "source_changed_retry") from None
    has_context = bool(chosen or plan.get("profile", {}).get("text") or part_context)
    allow_elsewhere = not clarifying and (not agentic or not has_context)
    navigation_coverage = None
    if elsewhere_version is not None and allow_elsewhere:
        from core.search_and_recall.evidence_windows import query_terms
        wordings = [retrieval_question, *rewrite['queries']] if rewrite['used'] else [retrieval_question]
        navigation_coverage = get('elsewhere', version=elsewhere_version)(operation='coverage',
            coverage_questions=wordings, terms_for=query_terms,
            evidence='\n'.join(c['excerpt'] for c in plan['chosen'] if not c.get('persona') and not c.get('situation_pack')))
    if clarifying:
        has_context = False
    preview_id = query.store_ask_preview(plan) if has_context else None
    authority = None
    if parent_turn_id:
        from .part_context import freeze_answer_authority
        authority = freeze_answer_authority(plan, history, parent_turn_id, turn_id)
    if has_context:
        from ..kernel.answer_continuations import save_plan
        from ..kernel.answer_turns import ACTIVE_ANSWER
        active_request, active_store, _, _ = ACTIVE_ANSWER.get()
        save_plan(query, turn_id, plan, history, request=active_request, store=active_store,
            runtime=query.answer_turns.application.state.ai_runtime)
    def streamed(text):
        frames.delta(text)
        if on_delta is not None and (on_frame is None or not stream_bound) and answer_frame_visible():
            on_delta(text)
    interrupted = False
    discard_pending = False
    try:
        if clarifying:
            text = '\n'.join(plan['_rag_summary']['questions'])
            streamed(text)
            result = {'answer': text, 'sources': [], 'model_used': True, 'no_match': False,
                      'model_usage': {}, 'excluded_sources': plan['excluded_sources']}
        elif has_context:
            result = await query.execute_ask(preview_id, project, cleaned, True,
                on_delta=streamed if on_delta is not None else None, on_retry=frames.retry)
        else:
            result = query.public_ask_preview('', plan)
        interrupted = 'interruption' in result
        discard_pending = query.origin_admission is not None and result.get('interruption') == 'stopped'
    except ModelInterrupted as error:
        discard_pending = interrupted = query.origin_admission is not None and error.interruption == 'stopped'
        raise
    finally:
        frames.close(completed=not interrupted, discard_pending=discard_pending)
    result["model_usage"] = sum_usage(rewritten["usage"], expanded["usage"], result.get("model_usage", {}))
    if not rewritten["usage_complete"] or not expanded["usage_complete"]:
        result["model_usage"]["observed_only"] = True
    if discard_pending:
        return {'receipt': {'ask': _shared_stopped_ask(result, partial=result['partial'])}, 'chosen': []}
    from .search import persist_answer_search
    chosen, search_births = persist_answer_search(workspace.items, plan, result, chosen, query=query)
    egress = records.read("workspace_ask_receipts", preview_id) if preview_id else None
    receipt = await run_in_threadpool(with_connection_scope(_ask_receipt),
        plan, chosen, result, preview_id, egress.payload if egress else None,
        audio_positions=AudioPositions(records, workspace.intake.runtime_root))
    if plan.get('search'):
        receipt['search'] = dict(plan['search'])
        partial = result['model_usage'].get('observed_only') is True or any(
            type(plan['search']['model_usage'].get(name)) is not int
            for name in ('input_tokens', 'output_tokens'))
        result['model_usage'] = sum_usage(result['model_usage'], plan['search']['model_usage'])
        if partial:
            result['model_usage']['observed_only'] = True
        receipt['model_usage'] = result['model_usage']
    if elsewhere_version is not None and allow_elsewhere:
        from .elsewhere import suggest_elsewhere
        has_hits = any(not c.get('persona') and not c.get('situation_pack') for c in chosen)
        hint = suggest_elsewhere(query, project, cleaned, coverage=navigation_coverage,
            has_hits=has_hits, tagged=tagged,
            policy_version=elsewhere_version)
        weak = not (has_hits and (navigation_coverage or 0) >= .6)
        if hint is None and project == 'default' and not tagged and weak:
            # 日常先交付当前回答，再给出可能有资料的项目。
            from .auto_place import ask_home
            hint = await run_in_threadpool(ask_home, records, query.documents, query.models, project, cleaned, turn_id)
        if hint is not None:
            receipt['elsewhere'] = hint
    return {"receipt": {"ask": receipt}, "chosen": list(chosen),
            **({'search_originals': search_births} if search_births else {}),
            **({'multipart_authority':authority} if parent_turn_id else {})}


def _restored_answer_plan(query, row):
    from ..kernel.answer_continuations import restore_plan
    plan, guards, history = restore_plan(query, row)
    project = plan['project_id']
    if history.get('text'):
        plan['history_guard'] = lambda: validate_history(query, project, history, plan['target'])
    if 'overview_guard' in guards:
        from .overviews import validate_navigation
        values = guards['overview_guard']
        if set(values) != {'project', 'scene', 'overview'} or values['project'] != project:
            raise RecognitionError('invalid_answer_continuation_overview')
        plan['overview_guard'] = lambda values=values: validate_navigation(query, project, values['scene'], values['overview'])
    from .bookshelf import _validate
    values = guards['bookshelf_guard']
    if set(values) != {'spines', 'version', 'project', 'scene'} or values['project'] != project:
        raise RecognitionError('invalid_answer_continuation_bookshelf')
    plan['bookshelf_guard'] = lambda values=values: _validate(query, values['spines'], values['version'], project, values['scene'])
    if 'search_guard' in guards:
        from .search import validate_search_binding
        binding = guards['search_guard']
        plan['search_guard'] = lambda: validate_search_binding(query, binding, plan)
        plan['search_guard'].frozen_binding = binding
    query.validate_ask_plan(plan)
    return plan


async def _continue_answer_workbench(query, records, turn, row, invocation, *, items):
    from ..kernel.answer_turns import ACTIVE_ANSWER
    from .turn_frames import FrameProducerOwner, TurnFrames
    plan = _restored_answer_plan(query, row)
    frozen, store, _, _ = ACTIVE_ANSWER.get()
    runtime = query.answer_turns.application.state.ai_runtime
    lease = runtime._run_lease_context.get()
    if lease is None or lease.turn_id != turn.object_id:
        raise ValueError('answer_frame_producer_owner_unavailable')
    original = store.get_immutable_payload(turn.object_id, 'answer-model-input-answer')
    if original is None:
        raise RecognitionError('original_answer_input_unavailable')
    prior = row.payload['result']
    old = prior['receipt']['ask']
    preview = query.store_ask_preview(plan)
    frames = TurnFrames(records, turn_id=turn.object_id, project_id=plan['project_id'], recipe=get('retry'),
        turn={key: turn.payload[key] for key in ('thread_id', 'intent', 'user_text', 'created_at')} | {'id': turn.object_id},
        request=store.get_request(turn.object_id), text_prefix=old['partial'],
        producer_owner=lambda: FrameProducerOwner(turn_id=turn.object_id, lease=lease, store=store))
    steers = getattr(runtime, 'product_steers', None)
    if steers is not None and steers.registered(turn.object_id):
        steers.bind_delivery(turn.object_id, frames.deliver_control)
        query.answer_turns.active[turn.object_id]['steer_reset'] = frames.reset_for_steer
    frame_started = False
    def streamed(text):
        nonlocal frame_started
        if text and not frame_started:
            frame_started = True
            frames.start()
        frames.delta(text)
    interrupted = False
    discard_pending = False
    try:
        result = await query.execute_ask(preview, plan['project_id'], plan['question'], True, on_delta=streamed,
            on_retry=frames.retry,
            continuation={'invocation_key': invocation, 'messages': original[1]['messages'],
                'partial': old['partial'], 'usage': old['model_usage']})
        interrupted = 'interruption' in result
        discard_pending = query.origin_admission is not None and result.get('interruption') == 'stopped'
    except ModelInterrupted as error:
        discard_pending = interrupted = query.origin_admission is not None and error.interruption == 'stopped'
        raise
    finally:
        frames.close(completed=not interrupted, discard_pending=discard_pending)
    if discard_pending:
        return {'receipt': {'ask': _shared_stopped_ask(result, partial=result['partial'])}, 'chosen': []}
    from .search import persist_answer_search
    chosen, search_births = await run_in_threadpool(with_connection_scope(persist_answer_search),
        items, plan, result, prior['chosen'], query=query)
    egress = records.read('workspace_ask_receipts', preview)
    receipt = await run_in_threadpool(with_connection_scope(_ask_receipt),
        plan, chosen, result, preview, egress.payload,
        audio_positions=AudioPositions(records, query.models.root))
    return {'receipt': {'ask': receipt},
            'chosen': list(chosen), **({'search_originals': search_births} if search_births else {}),
            **({'multipart_authority': prior['multipart_authority']} if 'multipart_authority' in prior else {})}
