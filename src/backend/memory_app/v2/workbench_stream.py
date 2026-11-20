"""Read-only turn stream projection and SSE delivery validation."""
from __future__ import annotations

import json
import re
import sqlite3
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from fastapi import HTTPException, Request
from starlette.responses import FileResponse

from backend.recognition import RecognitionConflict, RecognitionError, WorkScope
from backend.recognition.external_turn_facts import completed_answer_facts
from core.ai_kernel.contracts import validate_event_transition
from ..kernel.answer_continuations import COLLECTION as ANSWER_CONTINUATIONS, PLAN_KIND, PREPARATION_KIND
from ..kernel.receipt_projection import frozen_answer_request, frozen_task_request
from ..kernel.route_source_snapshot import native_source_connection
from ..transaction_records import TransactionRecords
from ..workspace_contracts import SharedProjectError, _project, _empty_ask_context
from .turn_frames import (
    FRAMES,
    MAX_SEQUENCE,
    STREAMS,
    _read_json,
    failed_stream_event,
    frame_text,
    read_stream_records,
    stream_status,
)
from .workbench_transport import read_stream_response
from .external_progress import progress_frame
from .do import read_task
from .insights import insight_view
from .intent import parse_scope_tag
from .layers import is_verified
from .multipart import project_parts
from .policies import get
from .projects import DEFAULT_NAME, display_name, project_by_tag
from .turn_execution import SAFE_ERRORS
from .workbench_receipts import _ASK_LAYERS, _shared_stopped_ask, has_receipt_sources


_ACQUISITION_PLATFORMS = {'official_subtitle': 'bilibili', 'hy_asr': 'bilibili',
    'deepseek_asr': 'bilibili', 'local_asr': 'bilibili', 'public_html_video_hy_asr': 'xiaohongshu',
    'public_html_video_deepseek_asr': 'xiaohongshu', 'public_html_video_local_asr': 'xiaohongshu'}


def _steer_event(event):
    if (set(event) != {'sequence', 'kind', 'id', 'text', 'at', 'state', 'applied_to', 'part'}
            or not isinstance(event['id'], str) or not event['id'].strip()
            or not isinstance(event['text'], str) or not event['text'].strip()
            or not isinstance(event['at'], str) or event['state'] not in {'queued', 'applied', 'unapplied'}
            or not isinstance(event['applied_to'], dict) or set(event['applied_to']) != {'part', 'step'}):
        raise ValueError('invalid_stream_steer')
    part, target = event['part'], event['applied_to']
    if ((part is not None and (type(part) is not int or part < 0))
            or (target['part'] is not None and type(target['part']) is not int)
            or target['part'] != part or target['step'] is not None and not isinstance(target['step'], str)):
        raise ValueError('invalid_stream_steer_target')
    at = datetime.fromisoformat(event['at'])
    if at.tzinfo is None or at.utcoffset() is None:
        raise ValueError('invalid_stream_steer_time')
    return {key: event[key] for key in ('id', 'text', 'at', 'state', 'applied_to', 'part')}


def _reset_source(event):
    source = event.get('source')
    fields = {'sequence', 'kind', 'source'} | ({'run_generation'} if source == 'steer' else set())
    if (source not in {'terminal_partial', 'frame_prefix', 'steer'} or set(event) != fields
            or source == 'steer' and (type(event['run_generation']) is not int or event['run_generation'] < 1)):
        raise ValueError('invalid_stream_reset')
    return source


def _legacy_answer_done(records, product, project, request):
    with records.begin_read() as transaction:
        reader = TransactionRecords(transaction)
        if reader.read('v2_turns', product.object_id) != product:
            raise ValueError('invalid_stream_answer_part')
        completed_answer_facts(reader, project_id=project, turn_id=product.object_id, bound_child_request=request)


def _legacy_answer_partial(records, reader, product, request):
    identity, project = product.object_id, product.payload['project_id']
    row = reader.read(ANSWER_CONTINUATIONS, identity)
    if row is None or (row.payload['state'], row.payload['project_id'], row.payload['question']) != (
            'paused', project, request['input']['text']):
        raise ValueError('invalid_stream_answer_pause')
    saved, public = row.payload['result']['receipt']['ask'], product.payload['receipt']['ask']
    if (saved['answer'] is not None or type(saved['partial']) is not str
            or saved['interruption'] not in {'stopped', 'connection', 'sleep'} or 'error' in public
            or any(saved[key] != public[key] for key in ('answer', 'partial', 'interruption', 'citations'))):
        raise ValueError('invalid_stream_answer_pause')

    # 从 Actor 原生数据库读取原暂停事件和不可变回执，GET 不初始化执行运行时。
    with native_source_connection(records) as connection:
        raw = connection.execute('SELECT request_json FROM ai_turns WHERE turn_id=?', (identity,)).fetchone()
        if raw is None or _read_json(raw[0]) != request:
            raise ValueError('invalid_stream_answer_pause')
        events, prior = [], None
        for sequence, body in connection.execute(
                'SELECT sequence,event_json FROM ai_turn_events WHERE turn_id=? ORDER BY sequence', (identity,)):
            prior = validate_event_transition(prior, _read_json(body))
            if (prior['sequence'] != sequence or prior['turn_id'] != identity
                    or prior['session_id'] != request['session_id'] or prior['schema_version'] != '1.0.0'
                    or prior['correlation']['operation_id'] != request['operation_id']):
                raise ValueError('invalid_stream_answer_pause')
            events.append(prior)
        if not events or prior['data']['status'] != 'waiting_approval':
            raise ValueError('invalid_stream_answer_pause')

        def capsule(reference):
            value = connection.execute('SELECT kind,payload_json FROM ai_turn_immutable_payloads '
                'WHERE turn_id=? AND payload_ref=?', (identity, reference)).fetchone()
            if value is None:
                raise ValueError('invalid_stream_answer_pause')
            return value[0], _read_json(value[1])

        plan_ref = row.payload['plan_ref']
        kind, plan = capsule(plan_ref)
        if kind not in {PLAN_KIND, PREPARATION_KIND} or plan['request'] != request:
            raise ValueError('invalid_stream_answer_pause')
        invocation = row.payload['invocation_id']
        boundary = row.payload.get('boundary_ref')
        if boundary:
            kind, proof = capsule(boundary)
            if (prior['type'] != 'turn.cancel.requested' or prior['actor'] != 'user'
                    or prior['event_id'] != row.payload['boundary_event_id']
                    or prior['data']['evidence_refs'] != [boundary] or not kind.startswith('product-answer-stop-boundary-')
                    or proof['kind'] != kind or proof['request'] != request):
                raise ValueError('invalid_stream_answer_pause')
        else:
            close = row.payload['close_refs'][-1]
            kind, proof = capsule(close)
            outcomes = [event for event in events[:-1] if event['type'] == 'tool.outcome.recorded'
                and event['correlation']['tool_call_id'] == invocation
                and set(event['data']['evidence_refs']) == {plan_ref, close}]
            if (prior['type'] != 'tool.failed' or prior['correlation']['tool_call_id'] != invocation
                    or prior['data']['capability_id'] != 'workbench.answer.execute' or len(outcomes) != 1
                    or kind != 'product-answer-closed-' + proof['model_request_id']
                    or proof['invocation_id'] != invocation or proof['question'] != request['input']['text']):
                raise ValueError('invalid_stream_answer_pause')
            raw_outcome = connection.execute('SELECT payload_json FROM ai_turn_payloads WHERE turn_id=? AND payload_ref=?',
                (identity, outcomes[0]['data']['payload_ref'])).fetchone()
            outcome = _read_json(raw_outcome[0]) if raw_outcome is not None else {}
            expected = {'turn_id': identity, 'invocation_id': invocation, 'capability_id': 'workbench.answer.execute',
                'status': 'failed', 'effect_certainty': 'confirmed_none'}
            if any(outcome.get(key) != value for key, value in expected.items()):
                raise ValueError('invalid_stream_answer_pause')
        if (proof['turn_id'] != identity or proof['project_id'] != project
                or proof['plan_ref'] != plan_ref or proof['result'] != row.payload['result']):
            raise ValueError('invalid_stream_answer_pause')
    return saved['partial']


def read_turn_stream(records, root, identity, project, start, *, view, safe_errors, accepted=None, scope_for_turn=None,
                     project_result=None, answer_part=None, uncommitted_answer_visible=None):
    announced = False
    visible_request = None
    def started(turn, frozen):
        value = {key: turn[key] for key in ('id', 'intent', 'user_text')}
        if scope_for_turn is not None:
            value['scope_kind'] = scope_for_turn(turn, frozen)
        return {'thread_id': turn['thread_id'], 'turn': value}
    def rejected(failure, turn, position):
        nonlocal announced
        values = []
        if turn['intent'] == 'do' and position == 0 and not announced:
            # 干活失败也先交付已核对的真实接受身份，不创建持久游标。
            announced = True
            values.append((None, 'started', started(turn, None)))
        values.append((None, 'error', failure))
        return values, True

    def snapshot(position):
        try:
            with read_stream_records(records) as reader:
                return read_snapshot(position, reader)
        except (sqlite3.Error, OSError, ValueError, TypeError, KeyError, AttributeError):
            raise HTTPException(404, 'workbench_not_found') from None

    def read_snapshot(position, reader):
        nonlocal announced, visible_request
        visible_request = None
        head = reader.read(STREAMS, identity)
        product = reader.read('v2_turns', identity)
        if product is not None and product.payload.get('project_id') != project:
            raise HTTPException(404, 'workbench_not_found')
        binding = accepted
        if (binding is None and head is None and product is not None
                and product.payload.get('intent') == 'do'):
            # 沿原执行和冻结请求回读，观察请求不重新派发任务。
            execution = records.read('v2_task_executions', identity)
            thread = records.read('v2_threads', product.payload['thread_id'])
            if (execution is None or execution.payload.get('project_id') != project
                    or execution.payload.get('task_text') != product.payload['user_text']
                    or thread is None or thread.payload.get('project_id') != project):
                raise ValueError('invalid_headless_task_binding')
            binding = {'request': execution.payload['request'], 'turn': {'id': identity,
                **{key: product.payload[key] for key in ('thread_id', 'intent', 'user_text', 'created_at')}}}
        if binding is not None:
            original = binding['request']
            turn = binding['turn']
            if (product is None or turn['id'] != identity or turn['intent'] != 'do'
                    or any(product.payload[key] != turn[key] for key in
                        ('thread_id', 'intent', 'user_text', 'created_at'))
                    or original['turn_id'] != product.payload['receipt']['do']['kernel_turn_id']
                    or original['session_id'] != 'session-' + identity
                    or original['scope']['project_id'] != project
                    or original['desired_outcome'] != 'project.task'
                    or json.loads(original['input']['text']).get('task') != turn['user_text']):
                raise ValueError('invalid_accepted_stream_binding')
            sealed = frozen_task_request(root,
                original['turn_id'], project, question=original['input']['text'])
            if accepted is None and sealed is None:
                raise ValueError('unsealed_headless_task_binding')
            if sealed is not None and any(original.get(key) != sealed.get(key) for key in
                    ('turn_id', 'session_id', 'operation_id', 'idempotency_key', 'scope', 'input',
                     'desired_outcome', 'privacy', 'policy_versions', 'created_at')):
                raise ValueError('invalid_accepted_stream_request')
            if head is None:
                if position != 0:
                    raise HTTPException(400, 'invalid_stream_cursor')
                state = product.payload['receipt']['do']['state']
                failure = (failed_stream_event(root,
                    original['turn_id'], sealed, safe_errors=safe_errors) if sealed is not None else None)
                if failure is not None or state == 'failed':
                    return rejected(failure or {'code': 'answer_generation_failed'}, turn, position)
                if state in {'done', 'partial', 'interrupted', 'stopped'}:
                    if sealed is None:
                        raise ValueError('unsealed_task_stream_terminal')
                    return [(None, 'done', {'thread_id': turn['thread_id'],
                        'turn': view(product, read_records=reader)})], True
                if not announced:
                    # This carries already accepted metadata, not a made-up
                    # persisted cursor. The first real head owns sequence 1.
                    announced = True
                    return [(None, 'started', started(turn, sealed))], False
                return [], False
        if head is None:
            # Historical/best-effort missing heads have no provable cursor.
            # Read a terminal only; never manufacture or persist sequence 1.
            if product is None or product.payload.get('intent') != 'ask':
                raise HTTPException(404, 'workbench_not_found')
            sealed = frozen_answer_request(root, identity, project,
                question=product.payload.get('user_text'))
            if sealed is None and product.payload.get('parent_turn_id') is not None and answer_part is not None:
                request, public_text = answer_part({**product.payload, 'id': identity})
                sealed = frozen_answer_request(root, identity, project, question=request['input']['text'])
                if sealed != request or public_text != product.payload['user_text']:
                    raise ValueError('invalid_stream_answer_part')
            if sealed is None or product.payload.get('receipt', {}).get('ask') is None:
                raise HTTPException(404, 'workbench_not_found')
            if position != 0:
                raise HTTPException(400, 'invalid_stream_cursor')
            return [(None, 'done', {'thread_id': product.payload['thread_id'],
                'turn': view(product, read_records=reader)})], True
        payload = head.payload
        try:
            if (set(payload) != {'project_id', 'thread_id', 'turn', 'binding', 'sequence', 'events', 'terminal'}
                    or payload['project_id'] != project or payload['turn']['id'] != identity
                    or payload['turn']['thread_id'] != payload['thread_id']
                    or payload['turn']['intent'] not in {'ask', 'do'}
                    or type(payload['sequence']) is not int or not 1 <= payload['sequence'] <= MAX_SEQUENCE
                    or not isinstance(payload['events'], list) or len(payload['events']) != payload['sequence']
                    or set(payload['binding']) != {'kernel_turn_id', 'request'}):
                raise ValueError('invalid_stream_projection')
            frozen = payload['binding']['request']
            sealed_reader = frozen_answer_request if payload['turn']['intent'] == 'ask' else frozen_task_request
            sealed = sealed_reader(root, payload['binding']['kernel_turn_id'], project,
                question=frozen['input']['text'])
            if sealed != frozen or sealed['turn_id'] != payload['binding']['kernel_turn_id']:
                raise ValueError('invalid_stream_binding')
            turn = payload['turn']
            if turn['intent'] == 'ask':
                visible_request = sealed
            legacy_partial = None
            if payload['turn']['intent'] == 'ask':
                if sealed['turn_id'] != identity:
                    raise ValueError('invalid_stream_binding')
                native_text = sealed['input']['text']
                part = None
                if answer_part is not None and (product is None or (product.payload.get('parent_turn_id') is not None
                        and (product.payload['user_text'] != native_text or turn['user_text'] != native_text))):
                    candidate = turn if product is None else {**turn, 'parent_turn_id': product.payload['parent_turn_id']}
                    part = answer_part(candidate, sealed)
                if part is None:
                    if turn['user_text'] != native_text:
                        raise ValueError('invalid_stream_binding')
                else:
                    request, public_text = part
                    if request != sealed:
                        raise ValueError('invalid_stream_binding')
                    if turn['user_text'] != public_text:
                        # 旧头保留原生指令。只在已核对分项中投影公开片段，不补造终态游标。
                        if turn['user_text'] != native_text or payload['terminal'] is not None:
                            raise ValueError('invalid_stream_binding')
                        if product is not None:
                            ask = product.payload['receipt']['ask']
                            if 'interruption' in ask:
                                try:
                                    legacy_partial = _legacy_answer_partial(records, reader, product, request)
                                except RecognitionConflict as error:
                                    raise ValueError('invalid_stream_answer_pause') from error
                            else:
                                _legacy_answer_done(records, product, project, request)
                        turn = {**turn, 'user_text': public_text}
            if payload['turn']['intent'] == 'do' and (product is None
                    or sealed['session_id'] != 'session-' + identity
                    or product.payload.get('receipt', {}).get('do', {}).get('kernel_turn_id') != sealed['turn_id']
                    or json.loads(sealed['input']['text']).get('task') != payload['turn']['user_text']):
                raise ValueError('invalid_stream_binding')
            if product is not None and any(product.payload[key] != turn[key]
                    for key in ('thread_id', 'intent', 'user_text')):
                raise ValueError('invalid_stream_result')
            if position > payload['sequence']:
                raise HTTPException(400, 'invalid_stream_cursor')
            terminal = payload['terminal']
            if terminal is not None and (type(terminal) is not int or terminal != payload['sequence']
                    or product is None):
                raise ValueError('invalid_stream_terminal')
            if any(not isinstance(event, dict) or type(event.get('sequence')) is not int
                    or event['sequence'] != index or event.get('kind') not in
                    {'started', 'delta', 'reset', 'status', 'task_progress', 'steer', 'done'}
                    for index, event in enumerate(payload['events'], 1)):
                raise ValueError('invalid_stream_events')
            for event in payload['events']:
                if event['kind'] == 'status':
                    stream_status(event)
                elif event['kind'] == 'steer':
                    _steer_event(event)
                elif event['kind'] == 'reset':
                    _reset_source(event)
            failure = failed_stream_event(root,
                payload['binding']['kernel_turn_id'], sealed, safe_errors=safe_errors)
            final = {'thread_id': payload['thread_id'], 'turn': view(product, read_records=reader)} if product is not None else None
            answer = product.payload.get('receipt', {}).get('ask', {}) if product is not None else {}
            task = product.payload.get('receipt', {}).get('do', {}) if product is not None else {}
            external_failure = failure is not None and payload['turn']['intent'] == 'do' and bool(task.get('executor'))
            if failure is not None and not external_failure:
                return rejected(failure, payload['turn'], position)
            if (final is not None and final['turn'].get('scope_kind') == 'shared'
                    and final['turn']['receipt'].get('ask', {}).get('interruption') == 'stopped'):
                # 恢复连接只交付已提交的停止回执，旧传输片段不再发送。
                committed = terminal is not None and payload['events'][-3:] == [
                    {'sequence': terminal - 2, 'kind': 'reset', 'source': 'terminal_partial'},
                    {'sequence': terminal - 1, 'kind': 'status', 'state': 'interrupted'},
                    {'sequence': terminal, 'kind': 'done'}]
                return [(terminal if committed else None, 'done', final)], True
            if (terminal is None and turn['intent'] == 'ask' and uncommitted_answer_visible is not None
                    and not uncommitted_answer_visible(sealed)):
                return [], False
            if not external_failure and ((payload['turn']['intent'] == 'ask' and isinstance(answer.get('answer'), str)
                    and 'interruption' not in answer) or (payload['turn']['intent'] == 'do'
                    and task.get('state') in {'done', 'partial'} and task.get('document_id'))):
                # The actual completed result survives a best-effort head
                # failure. An older interrupted segment cannot label the
                # new answer with its already delivered terminal cursor.
                committed = terminal is not None and payload['events'][-2:] == [
                    {'sequence': terminal - 1, 'kind': 'status', 'state': 'completed'},
                    {'sequence': terminal, 'kind': 'done'}]
                return [(terminal if committed else None, 'done', final)], True
            frames = reader.read(FRAMES, identity)
            if reader.read(STREAMS, identity) != head:
                raise HTTPException(503, 'stream_snapshot_changed')
            if frames is not None and (frames.payload.get('project_id') != project
                    or frames.payload.get('thread_id') != payload['thread_id']
                    or frame_text(frames.payload) is None):
                raise ValueError('invalid_stream_frames')
            legacy_next_frame = legacy_frame_end = 1
            legacy_prefix_safe = True
            if legacy_partial is not None and frames is not None:
                if frames.payload.get('turn') != payload['turn']:
                    raise ValueError('invalid_stream_answer_frames')
                prefix = frames.payload.get('text_prefix', '')
                legacy_next_frame = legacy_frame_end = frames.payload.get('text_from', 1)
                legacy_prefix_safe = legacy_partial.startswith(prefix)
                if legacy_prefix_safe:
                    offset = len(prefix)
                    for frame in frames.payload['frames'][legacy_next_frame - 1:]:
                        if not legacy_partial.startswith(frame['text'], offset):
                            break
                        offset += len(frame['text'])
                        legacy_frame_end += 1
            values = []
            segment = max((event['sequence'] for event in payload['events']
                if event['kind'] == 'reset' and (event.get('source') == 'frame_prefix'
                    or legacy_partial is not None and event.get('source') == 'steer')), default=0)
            for event in payload['events']:
                sequence, kind = event['sequence'], event['kind']
                if sequence < segment or sequence <= position and (legacy_partial is None or kind != 'delta'):
                    continue
                if external_failure and kind not in {'started', 'task_progress'}:
                    continue
                if kind == 'delta':
                    fields = {'sequence', 'kind', 'frame_sequence', 'offset', 'length'}
                    if (set(event) not in (fields, fields | {'run_generation'}) or frames is None
                            or 'run_generation' in event and (type(event['run_generation']) is not int
                                or event['run_generation'] < 1)):
                        raise ValueError('invalid_stream_delta')
                    number, offset, length = (event[key] for key in ('frame_sequence', 'offset', 'length'))
                    if (any(type(value) is not int for value in (number, offset, length))
                            or not 1 <= number <= len(frames.payload['frames']) or offset != 0 or length < 1):
                        raise ValueError('invalid_stream_delta')
                    text = frames.payload['frames'][number - 1]['text']
                    if len(text) != length:
                        raise ValueError('invalid_stream_delta')
                    if legacy_partial is not None:
                        if number != legacy_next_frame:
                            raise ValueError('invalid_stream_answer_frame_order')
                        legacy_next_frame += 1
                        if sequence <= position or number >= legacy_frame_end:
                            continue
                    data = {'text': text}
                    if values and values[-1][1] == 'delta':
                        data['text'] = values.pop()[2]['text'] + text
                elif kind == 'started':
                    if set(event) != {'sequence', 'kind'}:
                        raise ValueError('invalid_stream_started')
                    data = started({**turn, 'thread_id': payload['thread_id']}, sealed)
                elif kind == 'reset':
                    source = _reset_source(event)
                    if source == 'frame_prefix':
                        if frames is None or type(frames.payload.get('text_prefix')) is not str:
                            raise ValueError('invalid_stream_prefix')
                        if legacy_partial is not None and not legacy_prefix_safe:
                            continue
                        data = {'text': frames.payload['text_prefix']}
                    elif source == 'steer':
                        data = {'text': ''}
                    else:
                        if legacy_partial is not None:
                            raise ValueError('invalid_stream_answer_pause')
                        data = {'text': product.payload['receipt'][payload['turn']['intent']]['partial']}
                elif kind == 'steer':
                    data = _steer_event(event)
                elif kind == 'status':
                    data = stream_status(event)
                elif kind == 'task_progress':
                    if (payload['turn']['intent'] != 'do' or product is None
                            or event.get('kernel_turn_id') != sealed['turn_id']):
                        raise ValueError('invalid_external_progress_binding')
                    data = progress_frame(event, turn_id=identity, project=project, executor=task.get('executor'))
                else:
                    if set(event) != {'sequence', 'kind'} or sequence != terminal or final is None:
                        raise ValueError('invalid_stream_done')
                    data = final
                values.append((sequence, kind, data))
            if external_failure:
                values.append((None, 'error', failure))
                return values, True
            if legacy_partial is not None:
                ask = final['turn']['receipt']['ask']
                if any(ask.get(key) != answer.get(key) for key in ('answer', 'interruption', 'partial')) or 'error' in ask:
                    raise ValueError('invalid_stream_answer_pause')
                # 只交付原暂停回执，保留已有帧游标及原生待继续状态。
                values.append((None, 'done', final))
                return values, True
            if terminal is not None and not values:
                values.append((terminal, 'done', final))
            return values, terminal is not None
        except (ValueError, KeyError, TypeError, IndexError, AttributeError):
            raise HTTPException(404, 'workbench_not_found') from None
    return read_stream_response(snapshot, start, project_result=project_result,
        uncommitted_visible=(lambda: visible_request is None or uncommitted_answer_visible(visible_request))
        if uncommitted_answer_visible is not None else None)


def scoped(records, collection, identity, project, *, read=None):
    row = (records.read if read is None else read)(collection, identity)
    if row is None or row.payload.get("project_id") != project:
        raise HTTPException(404, "workbench_not_found")
    return row


@dataclass(frozen=True)
class WorkbenchReadModels:
    application: Any
    records: Any
    workspace: Any
    models: Any
    documents: Any
    service: Any
    usage_reader: Any
    running: Any
    instance: Any
    shared_remember: Any
    experimental: Any
    reminder_view: Any
    observe_task: Any
    turn_stream_reader: Any
    scoped: Any
    external_research: Any
    research: Any
    task_service: Any
    start_research: Any

    def view_unscoped(self, row, *, read_records=None):
        (records, reminder_view, workspace, running, instance, documents, application,
         observe_task, models, usage_reader, service, view) = (
            self.records, self.reminder_view, self.workspace, self.running, self.instance, self.documents,
            self.application, self.observe_task, self.models, self.usage_reader, self.service, self.view)
        payload = row.payload
        project, scope = payload["project_id"], WorkScope("local-user", payload["project_id"])
        receipt = payload["receipt"]
        if payload["intent"] == "remember":
            memory = dict(receipt["remember"])
            if memory["item_id"] is None:
                current = (records if read_records is None else read_records).read('v2_reminders',row.object_id)
                if (current is not None and current.payload.get('project_id') == project
                        and current.payload.get('turn_id') == row.object_id):
                    actual = reminder_view(current)
                    receipt = {**receipt,'reminder':{key:actual[key] for key in
                        ('id','at','state','revision','project_id','scene','turn_id')}}
                elif receipt.get('reminder') is not None:
                    receipt = {**receipt,'reminder':{**receipt['reminder'],'state':'unverifiable','revision':None}}
                return {"id": row.object_id, "thread_id": payload["thread_id"], "intent": payload["intent"], "user_text": payload["user_text"], "created_at": payload["created_at"], "receipt": receipt}
            item = workspace.items.item_for(memory["item_id"], project)
            memory.pop('acquisition_method', None)
            method, body = item.payload.get('acquisition_method'), item.payload.get('source_text')
            if (isinstance(method, str) and method in _ACQUISITION_PLATFORMS
                    and _ACQUISITION_PLATFORMS[method] == item.payload.get('platform')
                    and item.payload.get('content_kind') == 'video' and isinstance(body, str) and body.strip()):
                memory['acquisition_method'] = method
            status = item.payload.get("status")
            memory["document_id"] = item.payload.get("document_id")
            done = 4 if status == "confirmed" else 3 if item.payload.get("draft") else 2 if item.payload.get("source_text") else 1
            memory["progress"] = {"done": done, "total": 4}
            memory["title"] = payload.get("favorite_title_prefix", "") + item.payload.get("title", memory["title"])
            if status == "failed" and not (memory["state"] == "processing" and row.object_id in running):
                memory.update(state="failed", error=memory.get("error") or "processing_failed")
            elif memory["state"] == "processing" and payload.get("instance") != instance:
                memory.update(state="failed", error="interrupted")
            memory["verified"] = bool(memory["document_id"] and is_verified(records, documents, memory["document_id"]))
            from .document_filings import filing_view
            filed = filing_view(records, memory['document_id'], project) if memory['document_id'] else None
            if (filed is not None and filed['state'] == 'filed'
                    and filed.get('target_scope_kind') != 'shared'
                    and not (memory['state'] == 'processing' and row.object_id in running)):
                auxiliary = records.read('v2_document_filing_aux', filed['filing_document_id'])
                if auxiliary is not None and auxiliary.payload.get('project_id') == filed['target_project_id']:
                    extraction_error = memory.get('error') in {
                        None, 'insight_generation_failed', 'insight_invalid_output', 'insight_private_project'}
                    # 资料库显式补提炼后，原对话直接读取同一份已完成结果。
                    if auxiliary.payload['state'] == 'done':
                        memory['insights'] = list(auxiliary.payload['insights'])
                    if (filed.get('error') and status == 'confirmed'
                            and memory['state'] in {'done', 'failed'} and extraction_error):
                        memory.update(state='failed', error=filed['error'])
                    elif (auxiliary.payload['state'] == 'done' and status == 'confirmed'
                            and memory['state'] == 'failed' and extraction_error):
                        memory.update(state='done', error=None)
            # 自动归属后的认识从实际目标项目读取。
            insight_scope = (WorkScope("local-user", filed['target_project_id'])
                if filed is not None and filed['state'] == 'filed' and filed.get('target_scope_kind') != 'shared' else scope)
            memory["insights"] = [result for old in memory["insights"]
                if (result := insight_view(records, insight_scope, old["id"], service=service)) is not None
                and not (result['kind'] == 'candidate' and result['state'] == 'forgotten')]
            if memory['document_id']:
                placement_input = records.read('v2_place_inputs', row.object_id)
                if placement_input is not None:
                    document = documents.read(memory['document_id'])
                    assignment = records.read('v2_scene_assignments_document', memory['document_id'])
                    memory.update(document_revision=document['revision'],
                        scene=assignment.payload['scene'] if assignment else None,
                        assignment_revision=assignment.revision if assignment else 0)
                hint = records.read('v2_place_hints', memory['document_id'])
                if (hint is not None and hint.payload.get('source_project_id') == project
                        and hint.payload['document_revision'] == documents.read(memory['document_id'])['revision']):
                    assignment = records.read('v2_scene_assignments_document', memory['document_id'])
                    memory['placement'] = {**hint.payload,
                        'assignment_revision': assignment.revision if assignment else 0,
                        'current_scene': assignment.payload['scene'] if assignment else None}
                if filed is not None:
                    memory['filing'] = filed
            receipt = {"remember": memory}
        elif payload["intent"] == "ask":
            from ..kernel.receipt_projection import question_receipt, frozen_answer_request
            from .turn_frames import failed_stream_event
            receipt = {"ask": question_receipt(workspace.query.answer_turns.root, row.object_id,
                                               scope.project_id, receipt["ask"],
                                               records=records if read_records is None else read_records)}
            frozen = frozen_answer_request(workspace.query.answer_turns.root, row.object_id,
                project, question=payload['user_text'])
            failure = (failed_stream_event(workspace.query.answer_turns.root, row.object_id,
                frozen, safe_errors=SAFE_ERRORS) if frozen is not None else None)
            runtime = getattr(application.state, 'ai_runtime', None)
            if failure is not None:
                receipt = {'ask': {**{key: value for key, value in receipt['ask'].items() if key != 'interruption'},
                    'answer': None, 'error': failure['code']}}
            elif (runtime is not None and receipt['ask'].get('interruption') == 'stopped'
                    and runtime.product_stops.continuing(row.object_id)):
                receipt = {'ask': {**{key: value for key, value in receipt['ask'].items() if key != 'interruption'},
                    'answer': None}}
        elif payload["intent"] == "do":
            receipt = {"do": read_task(records, scope, documents, observe_task(row), models=models,
                usage_reader=usage_reader, turn_id=row.object_id, reader=read_records)}
            freshness = getattr(workspace.query, 'outcome_freshness', None)
            if freshness is not None and receipt['do'].get('document_id') and not receipt['do'].get('executor'):
                from .outcomes import conversation_origin
                if conversation_origin(records, project, receipt['do']['document_id']) is not None:
                    receipt = {'do': {**receipt['do'], **freshness.row_projection(
                        project=project, document_id=receipt['do']['document_id'])}}
        elif payload["intent"] == "inspiration":
            old = receipt["inspiration"]["insight"]
            receipt = {"inspiration": {"insight": insight_view(records, scope, old["id"], service=service)}}
            hint = records.read('v2_place_hints_candidate', old['id'])
            current = records.read('recognition_candidates', old['id'])
            if (hint is not None and current is not None
                    and hint.payload['source_project_id'] == scope.project_id
                    and hint.payload['candidate_revision'] == current.revision):
                receipt['inspiration']['placement'] = dict(hint.payload)
        elif payload["intent"] == "multi":
            receipt = project_parts(records, payload, view, instance=instance)
        correction = (records if read_records is None else read_records).read('v2_route_corrections', row.object_id)
        steers = getattr(application.state, 'product_steers', None)
        return {"id": row.object_id, "thread_id": payload["thread_id"], "intent": payload["intent"],
            "user_text": payload["user_text"], "created_at": payload["created_at"], "receipt": receipt,
            **(steers.projection(row.object_id, project)
                if steers is not None and payload['intent'] in {'ask', 'do', 'multi'} else {}),
            **({'route_correction': dict(correction.payload)} if correction is not None else {})}

    def view(self, row, *, read_records=None, task_delivery=None):
        records, shared_remember, view_unscoped, application, experimental = (
            self.records, self.shared_remember, self.view_unscoped, self.application, self.experimental)
        from .turn_logical_scope import TurnLogicalScope
        with records.begin_read() as transaction:
            actual = TransactionRecords(transaction)
            if actual.read('v2_turns', row.object_id) != row:
                raise RecognitionConflict('turn_logical_scope_changed')
            binding = shared_remember.read_turn(actual, row) if row.payload['intent'] == 'remember' else None
            if binding is None:
                result = view_unscoped(row, read_records=actual)
                leases = [] if has_receipt_sources(result) else None
                kind = TurnLogicalScope(application).read(row, reader=actual, shared_leases=leases)
        if binding is not None:
            return shared_remember.result(row, binding=binding)['turn']
        public_ask = row.payload['receipt'].get('ask', {})
        if kind == 'shared' and public_ask.get('interruption') == 'stopped':
            observed = result['receipt']['ask']
            stopped = _shared_stopped_ask(observed, partial=public_ask['partial'])
            runtime = getattr(application.state, 'ai_runtime', None)
            if observed.get('error') or runtime is not None and runtime.product_stops.continuing(row.object_id):
                stopped.pop('interruption')
                if observed.get('error'):
                    stopped['error'] = observed['error']
            result['receipt'] = {'ask': stopped}
        elif kind == 'shared' and row.payload['intent'] == 'ask':
            # 用量可以从原生记录投影，正文只取已提交的本人回执。
            observed = result['receipt']['ask']
            result['receipt'] = {'ask': {**{key: value for key, value in observed.items() if key != 'partial'},
                'answer': public_ask['answer'] if observed.get('answer') is not None else None,
                **({'partial': public_ask['partial']} if 'partial' in public_ask else {})}}
        turn = {**result, 'scope_kind': kind}
        if leases is None:
            return turn
        delivery = task_delivery or experimental.receipt_delivery(row.payload['project_id'])
        delivery.bind(turn, kind, leases)
        return turn if task_delivery is not None else delivery.turns([turn])[0]

    def stream_scope_for_turn(self, turn, frozen):
        application, records = self.application, self.records
        from .turn_logical_scope import TurnLogicalScope
        logical = TurnLogicalScope(application)
        if frozen is not None:
            return logical.request(frozen)
        with records.begin_read() as transaction:
            reader = TransactionRecords(transaction)
            row = reader.read('v2_turns', turn['id'])
            if row is None or any(row.payload[key] != turn[key] for key in ('thread_id', 'intent', 'user_text')):
                raise RecognitionConflict('turn_logical_scope_changed')
            return logical.read(row, reader=reader)

    def uncommitted_answer_visible(self, request):
        stream_scope_for_turn, application = self.stream_scope_for_turn, self.application
        try:
            if stream_scope_for_turn(None, request) != 'shared':
                return True
            runtime = getattr(application.state, 'ai_runtime', None)
            stops = getattr(runtime, 'product_stops', None)
            factory = getattr(application.state, 'shared_query_factory', None)
            if (stops is None or factory is None or getattr(application.state, 'ai_turn_store', None) is None
                    or stops.cancellation_requested(request['turn_id'])):
                return False
            factory.dispatch(application, request)
        except (RecognitionConflict, SharedProjectError):
            return False
        return True

    def shared_answer_delivery_visible(self, turn):
        application, uncommitted_answer_visible = self.application, self.uncommitted_answer_visible
        store = getattr(application.state, 'ai_turn_store', None)
        request = store.get_request(turn['id']) if store is not None and turn is not None else None
        return (request is not None and request['desired_outcome'] == 'project.answer'
            and uncommitted_answer_visible(request))

    def stream_answer_part(self, turn, frozen=None):
        records, application, documents = self.records, self.application, self.documents
        from ..kernel.route_source_snapshot import native_source_snapshot
        from ..workbench_identity_binding import KIND, capture_identity

        snapshot = native_source_snapshot(records, turn['id'])
        request, bundle = snapshot['request'], snapshot['admission']
        items = [] if bundle is None else [item.payload for item in bundle.items if item.kind == KIND]
        if request is None or frozen is not None and request != frozen or len(items) > 1:
            raise ValueError('invalid_stream_answer_part')
        if not items or items[0].get('parent') is None:
            if turn.get('parent_turn_id') is not None:
                raise ValueError('invalid_stream_answer_part')
            return None
        binding = items[0]
        parent_id, project = binding['parent']['id'], request['scope']['project_id']
        if 'parent_turn_id' in turn and turn['parent_turn_id'] != parent_id:
            raise ValueError('invalid_stream_answer_part')
        current = capture_identity(application, records, documents, project=project, scene=binding['scene'],
            thread_id=turn['thread_id'], turn_id=turn['id'], parent_turn_id=parent_id)
        parent = records.read('v2_turns', parent_id)
        revision = binding['parent']['revision']
        if (parent is None or parent.revision != current['parent']['revision']
                or type(revision) is not int or not 1 <= revision <= parent.revision):
            raise ValueError('invalid_stream_answer_part')
        current['parent']['revision'] = revision
        parts = parent.payload['receipt']['parts']
        if not isinstance(parts, list) or len(parts) != len(current['part_turn_ids']):
            raise ValueError('invalid_stream_answer_part')
        part = parts[current['part']]
        public_text = parse_scope_tag(part['span'])[2]
        instruction = part.get('instruction') or public_text
        if (binding != {**current, 'turn_id': turn['id']}
                or part['intent'] != 'ask' or part['index'] != current['part']
                or part.get('turn_id') not in {None, turn['id']} or part.get('project_id') not in {None, project}
                or not isinstance(instruction, str) or request['input']['text'] != instruction.strip()):
            raise ValueError('invalid_stream_answer_part')
        return request, public_text

    def public_task_stream(self, identity, project, start, *, accepted=None):
        experimental, _read_turn_stream, records, workspace, stream_scope_for_turn, stream_answer_part, uncommitted_answer_visible, view = (
            self.experimental, self.turn_stream_reader, self.records, self.workspace, self.stream_scope_for_turn,
            self.stream_answer_part, self.uncommitted_answer_visible, self.view)
        delivery = experimental.receipt_delivery(project)

        def stream_view(row, *, read_records=None):
            return view(row, read_records=read_records, task_delivery=delivery)

        return _read_turn_stream(records, workspace.query.answer_turns.root, identity, project, start,
            view=stream_view, safe_errors=SAFE_ERRORS, scope_for_turn=stream_scope_for_turn,
            accepted=accepted, project_result=delivery.result, answer_part=stream_answer_part,
            uncommitted_answer_visible=uncommitted_answer_visible)

    def project_for_tag(self, tag, *, rows=None):
        records, = (self.records,)
        projects = {row.object_id: display_name(row.object_id, row.payload["name"])
                    for row in (records.list("v2_projects") if rows is None else rows)}
        projects.setdefault("inbox", "收件箱")
        projects.setdefault("me", "我")
        projects.setdefault("default", DEFAULT_NAME)
        if tag in projects:
            return tag
        if (legacy := project_by_tag(projects, tag)) is not None:
            return legacy
        matches = [identity for identity, name in projects.items() if name == tag]
        if len(matches) > 1:
            raise HTTPException(409, "ambiguous_project_tag")
        if matches:
            return matches[0]
        raise HTTPException(404, "project_tag_not_found")

    def image_attachments(self, item_id, project_id):
        workspace, records = self.workspace, self.records
        from .image_read import uploaded_images, group_entries
        project_id = _project(project_id)
        row = workspace.items.item_for(item_id, project_id)
        if row.payload.get('input_kind') != 'image':
            raise HTTPException(404, 'original_not_found')
        try:
            images = uploaded_images(records, workspace.intake.runtime_root, project_id,
                [{'type': 'original_item', 'id': item_id, 'revision': row.revision, 'project_id': project_id}])
            names = group_entries(records, row.payload)
        except RecognitionError as exc:
            raise HTTPException(409, str(exc)) from None
        return project_id, images, names

    def list_images(self, item_id: str, project_id: str = 'default'):
        image_attachments, records, documents, workspace = (
            self.image_attachments, self.records, self.documents, self.workspace)
        from urllib.parse import urlencode
        from .image_read import image_inference_for_document
        project_id, images, names = image_attachments(item_id, project_id)
        query = urlencode({'project_id': project_id})
        result = {'images': [{'ordinal': image['ordinal'], 'name': entry['name'],
            'url': f'/api/v2/workbench/items/{item_id}/images/{image["ordinal"]}?{query}'}
            for image, entry in zip(images, names)]}
        inference = image_inference_for_document(records, documents, workspace.items.item_for(item_id, project_id))
        if inference is not None:
            result['image_read'] = inference
        return result

    def download_image(self, item_id: str, ordinal: int, project_id: str = 'default'):
        image_attachments, = (self.image_attachments,)
        _, images, names = image_attachments(item_id, project_id)
        if not 1 <= ordinal <= len(images):
            raise HTTPException(404, 'original_not_found')
        return FileResponse(images[ordinal - 1]['identity']['path'], filename=names[ordinal - 1]['name'])

    def threads(self, project_id: str = "default", scope_kind: str | None = None):
        records, application = self.records, self.application
        from .turn_logical_scope import TurnLogicalScope, logical_scope
        if scope_kind is not None:
            try:
                logical_scope(scope_kind)
            except ValueError:
                raise HTTPException(400, 'invalid_scope_kind') from None
        project = _project(project_id)
        rows = records.list_matching("v2_threads", project_id=project)
        if scope_kind is not None:
            scopes = TurnLogicalScope(application)
            turns = records.list_matching('v2_turns', project_id=project)
            selected = {row.payload['thread_id'] for row in turns if scopes.read(row) == scope_kind}
            occupied = {row.payload['thread_id'] for row in turns}
            rows = tuple(row for row in rows if row.object_id in selected
                or scope_kind == 'personal' and row.object_id not in occupied)
        return {"items": [{"id": row.object_id, "title": row.payload["title"], "updated_at": row.payload["updated_at"]}
            for row in sorted(rows, key=lambda row: row.payload["updated_at"], reverse=True)
            if not row.payload.get('parent_turn_id')]}

    async def turn_stream(self, turn_id: str, request: Request, project_id: str = 'default', after: str | None = None):
        public_task_stream, = (self.public_task_stream,)
        from .turn_frames import MAX_SEQUENCE
        project, identity = _project(project_id), _project(turn_id)
        def cursor(value):
            if not isinstance(value, str) or len(value) > 16 or not re.fullmatch(r'0|[1-9][0-9]*', value):
                raise HTTPException(400, 'invalid_stream_cursor')
            result = int(value)
            if result > MAX_SEQUENCE:
                raise HTTPException(400, 'invalid_stream_cursor')
            return result
        header = request.headers.get('last-event-id')
        start = cursor(after) if after is not None else cursor(header) if header is not None else 0
        if header is not None and cursor(header) != start:
            raise HTTPException(400, 'invalid_stream_cursor')
        return public_task_stream(identity, project, start)

    async def thread(self, thread_id: str, project_id: str = "default", scope_kind: str | None = None):
        (application, scoped, records, external_research, instance, research, task_service,
         start_research, experimental, workspace, stream_answer_part, uncommitted_answer_visible, view) = (
            self.application, self.scoped, self.records, self.external_research, self.instance, self.research,
            self.task_service, self.start_research, self.experimental, self.workspace, self.stream_answer_part,
            self.uncommitted_answer_visible, self.view)
        from backend.security.user_context import USER_ACCESS
        from .turn_logical_scope import TurnLogicalScope, logical_scope
        scopes = TurnLogicalScope(application)
        if scope_kind is not None:
            try:
                logical_scope(scope_kind)
            except ValueError:
                raise HTTPException(400, 'invalid_scope_kind') from None
        project = _project(project_id)
        scoped("v2_threads", _project(thread_id), project)
        rows = records.list_matching("v2_turns", project_id=project, thread_id=thread_id)
        if scope_kind is not None:
            rows = tuple(row for row in rows if scopes.read(row) == scope_kind)
        shared_progress = None
        for row in rows:
            if row.payload["intent"] == "do":
                if row.payload["receipt"]["do"].get("executor"):
                    await external_research.advance(row.object_id, observe_only=row.payload.get("instance") != instance)
                    continue
                if row.payload.get('instance') != instance:
                    # 重启后只读原任务，保留未知执行且不重新派发。
                    continue
                if (row.payload["receipt"]["do"].get("kernel_turn_id")
                        and not row.payload["receipt"]["do"].get("task_id")
                        and row.payload["receipt"]["do"].get("state") not in {"done", "partial", "failed", "interrupted", "stopped", "cancelled"}):
                    if scope_kind == 'shared' or scope_kind is None and scopes.read(row) == 'shared':
                        if shared_progress is None:
                            access = USER_ACCESS.get()
                            factory = getattr(application.state, 'shared_query_factory', None)
                            shared_progress = False
                            if access is not None and access.target_user_id == scopes.owner_user_id and factory is not None:
                                try:
                                    with factory.registry.records.begin_read() as central:
                                        factory.registry.authorize(central, access.caller, project)
                                    shared_progress = True
                                except SharedProjectError as error:
                                    if error.status not in {403, 404}:
                                        raise
                        if not shared_progress:
                            await research.advance(row.object_id, observe_stop_only=True)
                            continue
                    await task_service(row.object_id).advance(row.object_id)
                    if records.read("v2_turns", row.object_id).payload["receipt"]["do"].get("state") not in {"done", "partial", "failed", "interrupted", "stopped", "cancelled"}:
                        start_research(row.object_id)
        rows = records.list_matching("v2_turns", project_id=project, thread_id=thread_id)
        if scope_kind is not None:
            rows = tuple(row for row in rows if scopes.read(row) == scope_kind)
        aggregated = {identity for row in rows if row.payload.get('intent') == 'multi'
                      for identity in row.payload['part_turn_ids']}
        task_delivery = experimental.receipt_delivery(project)
        turns = [view(row, task_delivery=task_delivery) for row in rows if row.object_id not in aggregated]
        from ..kernel.receipt_projection import frozen_answer_request
        from .turn_frames import FRAMES, STREAMS, failed_stream_event, frame_text
        saved = {row.object_id for row in rows}
        partial_frames = {row.object_id: row for row in
            records.list_matching(FRAMES, project_id=project, thread_id=thread_id)}
        unpublished = [*partial_frames.values(), *(row for row in
            records.list_matching(STREAMS, project_id=project, thread_id=thread_id)
            if row.object_id not in partial_frames)]
        for frame in unpublished:
            if frame.object_id in saved:
                continue
            turn = frame.payload.get('turn', {})
            if (turn.get('id') != frame.object_id or turn.get('thread_id') != thread_id
                    or turn.get('intent') != 'ask' or not isinstance(turn.get('created_at'), str)):
                continue
            frozen = frozen_answer_request(workspace.query.answer_turns.root, frame.object_id, project,
                question=turn.get('user_text'))
            if frame.object_id in aggregated:
                try:
                    request, public_text = stream_answer_part(turn, frozen)
                    if frozen is None:
                        frozen = frozen_answer_request(workspace.query.answer_turns.root, frame.object_id, project,
                            question=request['input']['text'])
                    if request != frozen or turn['user_text'] not in {public_text, request['input']['text']}:
                        continue
                except (ValueError, KeyError, TypeError, AttributeError, OSError):
                    continue
                turn = {**turn, 'user_text': public_text}
            if frozen is None:
                continue
            has_frames = frame.object_id in partial_frames
            if not has_frames and frame.payload.get('binding') != {
                    'kernel_turn_id': frame.object_id, 'request': frozen}:
                continue
            failure = failed_stream_event(workspace.query.answer_turns.root, frame.object_id,
                frozen, safe_errors=SAFE_ERRORS)
            # 只有真实失败终态可从无正文的已受理流恢复历史，活动流仍沿原交付通道。
            if not has_frames and failure is None:
                continue
            frame_scope = scopes.request(frozen)
            if scope_kind is not None and frame_scope != scope_kind:
                continue
            frame_visible = frame_scope != 'shared' or uncommitted_answer_visible(frozen)
            if not frame_visible and failure is None:
                continue
            try:
                recipe = get('retry', version=(frozen.get('policy_versions') or {}).get('retry', '@1'))
                raw = frame_text(frame.payload) if has_frames and frame_visible else ''
                if raw is None:
                    continue
                partial = recipe({'kind': 'partial_output', 'text': raw})
            except (ValueError, KeyError, TypeError):
                continue
            ask = {'answer': None, **partial, 'citations': [], 'no_match': False,
                'layers': dict.fromkeys((*_ASK_LAYERS.values(), 'persona'), 0),
                'trace': [], 'egress_receipt_id': None, 'model_usage': {}, 'model_cost': None,
                'excluded_sources': [], 'context': _empty_ask_context()}
            if failure is not None:
                ask = {key: value for key, value in ask.items() if key != 'interruption'}
                ask['error'] = failure['code']
            turns.append({**turn, 'scope_kind': frame_scope, 'receipt': {'ask': ask}})
        return {'id': thread_id, 'scope_kind': scope_kind,
            'turns': sorted(task_delivery.turns(turns), key=lambda turn: turn['created_at'])}
