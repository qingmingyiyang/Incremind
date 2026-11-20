import asyncio
from contextlib import nullcontext
from dataclasses import dataclass
from typing import Any

from fastapi import HTTPException, Request
from starlette.concurrency import run_in_threadpool

from backend.recognition import RecognitionConflict
from backend.shared.runtime_logging import bind_turn_id
from core.storage_provider.connection_scope import create_scoped_task
from core.storage_provider.observability import current_observation, observation_scope
from ..task_status import get_task_status
from ..workspace_contracts import _json, _project, _text
from ..transaction_records import TransactionRecords
from .attachments import attachment_ids
from .policies import get, version
from .privacy import egress_allowed
from .task_do import TASK_EXECUTIONS
from .turn_timings import turn_timing


def task_receipt(status, previous=None):
    previous = previous or {}
    state = status['status']
    state = 'done' if state == 'completed' else 'waiting_approval' if state == 'waiting_approval' else 'running' if state in {'queued', 'running'} else 'failed'
    research = 'research_turn_id' in previous
    total = 4 if research else 3
    done = 3 if state == 'done' else max(previous.get('progress', {}).get('done', 0), 1 if state == 'waiting_approval' else 0)
    if research:
        done = 4 if state == 'done' else max(previous.get('progress', {}).get('done', 0), 2 if state == 'waiting_approval' else 0)
    return {**({key: previous[key] for key in ('research_turn_id', 'experts')} if research else {}), 'task_id': status['task_id'], 'title': status['title'], 'state': state,
        'progress': {'done': done, 'total': total}, 'document_id': status.get('document_id')}


def read_task(records, scope, documents, previous, *, models=None, usage_reader=None, turn_id=None, reader=None):
    from .task_display import product_task_display
    actual = records if reader is None else reader
    previous = product_task_display(actual, scope.project_id, turn_id, previous)
    if previous.get('executor'):
        from .external_progress import external_usage, validate_progress
        progress = validate_progress(previous['external_progress'], executor=previous['executor']) if previous.get('external_progress') else None
        usage = external_usage(previous['executor'], previous['usage']) if previous.get('usage') is not None else (
            progress['usage'] if progress else external_usage(previous['executor']))
        return {**previous, 'progress': {'done': None, 'total': None}, 'external_progress': progress,
            **({'external_citations_binding': {'product_id': turn_id, 'project_id': scope.project_id}}
                if turn_id and previous.get('state') == 'done' else {}),
            'external_files': previous.get('external_files', {'state': 'not_agreed', 'count': 0, 'rejected': 0}),
            'external_usage': usage, 'model_usage': previous.get('usage'), 'model_cost': None,
            'model': previous['executor']}
    if previous.get('task_id') is None:
        if previous.get('kernel_turn_id'):
            from .do_context import kernel_task_context
            from .task_web_evidence import read_published

            projected = kernel_task_context(actual, scope.project_id, previous['kernel_turn_id'])
            sources = read_published(records, scope.project_id, turn_id, previous.get('document_id'),
                previous['kernel_turn_id'], reader=reader)
            if sources:
                context = projected['context']
                context['entries'] = [*context.get('entries', []), *sources]
                next(part for part in context['parts'] if part['key'] == 'source')['count'] += len(sources)
            return {**previous, **projected}
        return previous
    status = get_task_status(actual, scope, previous['task_id'], document_namespace=documents.namespace_id)
    from .do_context import task_context
    return {**task_receipt(status, previous), **task_context(actual, scope, status, previous, models, usage_reader)}


@dataclass(frozen=True)
class DoPipeline:
    application: Any
    records: Any
    research: Any
    external_research: Any
    instance: Any
    publication_scope: Any
    examples: Any
    research_running: Any
    tasks: Any
    logger: Any
    scoped: Any
    require_redo_query: Any
    execute_one: Any
    workspace: Any
    models: Any
    documents: Any
    continuation_candidates: Any
    experimental: Any
    routes: Any
    organization: Any

    async def require_available(self):
        organization = self.organization
        available = getattr(organization, 'available', None)
        if organization is None or (callable(available) and not await run_in_threadpool(available)):
            raise HTTPException(503, "task_runtime_unavailable")

    def prepare_update(self, body, *, intent, executor, parent_turn_id, division_override,
                       redo_from, answer_query, project, cleaned, scene):
        workspace, records = self.workspace, self.records
        update_basis = None
        if 'context_ids' in body:
            if (intent != 'do' or executor != 'builtin' or body.get('intent') != 'do'
                    or not isinstance(body.get('continue_from'), str) or parent_turn_id is not None
                    or division_override is not None or redo_from is not None or attachment_ids(body)):
                raise HTTPException(400, 'invalid_outcome_update_request')
            freshness = getattr(workspace.query, 'outcome_freshness', None)
            if freshness is None:
                raise HTTPException(409, 'outcome_update_authority_unavailable')
            from .outcomes import qualified_lineages
            try:
                from .shared_auxiliary import _qualified_commit
                update_scope = (_qualified_commit(answer_query.origin_admission)
                    if answer_query.origin_admission is not None else nullcontext())
                with update_scope, records.begin() as tx:
                    update_basis = freshness.read_update_basis(project=project, document_id=body['continue_from'],
                        context_ids=body['context_ids'], reader=TransactionRecords(tx))
                    freshness.validate_update_basis(project=project, document_id=body['continue_from'],
                        basis=update_basis, reader=TransactionRecords(tx))
                    lineage = qualified_lineages(tx, project).get(body['continue_from'])
                    if lineage is None or cleaned != lineage.payload['task_text']:
                        raise HTTPException(409, 'outcome_update_request_changed')
                    scene = lineage.payload['scene']
            except RecognitionConflict as error:
                raise HTTPException(409, str(error)) from error
        return update_basis, scene

    async def prepare_do(self, body, *, project, turn_id, scene, cleaned, executor, instruction,
                         situation, part_context, update_basis, thread_id, parent_turn_id,
                         division_override, outcome_selection, data_operation, shared_redo, answer_query):
        application, records, models, documents, research, external_research, continuation_candidates = (
            self.application, self.records, self.models, self.documents, self.research,
            self.external_research, self.continuation_candidates)
        if executor != 'builtin':
            cleaned = _text(cleaned, 'text')
            initial, research_state = await run_in_threadpool(external_research.initial, turn_id, project,
                instruction or cleaned, scene, executor=executor)
            receipt, item_id = {'do': initial}, None
        else:
            cleaned = _text(cleaned, "text")
            if not egress_allowed(answer_query.records, models, project, 'generation'):
                raise HTTPException(409, 'task_remote_blocked')
            continuation_version = None
            explicit_choice = 'continue_from' in body
            if explicit_choice and body.get('continue_from') is not None:
                data_operation = None
            try:
                continuation_version = version('continuation')
            except ValueError as error:
                if str(error) != 'unknown_policy_interface':
                    raise
                # 明确选择可使用已登记候选，省略时保持尚未激活的旧默认。
                continuation_version = '@1' if explicit_choice else None
            # 省略选择的重做保留已经冻结的目标与共同前驱，只取得本轮策略版本。
            if data_operation is not None:
                outcome_selection = None
            elif continuation_version is not None and (explicit_choice or outcome_selection is None):
                from .outcomes import select_outcome, candidates
                from .links import similarity
                choice = body.get('continue_from')
                if choice is not None and (not isinstance(choice, str) or not choice):
                    raise HTTPException(400, 'invalid_continue_from')
                try:
                    if answer_query.origin_admission is not None:
                        available_outcomes = continuation_candidates(answer_query, project=project, document_id=choice)
                    else:
                        available_outcomes = candidates(records, project=project, document_id=choice)
                    chosen = get('continuation', version=continuation_version)(cleaned,
                        available_outcomes, project_id=project, scene=scene,
                        score_text=similarity, continue_from=choice,
                        force_new=explicit_choice and choice is None)
                    outcome_selection = (select_outcome(records, project=project, scene=scene,
                        document_id=chosen['document_id']) if chosen['document_id'] is not None else None)
                except (RecognitionConflict, ValueError):
                    raise HTTPException(409, 'outcome_unavailable') from None
            try:
                from ..workbench_identity_binding import capture_identity
                workbench_identity = capture_identity(application,records,documents,project=project,scene=scene,
                    thread_id=thread_id,turn_id=turn_id,parent_turn_id=parent_turn_id)
                selected_research = (research.with_source_query(answer_query)
                    if answer_query.origin_admission is not None else research)
                initial, research_state = selected_research.initial(turn_id, project,
                    cleaned if data_operation is not None else instruction or cleaned, scene,
                    division_override=division_override, continuation=outcome_selection,
                    continuation_version=continuation_version, situation=situation, part_context=part_context,
                    data_operation=data_operation,workbench_identity=workbench_identity, update_basis=update_basis,
                    shared_redo=shared_redo)
            except RecognitionConflict:
                if continuation_version is None:
                    raise
                raise HTTPException(409, 'source_changed_retry') from None
            receipt = {"do": initial}
            item_id = None
        return cleaned, initial, receipt, item_id, research_state, outcome_selection, data_operation

    async def classify_correction_do(self, text, *, project_id, request_key):
        routes = self.routes
        plan = await run_in_threadpool(routes.route, text, project_id=project_id,
            request_key=request_key, intent='do')
        if (len(plan.parts) != 1 or plan.parts[0].intent != 'do'
                or getattr(get('route'), 'data_operations', False)
                and plan.mode != 'model' and plan.reason != 'explicit_lexicon_instruction'):
            raise RecognitionConflict('route_correction_classifier_unavailable')
        part = plan.parts[0]
        return {'situation': part.situation, 'data_operation': getattr(part, 'data_operation', None),
                'route_meta': {key: getattr(plan, key) for key in ('mode', 'usage', 'egress_receipt_id')}}

    async def decide_lexicon(self, turn_id: str, body: dict, request: Request, *, view):
        scoped, research = self.scoped, self.research
        from .agent_data_tools import AgentDataToolError
        if (set(body) != {'project_id', 'preview_id', 'preview_revision', 'event_id', 'sequence', 'decision'}
                or not isinstance(body['decision'], str) or body['decision'] not in {'approve', 'cancel'}):
            raise HTTPException(400, 'invalid_lexicon_action')
        project, identity = _project(body['project_id']), _project(turn_id)
        scoped('v2_turns', identity, project)
        from .turn_execution import _REQUEST_KEY
        from core.product_core.asr_lexicon_service import AsrLexiconError
        key = request.headers.get('idempotency-key')
        if not isinstance(key, str) or not _REQUEST_KEY.fullmatch(key):
            raise HTTPException(400, 'invalid_idempotency_key')
        try:
            await research.decide_lexicon(identity, project, key,
                {name: value for name, value in body.items() if name != 'project_id'})
        except (AsrLexiconError, AgentDataToolError) as error:
            raise HTTPException(409, str(error)) from error
        return view(scoped('v2_turns', identity, project))

    async def continue_request(self, turn_id, project, key, turn, *, view):
        research, instance, scoped = self.research, self.instance, self.scoped
        if turn.payload['receipt']['do'].get('executor'):
            raise HTTPException(409, 'external_task_continuation_unsupported')
        try:
            await research.continue_on_request(turn_id, project, key, instance=instance)
        except ValueError:
            raise HTTPException(409, 'source_changed_retry') from None
        return view(scoped('v2_turns', turn_id, project))

    async def division(self, turn_id: str, project_id: str = 'default', for_redo: bool = False):
        scoped, research = self.scoped, self.research
        project = _project(project_id)
        turn = scoped('v2_turns', _project(turn_id), project)
        try:
            if for_redo:
                source = await run_in_threadpool(research.redo_source, turn)
                return {key: source[key] for key in ('source_kind', 'revision', 'items', 'task_text', 'scene')}
            return research.divisions.read(turn_id,project)
        except ValueError:
            raise HTTPException(404,'task_division_not_found') from None

    async def change_division(self, turn_id: str, request: Request):
        scoped, research = self.scoped, self.research
        body = await _json(request)
        if set(body) != {'project_id','items','expected_revision'}:
            raise HTTPException(400,'invalid_task_division')
        project = _project(body['project_id'])
        scoped('v2_turns',_project(turn_id),project)
        try:
            research.divisions.adjust(turn_id,project=project,items=body['items'],expected_revision=body['expected_revision'])
            return research.divisions.read(turn_id,project)
        except RecognitionConflict:
            raise HTTPException(409,'task_division_revision_conflicted') from None
        except ValueError:
            raise HTTPException(400,'invalid_task_division') from None

    async def delete_division(self, turn_id: str, request: Request):
        scoped, research = self.scoped, self.research
        body = await _json(request)
        if set(body) != {'project_id','expected_revision'}:
            raise HTTPException(400,'invalid_task_division')
        project = _project(body['project_id'])
        scoped('v2_turns',_project(turn_id),project)
        try:
            research.divisions.remove(turn_id,project=project,expected_revision=body['expected_revision'])
        except RecognitionConflict:
            raise HTTPException(409,'task_division_revision_conflicted') from None
        except ValueError:
            raise HTTPException(404,'task_division_not_found') from None
        return {'deleted':True}

    async def redo_division(self, turn_id: str, request: Request, *, executions):
        experimental, require_redo_query, application, scoped = (
            self.experimental, self.require_redo_query, self.application, self.scoped)
        body = await _json(request)
        if (set(body).difference({'continue_from', 'source_kind'}) != {'project_id','expected_revision'}
                or type(body['expected_revision']) is not int or body['expected_revision'] < 1
                or not isinstance(body.get('source_kind', 'sample'), str)
                or body.get('source_kind', 'sample') not in {'sample', 'execution'}):
            raise HTTPException(400,'invalid_task_division')
        project = _project(body['project_id'])
        command = {**body, '_redo': _project(turn_id)}
        key = request.headers.get('Idempotency-Key')
        task_delivery = experimental.receipt_delivery(project)
        recovered = executions.replay_completed(command, key)
        recovered_turn = recovered.get('turn', {}) if recovered is not None else {}
        if recovered_turn.get('intent') == 'do' and recovered_turn.get('scope_kind') == 'shared':
            return task_delivery.result(recovered)
        require_redo_query(application, scoped('v2_turns', command['_redo'], project),
            source_kind=body.get('source_kind', 'sample'), expected_revision=body['expected_revision'])
        return task_delivery.result(await executions.run(command, key=key))

    def observe_task(self, turn):
        research, instance = self.research, self.instance
        receipt = research.observe(turn) if turn.payload.get('instance') != instance else turn.payload['receipt']['do']
        return {**receipt, 'retryable': research.retry_available(turn),
                'retry_check_required': research.retry_check_required(turn)} if receipt.get('state') == 'failed' else receipt

    def task_service(self, turn_id):
        records, external_research, research = self.records, self.external_research, self.research
        state = records.read(TASK_EXECUTIONS, turn_id)
        return external_research if state is not None and state.payload.get('executor') else research

    def complete_route_example(self, turn_id):
        records, application, publication_scope, research, examples = (
            self.records, self.application, self.publication_scope, self.research, self.examples)
        row = records.read('v2_turns', turn_id)
        if row is None:
            return
        receipt = row.payload['receipt']
        if receipt.get('ask', {}).get('interruption') == 'stopped' or receipt.get('do', {}).get('state') == 'stopped':
            return
        identity = row.payload.get('parent_turn_id') or turn_id
        if not identity.startswith('turn-route-'):
            factory = getattr(application.state, 'shared_query_factory', None)
            execution = records.read(TASK_EXECUTIONS, identity) if row.payload.get('intent') == 'do' else None
            shared_task = execution is not None and any(ref.get('uri', '').startswith('crp://material-origin/')
                for ref in execution.payload['request']['input']['refs'])
            if shared_task:
                context = publication_scope(application, research, identity)
            else:
                context = factory.publication_scope(application, identity) if factory is not None else nullcontext()
            with context:
                examples.complete(identity)

    async def research_process(self, turn_id, timing=None):
        records, research_process_measured = self.records, self.research_process_measured
        bind_turn_id(turn_id)
        context = (observation_scope(timing) if timing is not None
                   else turn_timing(records, "task", turn_id=turn_id))
        with context:
            try:
                await research_process_measured(turn_id)
            finally:
                if timing is not None:
                    timing.finish()

    async def research_process_measured(self, turn_id):
        task_service, records, complete_route_example, research_running = (
            self.task_service, self.records, self.complete_route_example, self.research_running)
        try:
            while True:
                await task_service(turn_id).advance(turn_id)
                row = records.read("v2_turns", turn_id)
                if (row is None or row.payload["receipt"]["do"].get("task_id")
                        or row.payload["receipt"]["do"].get("state") in {"done", "partial", "failed", "interrupted", "stopped", "cancelled"}):
                    break
                await asyncio.sleep(1)
            if row is not None:
                complete_route_example(turn_id)
        finally:
            research_running.discard(turn_id)

    def start_research(self, turn_id):
        research_running, research_process, tasks, _LOGGER = (
            self.research_running, self.research_process, self.tasks, self.logger)
        if turn_id in research_running:
            return
        research_running.add(turn_id)
        timing = current_observation()
        if timing is not None:
            timing.defer_finish()
        task = create_scoped_task(research_process(turn_id, timing))
        tasks.add(task)
        def finished(done):
            tasks.discard(done)
            if not done.cancelled() and done.exception() is not None:
                _LOGGER.warning("workbench_failed code=research_progress_failed")
        task.add_done_callback(finished)

    async def execute_redo(self, body, *, request_key=None):
        scoped, require_redo_query, application, research, records, execute_one = (
            self.scoped, self.require_redo_query, self.application, self.research, self.records, self.execute_one)
        project = _project(body['project_id'])
        turn_id = body['_redo']
        old = scoped('v2_turns',turn_id,project)
        redo_query = require_redo_query(application, old, source_kind=body.get('source_kind', 'sample'),
            expected_revision=body['expected_revision'])
        if old.payload.get('receipt', {}).get('do', {}).get('executor'):
            raise HTTPException(409, 'external_task_continuation_unsupported')
        try:
            source_research = research.with_source_query(redo_query) if redo_query.origin_admission is not None else research
            sample = await run_in_threadpool(source_research.redo_source, old, source_kind=body.get('source_kind', 'sample'))
        except ValueError:
            raise HTTPException(404,'task_division_not_found') from None
        if sample['revision'] != body['expected_revision']:
            raise HTTPException(409,'task_division_revision_conflicted')
        from .outcomes import COLLECTION, select_outcome
        document_id = old.payload.get('receipt', {}).get('do', {}).get('document_id')
        selected = None
        if 'continue_from' not in body and document_id and records.read(COLLECTION, document_id) is not None:
            execution = records.read(TASK_EXECUTIONS, turn_id)
            try:
                selected = select_outcome(records, project=project, scene=execution.payload['scene'],
                                          document_id=document_id, mode='redo')
            except (RecognitionConflict, AttributeError, KeyError):
                raise HTTPException(409, 'outcome_selection_changed') from None
        return await execute_one({'project_id':project,'thread_id':old.payload['thread_id'],
            'scope_kind': 'shared' if redo_query.origin_admission is not None else 'personal',
            'intent':'do','text':sample['task_text'],
            **({'continue_from': body['continue_from']} if 'continue_from' in body else {})},division_override=sample['items'],
            redo_from=sample['guard'], outcome_selection=selected, request_key=request_key,
            forced_scene=sample['scene'], shared_redo=sample.get('shared_redo'))
