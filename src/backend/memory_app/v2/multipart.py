"""Persist routed parts and reuse the existing single-intent executors."""
import asyncio
from dataclasses import dataclass
from typing import Any
from uuid import uuid4

from fastapi import HTTPException
from starlette.concurrency import run_in_threadpool
from ..workspace_contracts import _now, _project
from .turn_execution import TurnExecutionService, safe_failure
from .intent import parse_scope_tag, scope_tag_match, route_intent
from .favorites import is_favorite_url
from .policies import get, override
from .attachments import attachment_ids, expand_parts
from .route import internal_route_dump


def part_state(turn):
    intent, receipt = turn['intent'], turn['receipt']
    if intent in {'remember', 'do'}:
        return receipt[intent]['state']
    return 'done'


def part_finished(turn):
    # 仅公开结束状态可供后续纠正复用；未知和中断继续保留恢复入口。
    return part_state(turn) in {'done', 'partial', 'failed', 'not_started', 'stopped', 'cancelled'}


def grouped_remember(records, identities, view):
    from .route_reuse import dependency_parent
    results, states = [], []
    for parent_id, identity in identities:
        dependency_parent(records, parent_id, identity)
        row = records.read('v2_turns', identity)
        turn = view(row)
        results.append({'turn_id': identity, 'project_id': row.payload['project_id'], 'receipt': turn['receipt']})
        states.append(part_state(turn))
    state = ('done' if all(value == 'done' for value in states) else
        'processing' if any(value in {'running', 'processing', 'waiting'} for value in states) else
        'partial' if any(value in {'done', 'partial'} for value in states) else 'failed')
    return {'remember': {'state': state, 'item_id': None, 'items': results}}


def project_parts(records, parent, view, *, instance=None):
    receipt = parent['receipt']
    parts = []
    for part, identity in zip(receipt['parts'], parent['part_turn_ids']):
        if part.get('source_turn_ids'):
            grouped = grouped_remember(records, [(parent['id'], member_id) for member_id in part['source_turn_ids']], view)
            parts.append({**part, 'receipt': grouped, 'state': grouped['remember']['state']})
            continue
        child = records.read('v2_turns', identity)
        if child is not None:
            from .route_reuse import dependency_parent
            dependency_parent(records, parent['id'], identity)
            turn = view(child)
            part = {**part, 'receipt':turn['receipt'], 'state':part_state(turn),
                    'turn_id':child.object_id, 'project_id':child.payload['project_id']}
        if (instance is not None and parent.get('instance') != instance
                and part['state'] in {'waiting', 'running', 'processing'}):
            part = {**part, 'state': 'interrupted', 'error': 'turn_interrupted'}
        parts.append(part)
    return {**receipt, 'parts':parts}


async def execute_parts(body, plan, *, records, instance, execute, project, scene,
                        request_key, complete, on_started=None, on_delta=None, on_frame=None, learning=None,
                        message_accepted_at=None, acceptance=None):
    now = _now()
    items = attachment_ids(body)
    expanded = expand_parts(plan.parts, items) if 'item_ids' in body else [(part, None) for part in plan.parts]
    execution_parts = [part for part, _ in expanded]
    identity = acceptance['public_id'] if acceptance is not None else 'turn-' + uuid4().hex
    thread_id = body.get('thread_id') or (acceptance['thread_id'] if acceptance is not None else 'thread-' + uuid4().hex)
    children = ['turn-' + uuid4().hex for _ in execution_parts]
    inherited_tag = parse_scope_tag(body.get('text', ''))[0]
    scope = scope_tag_match(body.get('text', ''))
    title = parse_scope_tag(body.get('text', ''))[2] if scope and scope[4] else body.get('text', '')
    remember = next((index for index, part in enumerate(execution_parts) if part.intent == 'remember'), None)
    if items and remember is None:
        raise HTTPException(400, 'multipart_attachment_without_remember')
    route = {key:getattr(plan, key) for key in ('mode', 'usage', 'egress_receipt_id')}
    parts = [{'index':index, 'intent':part.intent, 'span':part.span,
              'instruction':part.instruction, 'depends_on':part.depends_on,
              'state':'waiting', 'receipt':{}, 'turn_id':None, 'project_id':None} for index, part in enumerate(execution_parts)]
    parent = {'id':identity, 'project_id':project, 'thread_id':thread_id,
              'intent':'multi', 'user_text':body.get('text', ''), 'created_at':now,
              'updated_at':now, 'instance':instance, 'receipt':{'parts':parts, 'route':route},
              'part_turn_ids':children, 'route_plan':internal_route_dump(plan), 'scene':scene}
    if 'item_ids' in body:
        parent['attachment_item_ids'] = items
    with records.begin() as tx:
        thread = tx.read('v2_threads', thread_id)
        if thread is not None and thread.payload['project_id'] != project:
            raise HTTPException(404, 'workbench_not_found')
        if thread is None:
            tx.put('v2_threads', thread_id, {'project_id':project, 'title':title[:40],
                   'created_at':now, 'updated_at':now}, expected_revision=0)
        tx.put('v2_turns', identity, parent, expected_revision=0)
        if learning is not None:
            learning.record_message(tx, public_id=identity, project_id=project, thread_id=thread_id,
                text=parent['user_text'], accepted_at=message_accepted_at or now)
        tx.commit()
    if on_started:
        on_started({'thread_id':thread_id, 'turn':{'id':identity, 'intent':'multi',
            'user_text':parent['user_text']}, 'route':route, 'parts':[{'index':index, 'intent':part.intent,
            'span':part.span, 'depends_on':part.depends_on, 'state':'waiting'} for index, part in enumerate(execution_parts)]})
    results, ready = {}, [asyncio.Event() for _ in parts]

    def update(index, **changes):
        with records.begin() as tx:
            row = tx.read('v2_turns', identity)
            receipt = row.payload['receipt']
            current = list(receipt['parts'])
            current[index] = {**current[index], **changes}
            tx.put('v2_turns', identity, {**row.payload, 'updated_at':_now(),
                'receipt':{**receipt, 'parts':current}}, expected_revision=row.revision)
            tx.commit()

    async def run(index, part):
        try:
            for dependency in part.depends_on:
                await ready[dependency].wait()
            failed = [dependency for dependency in part.depends_on if results.get(dependency) is None]
            if failed:
                update(index, state='not_started', receipt={}, error='dependency_failed')
                results[index] = None
                return
            update(index, state='running')
            child_body = {'project_id':project, 'thread_id':thread_id, 'intent':part.intent, 'text':part.span}
            if expanded[index][1] is not None:
                child_body['item_id'] = expanded[index][1]
            if body.get('item_id') and index == remember:
                child_body['item_id'] = body['item_id']
            if part.intent == 'inspiration':
                # Inspirations retain the existing inbox owner, not a thread
                # borrowed from the ordinary project.
                child_body.pop('thread_id')
            async def execute_child(value, **options):
                return await execute(value, **options, forced_turn_id=children[index], parent_turn_id=identity,
                    forced_scene=scene, forced_project=project if inherited_tag else None,
                    instruction=part.instruction, situation=part.situation,
                    data_operation=getattr(part, 'data_operation', None),
                    dependency_turns=[results[dependency]['turn']['id'] for dependency in part.depends_on])
            executor = TurnExecutionService(records, execute_child, instance=instance, internal_keys=True,
                internal_identity='part-' + children[index])
            result = await executor.run(child_body, f'{request_key}:{index}' if request_key else None,
                on_delta=(lambda text: on_delta({'part':index, 'text':text})) if on_delta else None,
                on_frame=(lambda sequence, event, value: on_frame(None, event, {**value, 'part': index})
                    if event != 'started' else None) if on_frame else None)
            state = part_state(result['turn'])
            results[index] = None if state == 'failed' else result
            update(index, state=state, receipt=result['turn']['receipt'], turn_id=result['turn']['id'],
                   project_id=records.read('v2_turns', result['turn']['id']).payload['project_id'])
        except Exception as error:
            results[index] = None
            update(index, state='failed', receipt={}, error=safe_failure(error))
        finally:
            ready[index].set()
    await asyncio.gather(*(run(index, part) for index, part in enumerate(execution_parts)))
    with records.begin() as tx:
        row = tx.read('v2_turns', identity)
        payload = {**row.payload, 'updated_at':_now()}
        response = {'thread_id':thread_id, 'turn':{key:payload[key] for key in
            ('id', 'thread_id', 'intent', 'user_text', 'created_at', 'receipt')}}
        tx.put('v2_turns', identity, payload, expected_revision=row.revision)
        complete(tx, request_key, response)
        tx.commit()
    if learning is not None:
        learning.observe_public(identity)
    return response


@dataclass(frozen=True)
class RoutedTurnPipeline:
    accepted_clock: Any
    accepted_message: Any
    entry_versions: Any
    execute_redo: Any
    project_for_tag: Any
    shared_remember: Any
    execute_one: Any
    workspace: Any
    incoming_query: Any
    records: Any
    reminders: Any
    routes: Any
    shared_routes: Any
    instance: Any
    executions: Any
    application: Any
    complete_route_example: Any
    execute_favorites: Any
    quick_outcome: Any

    async def execute_routed_part(self, body, **options):
        execute_favorites, execute_one = self.execute_favorites, self.execute_one
        _, _, cleaned = parse_scope_tag(body.get('text', ''))
        if body['intent'] == 'remember' and not body.get('item_id') and cleaned and is_favorite_url(cleaned.split()[0]):
            return await execute_favorites(body, **options)
        return await execute_one(body, **options)

    async def execute_turn(self, body, *, request_key=None, on_started=None, on_delta=None, on_plan=None, on_frame=None,
                           acceptance=None):
        accepted_clock, accepted_message, entry_versions, execute_redo, execute_turn_prepared = (
            self.accepted_clock, self.accepted_message, self.entry_versions, self.execute_redo, self.execute_turn_prepared)
        token = accepted_clock.set(acceptance['accepted_at'] if acceptance is not None else _now())
        accepted_token = accepted_message.set(acceptance)
        try:
            with override(**entry_versions()):
                if '_redo' in body:
                    return await execute_redo(body, request_key=request_key)
                return await execute_turn_prepared(body, request_key=request_key, on_started=on_started,
                    on_delta=on_delta, on_plan=on_plan, on_frame=on_frame)
        finally:
            accepted_message.reset(accepted_token)
            accepted_clock.reset(token)

    async def execute_turn_prepared(self, body, *, request_key=None, on_started=None, on_delta=None, on_plan=None, on_frame=None):
        (project_for_tag, shared_remember, execute_one, workspace, incoming_query, records, reminders,
         accepted_clock, accepted_message, routes, shared_routes, instance, execute_routed_part,
         executions, application, complete_route_example, execute_favorites, _quick_outcome) = (
            self.project_for_tag, self.shared_remember, self.execute_one, self.workspace, self.incoming_query,
            self.records, self.reminders, self.accepted_clock, self.accepted_message, self.routes,
            self.shared_routes, self.instance, self.execute_routed_part, self.executions, self.application,
            self.complete_route_example, self.execute_favorites, self.quick_outcome)
        route_meta = None
        project = _project(body.get('project_id', 'default'))
        text = body.get('text', '')
        tag, scene, cleaned = parse_scope_tag(text)
        if tag:
            project = project_for_tag(tag)
        requested = body.get('intent')
        shared = body.get('scope_kind') == 'shared'
        selected_remember = shared_remember.selection(request_key) if shared_remember.is_submission(body) else None
        if selected_remember is not None:
            if on_plan:
                await on_plan('remember')
            return await execute_one({**body, 'intent': 'remember'}, request_key=request_key,
                route_meta=selected_remember['route'])
        items = attachment_ids(body)
        for attachment in items:
            workspace.items.item_for(_project(attachment), project)
        if requested not in {None, 'auto', 'remember', 'ask', 'do', 'inspiration'}:
            raise HTTPException(400, 'invalid_intent')
        if (requested in {None, 'auto'} and not items
                and getattr(get('retrieve'), 'agentic', False)):
            from .agentic_rag import pending_clarification
            clarification_query = incoming_query(project, scope_kind=body.get('scope_kind', 'personal'))
            if pending_clarification(clarification_query, records, project, body.get('thread_id')) is not None:
                # 此处已在原 TurnExecutionService 的幂等认领之后，同键回放不会重新路由。
                body, requested = {**body, 'intent': 'ask'}, 'ask'
        parsed = None
        reminder_branch = False
        if (not shared and requested in {None, 'auto', 'remember'} and reminders is not None
                and not items and cleaned.startswith('提醒我')):
            try:
                get('remind', version=reminders.policy_version)
            except ValueError as error:
                if str(error) != 'unknown_policy_interface':
                    raise
                # 候选尚未激活时沿原路径处理；非法版本等真实契约错误继续抛出。
            else:
                reminder_branch = True
                parsed = reminders.parse(text, eligible_text=cleaned)
        if reminder_branch:
            if on_plan:
                representation = await on_plan('remember')
                if representation != 'sse':
                    on_started = on_delta = on_frame = None
            # 解析不出时间时仍由原普通记住处理，不再交路由重新选择意图。
            return await execute_one({**body, 'intent': 'remember'}, request_key=request_key,
                on_started=on_started, on_delta=on_delta, on_frame=on_frame, prepared_reminder=parsed)
        previous_outcome = _quick_outcome(records, body, project=project, tag=tag, text=cleaned,
            accepted_at=accepted_clock.get(), acceptance=accepted_message.get())
        if previous_outcome is not None:
            if on_plan and await on_plan('do') != 'sse':
                on_started = on_delta = on_frame = None
            return await execute_one({**body, 'intent': 'do', 'continue_from': previous_outcome},
                request_key=request_key, on_started=on_started, on_delta=on_delta, on_frame=on_frame)
        if (requested in {None, 'auto'} or 'item_ids' in body
                or requested == 'do' and body.get('executor', 'builtin') == 'builtin'
                and getattr(get('route'), 'classify_manual_do', False)):
            selected_routes = routes
            if body.get('scope_kind') == 'shared':
                selected_routes = shared_routes(routes, incoming_query(project, scope_kind='shared'))
            plan = await run_in_threadpool(selected_routes.route, text, project_id=project,
                request_key=request_key or 'request-' + uuid4().hex, has_files=bool(items), intent=requested)
            if shared and (len(plan.parts) != 1 or plan.parts[0].intent not in {'ask', 'do', 'remember'}):
                raise HTTPException(409, 'shared_intent_not_available')
            if on_plan:
                representation = await on_plan('multi' if len(plan.parts) > 1 or 'item_ids' in body else plan.parts[0].intent)
                if representation != 'sse':
                    on_started = on_delta = on_frame = None
            route_policy = get('route')
            requires_model = getattr(route_policy, 'requires_model_routing', None)
            classification_required = (requested == 'do' or requested in {None, 'auto'}
                and requires_model is not None and requires_model(cleaned))
            if (getattr(route_policy, 'data_operations', False)
                    and (classification_required or any(part.intent == 'do' for part in plan.parts))
                    and plan.mode != 'model' and plan.reason != 'explicit_lexicon_instruction'):
                raise HTTPException(409, 'turn_interrupted')
            if len(plan.parts) > 1 or 'item_ids' in body:
                result = await execute_parts(body, plan, records=records, instance=instance, execute=execute_routed_part,
                    project=project, scene=scene, request_key=request_key, complete=executions.complete,
                    on_started=on_started, on_delta=on_delta, on_frame=on_frame,
                    learning=getattr(application.state, 'product_steer_learning', None),
                    message_accepted_at=accepted_clock.get(), acceptance=accepted_message.get())
                complete_route_example(result['turn']['id'])
                return result
            part = plan.parts[0]
            route_meta = {key:getattr(plan, key) for key in ('mode', 'usage', 'egress_receipt_id')}
            body = {**body, 'intent':part.intent}
            if part.situation is not None or getattr(part, 'data_operation', None) is not None:
                return await execute_one(body, request_key=request_key, on_started=on_started,
                    on_delta=on_delta, on_frame=on_frame, situation=part.situation, route_meta=route_meta,
                    data_operation=getattr(part, 'data_operation', None))
        _, _, cleaned = parse_scope_tag(body.get('text', ''))
        intent = body['intent'] if 'intent' in body else get('route')(route_intent, body.get('text', ''), bool(body.get('item_id')))
        if not shared and intent == 'remember' and not body.get('item_id') and cleaned and is_favorite_url(cleaned.split()[0]):
            return await execute_favorites(body, **({'route_meta':route_meta} if route_meta else {}))
        return await execute_one(body, request_key=request_key, on_started=on_started, on_delta=on_delta, on_frame=on_frame, route_meta=route_meta)
