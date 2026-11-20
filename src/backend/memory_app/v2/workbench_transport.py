import asyncio
from dataclasses import dataclass
import json
import re
from time import monotonic
from threading import Lock
from typing import Any
from uuid import uuid4

from fastapi import HTTPException, Request
from starlette.concurrency import run_in_threadpool
from starlette.responses import StreamingResponse
from core.storage_provider.connection_scope import create_scoped_task, with_connection_scope
from starlette.responses import JSONResponse
from backend.shared.runtime_logging import bind_turn_id
from ..workspace_contracts import _json, _project, _text
from .attachments import attachment_ids
from .intent import parse_scope_tag, route_intent
from .policies import get, override
from .task_do import TASK_EXECUTIONS
from .turn_execution import safe_failure


def sse_event(event, value, sequence=None):
    return ('event: ' + event + '\n'
        + (('id: ' + str(sequence) + '\n') if sequence is not None else '')
        + 'data: ' + json.dumps(value, ensure_ascii=False) + '\n\n')


def read_stream_response(snapshot, after, *, sleep=asyncio.sleep, clock=monotonic, project_result=None,
                         uncommitted_visible=None):
    """A read-only subscriber; snapshot must never execute or recover a Turn."""
    initial = snapshot(after)
    async def deliver():
        cursor, state, last_heartbeat = after, initial, clock()
        while True:
            values, finished = state
            for sequence, event, value in values:
                if event in {'delta', 'reset'} and uncommitted_visible is not None:
                    if not await asyncio.to_thread(uncommitted_visible):
                        continue
                if event == 'done' and project_result is not None:
                    value = project_result(value)
                yield sse_event(event, value, sequence)
                if sequence is not None:
                    cursor = sequence
            if finished:
                return
            await sleep(1)
            if clock() - last_heartbeat >= 15:
                yield ': keep-alive\n\n'
                last_heartbeat = clock()
            state = snapshot(cursor)
    return StreamingResponse(deliver(), media_type='text/event-stream',
        headers={'Cache-Control': 'no-store', 'X-Accel-Buffering': 'no'})


def negotiate_turn_response(accept, *, allow_stream):
    """RFC 9110: most specific matching range determines each offer's quality.

    Equal weighted offers prefer the existing JSON representation. A specific
    q=0 exclusion overrides a positive wildcard. Unknown media parameters do
    not match these representations; SSE exposes charset=utf-8.
    """
    if not accept:
        return "json"
    ranges = []
    for entry in accept.split(","):
        parts = [part.strip() for part in entry.split(";")]
        media = parts[0].lower()
        quality, params, after_q = 1.0, {}, False
        for parameter in parts[1:]:
            name, sep, value = parameter.partition("=")
            name, value = name.strip().lower(), value.strip().strip('"').lower()
            if name == "q":
                if not re.fullmatch(r"(?:0(?:\.\d{0,3})?|1(?:\.0{0,3})?)", value):
                    raise HTTPException(400, "invalid_accept_quality")
                quality, after_q = float(value), True
            elif sep and not after_q:
                params[name] = value
        ranges.append((media, quality, params))
    def quality(media, offered_params):
        major = media.split("/", 1)[0]
        matches = []
        for value, weight, params in ranges:
            if value not in {media, major + "/*", "*/*"} or any(offered_params.get(k) != v for k, v in params.items()):
                continue
            specificity = 2 if value == media else 1 if value == major + "/*" else 0
            matches.append(((specificity, len(params)), weight))
        if not matches:
            return 0
        rank = max(item[0] for item in matches)
        return max(weight for spec, weight in matches if spec == rank)
    json_q = quality("application/json", {})
    sse_q = quality("text/event-stream", {"charset": "utf-8"}) if allow_stream else 0
    if max(json_q, sse_q) <= 0:
        raise HTTPException(406, "turn_representation_not_acceptable")
    return "sse" if sse_q > json_q else "json"


class SSEDelivery:
    """Coalesce worker deltas with a bounded delivery queue; detach safely."""
    def __init__(self, records=None, *, project_result=None, uncommitted_visible=None):
        self.loop = asyncio.get_running_loop()
        self.queue = asyncio.Queue(maxsize=4)
        self.lock = Lock()
        self.pending = None
        self.active = True
        self.records = records
        self.project_result = project_result
        self.uncommitted_visible = uncommitted_visible

    def started(self, value):
        if self.project_result is not None:
            value = self.project_result(value)
        self._publish("started", value)

    def delta(self, text, *, sequence=None):
        with self.lock:
            if not self.active:
                return
            part = text.get('part') if isinstance(text, dict) else None
            value = text['text'] if isinstance(text, dict) else text
            batch = self.pending
            if batch is None:
                batch = {'parts': {}, 'sequence': None}
                self.pending = batch
                self._schedule('delta', batch)
            batch['parts'][part] = batch['parts'].get(part, '') + value
            if part is None:
                batch['sequence'] = sequence

    def frame(self, sequence, event, value):
        if event == 'delta':
            self.delta(value if 'part' in value else value['text'], sequence=sequence)
        else:
            self._publish(event, value, sequence=sequence)

    def _publish(self, event, value, *, sequence=None, committed=False):
        with self.lock:
            if not self.active:
                return
            # 控制帧结束当前合并批次，后续正文不能越过它推进游标。
            self.pending = None
            self._schedule(event, value, sequence=sequence, committed=committed)

    def _schedule(self, event, value, *, sequence=None, committed=False):
        def put():
            with self.lock:
                if not self.active:
                    return
                try:
                    self.queue.put_nowait((event, value, sequence, committed))
                except asyncio.QueueFull:
                    # 排完已接纳通知后结束交付，由原持久游标继续读取。
                    self.active, self.pending = False, None
        self.loop.call_soon_threadsafe(put)

    def response(self, execute):
        async def run():
            try:
                result = await (execute(self.started, self.delta, self.frame) if self.records is not None
                    else execute(self.started, self.delta))
                # All thread-safe frame notifications precede the terminal batch.
                await asyncio.sleep(0)
                from .turn_frames import STREAMS
                head = self.records.read(STREAMS, result['turn']['id']) if self.records is not None else None
                terminal = head.payload if head is not None and head.payload.get('terminal') is not None else None
                if terminal is not None:
                    from .turn_frames import stream_status
                    for event in terminal['events']:
                        if event['kind'] == 'reset' and event.get('source') == 'terminal_partial':
                            self._publish('reset', {'text': result['turn']['receipt']['ask']['partial']},
                                sequence=event['sequence'], committed=True)
                        elif (event['kind'] == 'status' and event['state'] in {'completed', 'interrupted'}
                                and event['sequence'] > terminal['terminal'] - 3):
                            self._publish('status', stream_status(event), sequence=event['sequence'])
                self._publish('done', result, sequence=terminal['terminal'] if terminal is not None else None)
            except Exception as error:
                self._publish("error", {"code": safe_failure(error)})
        task = create_scoped_task(run())
        async def deliver():
            started = None
            try:
                while True:
                    if not self.active and self.queue.empty():
                        return
                    try:
                        event, value, sequence, committed = await asyncio.wait_for(self.queue.get(), 15)
                    except TimeoutError:
                        yield ": keep-alive\n\n"
                        continue
                    if event == 'started' and self.uncommitted_visible is not None:
                        started = value.get('turn')
                    if event == "delta":
                        with self.lock:
                            batch = value
                            if self.pending is batch:
                                self.pending = None
                            value, sequence = batch['parts'], batch['sequence']
                        if self.uncommitted_visible is not None and not await asyncio.to_thread(self.uncommitted_visible, started):
                            continue
                        for part, text in value.items():
                            data = {'text':text, **({'part':part} if part is not None else {})}
                            yield sse_event('delta', data, sequence if part is None else None)
                        continue
                    if (event == 'reset' and not committed and self.uncommitted_visible is not None
                            and not await asyncio.to_thread(self.uncommitted_visible, started)):
                        continue
                    if event == 'done' and self.project_result is not None:
                        value = self.project_result(value)
                    yield sse_event(event, value, sequence)
                    if event in {"done", "error"}:
                        break
            finally:
                with self.lock:
                    self.active, self.pending = False, None
                # Cancelling the delivery waiter cannot cancel the shielded service.
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
        return StreamingResponse(deliver(), media_type="text/event-stream",
            headers={"Cache-Control": "no-store", "Vary": "Accept", "X-Accel-Buffering": "no"})


async def routed_response(service, body, key, accept, *, project_result=None, uncommitted_visible=None):
    """Negotiate after owned routing, before any routed part executes."""
    negotiate_turn_response(accept, allow_stream=True)
    loop = asyncio.get_running_loop()
    plan, choice = loop.create_future(), loop.create_future()
    delivery = SSEDelivery(service.records, project_result=project_result, uncommitted_visible=uncommitted_visible)
    async def prepared(intent):
        plan.set_result(intent)
        return await choice
    waiter = create_scoped_task(service.run(body, key, on_started=delivery.started,
        on_delta=delivery.delta, on_plan=prepared, on_frame=delivery.frame))
    try:
        await asyncio.wait({plan, waiter}, return_when=asyncio.FIRST_COMPLETED)
        if plan.done():
            representation = negotiate_turn_response(accept, allow_stream=plan.result() in {'ask', 'multi'})
            choice.set_result(representation)
            result = None
        else:
            result = await waiter
            representation = negotiate_turn_response(accept, allow_stream=result['turn']['intent'] in {'ask', 'multi'})
        if representation == 'sse':
            return delivery.response(lambda *_: asyncio.shield(waiter))
        result = result or await asyncio.shield(waiter)
        if project_result is not None:
            result = project_result(result)
        return JSONResponse(result, headers={'Vary':'Accept', 'Cache-Control':'no-store'})
    except BaseException as error:
        if not choice.done():
            if isinstance(error, HTTPException):
                choice.set_exception(error)
            else:
                # A disconnected client detaches delivery, not accepted work.
                choice.set_result('json')
        waiter.cancel()
        raise


@dataclass(frozen=True)
class WorkbenchRequests:
    application: Any
    records: Any
    workspace: Any
    project_for_tag: Any
    shared_remember: Any
    experimental: Any
    shared_answer_delivery_visible: Any
    executions: Any
    entry_versions: Any
    public_task_stream: Any
    request_memory_identity: Any
    view: Any
    record_stop: Any
    research: Any
    scoped: Any
    running: Any
    start: Any
    favorites_retry_locks: Any
    execute_favorites: Any
    instance: Any
    save: Any

    @with_connection_scope
    async def create(self, request: Request):
        (application, project_for_tag, workspace, shared_remember, experimental,
         shared_answer_delivery_visible, executions, entry_versions, records,
         public_task_stream, request_memory_identity) = (
            self.application, self.project_for_tag, self.workspace, self.shared_remember, self.experimental,
            self.shared_answer_delivery_visible, self.executions, self.entry_versions, self.records,
            self.public_task_stream, self.request_memory_identity)
        body = await _json(request)
        if body.get('scope_kind') == 'shared' and body.get('executor', 'builtin') != 'builtin':
            raise HTTPException(409, 'shared_intent_not_available')
        if body.get('executor', 'builtin') != 'builtin':
            from backend.security.device_identity import server_mode
            host = getattr(application.state, 'external_execution_host', None)
            if server_mode(request) and (host is None or not host.server_available(body['executor'])):
                raise HTTPException(409, 'external_host_isolation_unavailable')
            server = request.scope.get('server')
            if (not isinstance(server, (tuple, list)) or len(server) != 2
                    or server[0] not in {'127.0.0.1', '::1'} or type(server[1]) is not int
                    or not 1 <= server[1] <= 65535):
                raise HTTPException(409, 'external_task_backend_unavailable')
            previous = getattr(application.state, 'external_mcp_backend', tuple(server))
            if previous != tuple(server):
                raise HTTPException(409, 'external_task_backend_unavailable')
            application.state.external_mcp_backend = tuple(server)
        if set(body).difference({"project_id", "scope_kind", "thread_id", "text", "item_id", "item_ids", "intent", "continue_from", "executor", "context_ids"}):
            raise HTTPException(400, "invalid_turn_fields")
        attachment_ids(body)
        from .turn_logical_scope import logical_scope
        try:
            logical_scope(body.get('scope_kind', 'personal'))
        except ValueError:
            raise HTTPException(400, 'invalid_scope_kind') from None
        if 'intent' in body and not isinstance(body['intent'], str):
            raise HTTPException(400, 'invalid_intent')
        if body.get('scope_kind') == 'shared' and getattr(application.state, 'shared_query_factory', None) is None:
            raise HTTPException(409, 'shared_scope_unavailable')
        if body.get('scope_kind') == 'shared' and (body.get('intent') not in {None, 'ask', 'auto', 'do', 'remember'}
                or attachment_ids(body) or 'item_ids' in body):
            raise HTTPException(409, 'shared_intent_not_available')
        if not isinstance(body.get("text", ""), str) or len(body.get("text", "")) > 60000:
            raise HTTPException(400, "invalid_text")
        if body.get('scope_kind') == 'shared' and parse_scope_tag(body.get('text', ''))[0]:
            raise HTTPException(400, 'shared_scope_tag_unsupported')
        project = _project(body.get('project_id', 'default'))
        tag = parse_scope_tag(body.get('text', ''))[0]
        if tag:
            project = project_for_tag(tag)
        for attachment in attachment_ids(body):
            workspace.items.item_for(_project(attachment), project)
        if body.get('executor', 'builtin') != 'builtin' and body.get('intent') != 'do':
            raise HTTPException(400, 'invalid_executor_request')
        key = request.headers.get('idempotency-key')
        if body.get('scope_kind') == 'shared' and body.get('intent') == 'remember':
            if any(field in body for field in ('item_id', 'continue_from', 'context_ids')):
                raise HTTPException(409, 'shared_intent_not_available')
            _text(body.get('text'), 'text')
            shared_remember.validate_key(key)
            shared_remember.query(project)
        task_delivery = experimental.receipt_delivery(project)
        delivery_guard = shared_answer_delivery_visible if body.get('scope_kind') == 'shared' else None
        if body.get('intent') in {None, 'auto'}:
            return await routed_response(executions, body, key, request.headers.get('accept'),
                project_result=task_delivery.result, uncommitted_visible=delivery_guard)
        intent = executions.completed_intent(body, key)
        selections = {} if intent is not None else entry_versions()
        if intent is None:
            with override(**selections):
                intent = body['intent'] if 'intent' in body else get('route')(route_intent, body.get('text', ''), bool(body.get('item_id')))
        representation = negotiate_turn_response(request.headers.get("accept"), allow_stream=intent in {"ask", "do"})
        async def execute_created(on_started=None, on_delta=None, on_frame=None):
            with override(**selections):
                if body.get('executor', 'builtin') != 'builtin':
                    try:
                        with request_memory_identity(request, application.state):
                            result = await executions.run(body, key, on_started=on_started, on_delta=on_delta, on_frame=on_frame)
                    except ValueError as error:
                        if str(error) != 'external_server_identity_unavailable':
                            raise
                        raise HTTPException(409, 'external_host_identity_unavailable') from None
                else:
                    result = await executions.run(body, key, on_started=on_started, on_delta=on_delta, on_frame=on_frame)
                bind_turn_id(result['turn']['id'])
                return result
        if representation == "sse":
            if intent == 'do':
                # 初次执行仍只接纳并启动一次受保护任务，运行回执不作为交付终态。
                result = await execute_created()
                turn = result['turn']
                product = records.read('v2_turns', turn['id'])
                execution = records.read(TASK_EXECUTIONS, turn['id'])
                if product is None or execution is None:
                    raise HTTPException(404, 'workbench_not_found')
                accepted = {'turn': {key: turn[key] for key in
                    ('id', 'thread_id', 'intent', 'user_text', 'created_at')},
                    'request': execution.payload['request']}
                response = public_task_stream(turn['id'], _project(product.payload['project_id']), 0, accepted=accepted)
                response.headers['Vary'] = 'Accept'
                return response
            delivery = SSEDelivery(records, project_result=task_delivery.result, uncommitted_visible=delivery_guard)
            return delivery.response(lambda started, delta, frame: execute_created(started, delta, frame))
        result = await execute_created()
        return JSONResponse(task_delivery.result(result), headers={"Vary": "Accept", "Cache-Control": "no-store"})

    async def stop_turn(self, turn_id: str, body: dict):
        records, view, workspace, application, record_stop, research = (
            self.records, self.view, self.workspace, self.application, self.record_stop, self.research)
        if set(body) != {'project_id'}:
            raise HTTPException(400, 'invalid_turn_fields')
        project, identity = _project(body['project_id']), _project(turn_id)
        product = records.read('v2_turns', identity)
        if (product is not None and product.payload.get('project_id') == project
                and product.payload.get('intent') == 'ask' and view(product)['receipt']['ask'].get('error')):
            raise HTTPException(409, 'turn_finished')
        runtime = await run_in_threadpool(workspace.query.answer_turns._runtime)
        try:
            state, generation = await run_in_threadpool(runtime.product_stops.request, identity, project,
                application.state.ai_turn_runner)
        except ValueError as error:
            if str(error) == 'workbench_not_found':
                raise HTTPException(404, 'workbench_not_found') from None
            if str(error) == 'turn_finished':
                raise HTTPException(409, 'turn_finished') from None
            raise
        if product is not None:
            record_stop(identity, project, generation)
            if state == 'stopped' and product.payload['intent'] == 'do' and not product.payload['receipt']['do'].get('executor'):
                await research.advance(identity, observe_stop_only=True)
        return JSONResponse({'state': state}, status_code=202)

    async def retry(self, turn_id: str, request: Request):
        (scoped, view, running, shared_remember, start, favorites_retry_locks, execute_favorites,
         workspace, records, instance, save) = (
            self.scoped, self.view, self.running, self.shared_remember, self.start, self.favorites_retry_locks,
            self.execute_favorites, self.workspace, self.records, self.instance, self.save)
        body = await _json(request)
        if set(body) != {"project_id"}:
            raise HTTPException(400, "invalid_retry_fields")
        project = _project(body["project_id"])
        row = scoped("v2_turns", _project(turn_id), project)
        current = view(row)
        if row.payload["intent"] != "remember" or current["receipt"]["remember"]["state"] != "failed" or turn_id in running:
            raise HTTPException(409, "turn_not_retryable")
        item_id = row.payload["item_id"]
        if current['scope_kind'] == 'shared':
            saved, run_id = shared_remember.retry(row)
            start(turn_id, project, item_id, run_id, shared=True)
            return view(saved)
        if item_id is None and current['receipt']['remember'].get('error') == 'favorites_discovery_failed':
            async with favorites_retry_locks.setdefault(turn_id, asyncio.Lock()):
                latest = scoped('v2_turns', turn_id, project)
                if latest.payload['receipt']['remember']['state'] != 'failed' or latest.payload['item_id'] is not None:
                    raise HTTPException(409, 'turn_not_retryable')
                result = await execute_favorites({'project_id': project, 'thread_id': latest.payload['thread_id'], 'text': latest.payload['user_text'], 'intent': 'remember'}, replace_turn=turn_id)
                return result['turn']
        workspace.items.item_for(item_id, project)
        run_id = uuid4().hex
        with records.begin() as tx:
            tx.put("v2_turns", turn_id, {**row.payload, "instance": instance, "run_id": run_id}, expected_revision=row.revision)
            tx.commit()
        current["receipt"]["remember"].update(state="processing", error=None)
        save(turn_id, current["receipt"], run_id=run_id)
        start(turn_id, project, item_id, run_id)
        return current
