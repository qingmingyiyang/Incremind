"""Admit completed drafts through the existing frozen confirmation workflow."""
from __future__ import annotations

import asyncio
from dataclasses import dataclass
import logging
from typing import Any
from uuid import uuid4

from fastapi import HTTPException
from starlette.concurrency import run_in_threadpool

from backend.recognition import RecognitionConflict, WorkScope
from backend.recognition_retrieval import retrieve
from backend.shared.runtime_logging import bind_turn_id
from core.storage_provider.connection_scope import with_connection_scope, create_scoped_task
from core.storage_provider.observability import current_observation, observation_scope

from ..workspace_contracts import _now, _project, _text
from ..workspace_media_url import media_platform
from .favorites import video_url, reuse_video
from .insight_generation import generate_insights
from .insights import insight_view, resolve_insight
from .intent import parse_scope_tag
from .privacy import egress_allowed, is_private_project
from .projects import assign_scene, scene_of
from .share_capture import share_url
from .turn_timings import turn_timing
from .workbench_receipts import _ERRORS, _safe_error


_LOGGER = logging.getLogger(__name__)


def _failure(stage, exc):
    # Provider errors can contain source text or credentials. Never log messages.
    _LOGGER.warning("v2_auto_confirm_failed stage=%s exception_type=%s",
                    stage, type(exc).__name__)


def _inherit_scene(domains, row, project_id):
    document_id = row.payload.get("document_id")
    if not document_id:
        return
    records = domains.items.records
    scene = scene_of(records, "item", row.object_id)
    if scene is None or scene.get("project_id") != project_id:
        return
    document = domains.review.documents.read(document_id)
    if document is None or document.get("project_id") != project_id:
        return
    # Any existing assignment may be a later user choice. Reentry only repairs
    # an absent assignment, avoiding both overrides and extra sidecar revisions.
    assign_scene(records, "document", document_id, project_id, scene["scene"], if_absent=True)


async def process_and_confirm(domains, item_id, project_id, *, on_error=None, on_original=None) -> dict:
    """Process once, confirm once, and recover interrupted admission on reentry."""
    project_id = _project(project_id)
    row = domains.items.item_for(item_id, project_id)
    newly_admitted = row.payload.get('status') != 'confirmed'
    if row.payload.get("status") in {"staged", "failed"}:
        try:
            await domains.intake.process(item_id, {"project_id": project_id})
        except HTTPException as exc:
            # A concurrent processor may have claimed the item after our read.
            # Authorization and other processing errors retain domain semantics.
            if exc.status_code != 409 or exc.detail not in (
                "invalid_item_state", "record_revision_conflict", "processing_run_changed",
            ):
                raise
        finally:
            if on_original is not None:
                on_original()
        row = domains.items.item_for(item_id, project_id)
    if row.payload.get("status") in {"ready", "confirming"}:
        revision = (row.payload.get("reviewed_revision")
                    if row.payload["status"] == "confirming" else row.revision)
        try:
            await domains.review.confirm(item_id, {
                "project_id": project_id, "expected_revision": revision,
            })
        except Exception as exc:
            _failure("confirm", exc)
            if on_error is not None:
                on_error("confirmation_failed")
        row = domains.items.item_for(item_id, project_id)
    if row.payload.get("status") == "confirmed":
        from .stats import record_activity
        if newly_admitted:
            record_activity(domains.items.records, 'remember', project_id, row.object_id,
                            event_id='remember-' + row.object_id)
        try:
            _inherit_scene(domains, row, project_id)
        except Exception as exc:
            _failure("scene", exc)
            if on_error is not None:
                on_error("scene_assignment_failed")
    return domains.items.public_row(row)


@dataclass(frozen=True)
class RememberPipeline:
    application: Any
    records: Any
    workspace: Any
    placement: Any
    documents: Any
    service: Any
    models: Any
    save: Any
    scoped: Any
    original_readiness: Any
    running: Any
    item_locks: Any
    shared_remember: Any
    tasks: Any
    logger: Any
    reminders: Any
    accepted_clock: Any
    accepted_message: Any
    project_for_tag: Any
    instance: Any
    view: Any
    execute_one: Any

    async def prepare_remember(self, body, *, project, turn_id, scene, cleaned, acceptance,
                               parent_turn_id, replace_turn, prepared_reminder, title_prefix,
                               tag, request_key, route_meta, initial_read, remember_stage_created):
        workspace, records, shared_remember, reminders = (
            self.workspace, self.records, self.shared_remember, self.reminders)
        remember_query = remember_binding = None
        if body.get('scope_kind') == 'shared':
            if (acceptance is None or project != acceptance['requested_project_id'] or parent_turn_id is not None
                    or replace_turn is not None or prepared_reminder is not None or title_prefix
                    or tag is not None or any(key in body for key in ('item_id', 'item_ids', 'context_ids', 'continue_from'))):
                raise HTTPException(409, 'shared_intent_not_available')
            cleaned = _text(cleaned, 'text')
            remember_query = shared_remember.query(project)
            item, remember_binding = await shared_remember.capture(remember_query, turn_id=turn_id,
                request_key=request_key, text=cleaned, route=route_meta)
            item_id = item['id']
            receipt = {'remember': {'item_id': item_id, 'title': item['title'], 'state': 'processing',
                'progress': {'done': 2, 'total': 4}, 'document_id': None, 'sources_available': True,
                'verified': False, 'insights': [], 'related': [], 'error': None}}
        elif prepared_reminder is not None:
            if reminders is None:
                raise ValueError('reminder_service_missing')
            item_id, item = None, None
            receipt = {"remember": {"item_id": None, "title": cleaned.splitlines()[0][:80],
                "state": "done", "document_id": None,
                "verified": False, "insights": [], "related": [], "error": None}}
        else:
            item_id = body.get("item_id")
            if item_id is not None:
                _project(item_id)
            if item_id:
                item = workspace.items.item_for(item_id, project, read=initial_read)
                item = workspace.items.public_row(item)
                url = share_url(cleaned)
                if item.get('input_kind') == 'image' and url is not None and media_platform(url) == 'xiaohongshu':
                    try:
                        item = await workspace.intake.bind_link_images(item_id, project, url,
                            expected_revision=item['revision'])
                    except RecognitionConflict:
                        raise HTTPException(409, 'item_revision_conflicted') from None
            else:
                cleaned = _text(cleaned, "text")
                url = share_url(cleaned)
                created = remember_stage_created.for_child(turn_id) if remember_stage_created is not None else None
                binding = ({'stage_created': created, 'created_item_id': created.created_item_id}
                    if created is not None else {})
                item = await (workspace.intake.add_link({"project_id": project, "url": url}, **binding)
                    if url
                    else workspace.intake.add_text({"project_id": project,
                        "text": body['text'] if parent_turn_id else cleaned},
                        preserve_text=bool(parent_turn_id), **binding))
                item_id = item["id"]
            if scene:
                assign_scene(records, "item", item_id, project, scene)
            if parent_turn_id:
                cleaned = body['text']
            receipt = {"remember": {"item_id": item_id, "title": item["title"], "state": "processing",
                "progress": {"done": 1, "total": 4}, "document_id": item.get("document_id"),
                "verified": False, "insights": [], "related": [], "error": None}}
        return cleaned, item, item_id, receipt, remember_query, remember_binding

    def prepare_inspiration(self, *, scope, project, cleaned, scene, tag, placement_version):
        records, service, placement = self.records, self.service, self.placement
        candidate_hint = None
        cleaned = _text(cleaned, "text")
        experience = service.stage_experience(scope=scope, content=cleaned,
            provenance={"kind": "user_statement", "actor": "local-user"})
        candidate = service.propose(scope=scope, content=cleaned, source_experience_ids=[experience])
        if scene:
            assign_scene(records, "candidate", candidate.id, project, scene)
        receipt = {"inspiration": {"insight": insight_view(records, scope, candidate.id, service=service)}}
        if tag is None and placement_version != '@1':
            from dataclasses import asdict
            hint = placement.suggest(cleaned, '', project, policy_version=placement_version)
            if hint is not None:
                candidate_hint = {**asdict(hint), 'source_project_id': project,
                    'candidate_revision': candidate.revision, 'policy_version': placement_version}
                receipt['inspiration']['placement'] = candidate_hint
        item_id = None
        return cleaned, receipt, item_id, candidate, candidate_hint

    async def execute_favorites(self, body, *, replace_turn=None, **part_options):
        (accepted_clock, accepted_message, application, execute_one, instance, models,
         project_for_tag, records, scoped, view, workspace) = (
            self.accepted_clock, self.accepted_message, self.application, self.execute_one, self.instance, self.models,
            self.project_for_tag, self.records, self.scoped, self.view, self.workspace)
        accepted_at = accepted_clock.get() or _now()
        acceptance = accepted_message.get() if replace_turn is None and not part_options.get('parent_turn_id') else None
        tag, scene, cleaned = parse_scope_tag(body.get('text', ''))
        project = project_for_tag(tag) if tag else _project(body.get('project_id', 'default'))
        thread_id = body.get('thread_id') or (acceptance['thread_id'] if acceptance is not None else None)
        if body.get('thread_id'):
            scoped('v2_threads', _project(thread_id), project)
        discovery = getattr(application.state, 'bilibili_favorites_discovery', None)
        if not callable(discovery):
            raise HTTPException(503, 'favorites_discovery_unavailable')
        if not egress_allowed(records, models, project, 'generation'):
            raise HTTPException(409, 'private_project_remote_blocked' if is_private_project(records, project) else 'remote_disabled')
        try:
            found = await run_in_threadpool(discovery, url=cleaned.split()[0], project_id=project)
            if not isinstance(found, (list, tuple)) or not found:
                raise ValueError('favorites_empty')
            urls = list(dict.fromkeys(video_url(value) for value in found))
        except Exception:
            identity = part_options.get('forced_turn_id') or replace_turn or (acceptance['public_id'] if acceptance is not None else 'turn-' + uuid4().hex)
            thread_id, now = thread_id or 'thread-' + uuid4().hex, _now()
            receipt = {'remember': {'item_id': None, 'title': '收藏夹', 'state': 'failed', 'error': 'favorites_discovery_failed',
                'progress': {'done': 0, 'total': 4}, 'document_id': None, 'verified': False, 'insights': [], 'related': []}}
            with records.begin() as tx:
                if tx.read('v2_threads', thread_id) is None:
                    tx.put('v2_threads', thread_id, {'project_id': project, 'title': '收藏夹', 'created_at': now, 'updated_at': now}, expected_revision=0)
                old = tx.read('v2_turns', identity)
                tx.put('v2_turns', identity, {'project_id': project, 'thread_id': thread_id, 'intent': 'remember', 'user_text': body['text'],
                    'created_at': old.payload['created_at'] if old else now, 'updated_at': now, 'receipt': receipt, 'item_id': None,
                    'instance': instance, 'run_id': uuid4().hex,
                    **({'route':part_options['route_meta']} if part_options.get('route_meta') else {}),
                    **({'parent_turn_id':part_options['parent_turn_id']} if part_options.get('parent_turn_id') else {})}, expected_revision=old.revision if old else 0)
                learning = getattr(application.state, 'product_steer_learning', None)
                if learning is not None and old is None and not part_options.get('parent_turn_id'):
                    learning.record_message(tx, public_id=identity, project_id=project, thread_id=thread_id,
                        text=body['text'], accepted_at=accepted_at)
                tx.commit()
            if learning is not None:
                learning.observe_public(part_options.get('parent_turn_id') or identity)
            return {'thread_id': thread_id, 'turn': view(scoped('v2_turns', identity, project))}
        first = None
        for index, url in enumerate(urls[:50]):
            with turn_timing(records, "remember"):
                item_id = await reuse_video(workspace, records, models, project, url)
                text = body['text'] if part_options.get('parent_turn_id') and index == 0 else body['text'].replace(cleaned.split()[0], url, 1)
                options = {**part_options}
                if index:
                    options.update(forced_turn_id=None, request_key=None, message_origin='favorites_expansion')
                    options.pop('route_meta', None)
                result = await execute_one({'project_id': project, 'text': text, 'intent': 'remember', 'item_id': item_id,
                    **({'thread_id': thread_id} if thread_id else {})}, replace_turn=replace_turn if index == 0 else None,
                    title_prefix=f'（共 {len(urls)}，先取 50）' if index == 0 and len(urls) > 50 else '', **options)
            first = first or result
            thread_id = result['thread_id']
        return first

    def related(self, scope, text, insights):
        records, service = self.records, self.service
        own = {row.object_id for insight in insights
            if (row := resolve_insight(records, scope, insight["id"])) is not None}
        entries = []
        for entry in service.retrieval_entries(scope=scope):
            if entry["id"] in own:
                continue
            preference = records.read("recognition_recall_preferences", entry["id"])
            if (preference and preference.payload.get("project_id") == scope.project_id
                    and preference.payload.get("user_id") == scope.user_id
                    and preference.payload.get("state") == "forgotten"):
                continue
            entries.append(entry)
        result = retrieve(scope.project_id, text, entries, limit=3)
        return [{"id": match.id, "text": match.content} for match in result.hits]

    async def process_locked(self, turn_id, project, item_id, run_id):
        (scoped, workspace, records, placement, documents, service, models, save, related,
         original_readiness, running, application, _LOGGER) = (
            self.scoped, self.workspace, self.records, self.placement, self.documents, self.service,
            self.models, self.save, self.related, self.original_readiness, self.running, self.application, self.logger)
        stage = "processing_failed"
        row = scoped("v2_turns", turn_id, project)
        receipt = {"remember": dict(row.payload["receipt"]["remember"])}
        memory = receipt["remember"]
        try:
            admission_errors = []
            await process_and_confirm(workspace, item_id, project, on_error=admission_errors.append,
                on_original=lambda: original_readiness.notify(project, item_id))
            if admission_errors:
                stage = admission_errors[0]
                raise RuntimeError
            item = workspace.items.item_for(item_id, project)
            if item.payload["status"] != "confirmed":
                stage = "processing_failed" if item.payload["status"] == "failed" else "confirmation_failed"
                raise RuntimeError
            memory["document_id"] = item.payload["document_id"]
            memory["progress"] = {"done": 4, "total": 4}
            placement_input = records.read('v2_place_inputs', turn_id)
            automatic = (placement_input is not None and not placement_input.payload['tagged']
                and project == 'default')
            from .document_filings import filing_view
            prior_filing = filing_view(records, memory['document_id'], project)
            already_filed = prior_filing is not None and prior_filing['state'] == 'filed'
            shared_filed = already_filed and prior_filing.get('target_scope_kind') == 'shared'
            if placement_input is not None:
                if placement_input.payload.get('project_id') != project:
                    raise RecognitionConflict('placement_scope_changed')
                # 日常里由模型自动归属，不再另给关键词建议，免得两边说法不一。
                if not automatic and not already_filed:
                    await run_in_threadpool(placement.admit, memory['document_id'], project,
                        tagged=placement_input.payload['tagged'],
                        policy_version=placement_input.payload['policy_version'])
            filed = None
            if shared_filed:
                filed = prior_filing
            elif automatic or already_filed:
                # 没写 #项目 的资料不堆在日常：由模型判断归到已有项目或新建项目（用户 2026-10-08）。
                from .auto_place import auto_file
                filed = await run_in_threadpool(auto_file, records, documents, service, models,
                    project, memory['document_id'], retry_token=run_id)
            if filed is not None:
                # 认识在目标项目里重新提炼，回执照样列出，确认时按 filing 的目标项目；移动可以撤销。
                memory["insights"], memory["related"] = list(filed.get("insights") or []), []
                memory.update(state='failed' if filed.get('error') else 'done', error=filed.get('error'))
            else:
                stage = "insight_generation_failed"
                errors = []
                memory["insights"] = await run_in_threadpool(generate_insights, models, service, documents,
                    project, memory["document_id"], on_error=errors.append, retry_token=run_id,
                    attempt=(turn_id, run_id))
                failure = next((code for code in errors if code in _ERRORS and code != "insight_private_project"), None)
                if failure:
                    stage = failure
                    raise RuntimeError
                save(turn_id, receipt, run_id=run_id)
                stage = "related_retrieval_failed"
                memory["related"] = await run_in_threadpool(related, WorkScope("local-user", project),
                    row.payload["user_text"] or item.payload.get("source_text") or item.payload["title"], memory["insights"])
                memory.update(state="done", error=None)
        except asyncio.CancelledError:
            memory.update(state="failed", error="interrupted")
        except Exception as error:
            memory.update(state="failed", error=_safe_error(error, stage))
            _LOGGER.warning("workbench_failed code=%s", memory["error"])
        finally:
            save(turn_id, receipt, run_id=run_id)
            original_readiness.notify(project, item_id)
            running.discard(turn_id)
            start_index = getattr(application.state, "start_vector_index", None)
            if memory.get("state") == "done" and start_index is not None:
                # 本机向量模式下，新资料不必等下次启动才有向量（用户 2026-10-09）。
                start_index()

    @with_connection_scope
    async def process(self, turn_id, project, item_id, run_id, timing=None, *, shared=False):
        records, item_locks, shared_remember, process_locked = (
            self.records, self.item_locks, self.shared_remember, self.process_locked)
        bind_turn_id(turn_id)
        # 首次提交保留投入观测，重试在同一轮次编号下建立新的观测。
        context = (observation_scope(timing) if timing is not None
                   else turn_timing(records, "remember", turn_id=turn_id))
        with context:
            try:
                async with item_locks.setdefault((project, item_id), asyncio.Lock()):
                    if shared:
                        await shared_remember.run(turn_id, run_id)
                    else:
                        await process_locked(turn_id, project, item_id, run_id)
            finally:
                if timing is not None:
                    timing.finish()

    def start(self, turn_id, project, item_id, run_id, *, shared=False):
        running, process, tasks, original_readiness, _LOGGER = (
            self.running, self.process, self.tasks, self.original_readiness, self.logger)
        running.add(turn_id)
        timing = current_observation()
        if timing is not None:
            timing.defer_finish()
        task = create_scoped_task(process(turn_id, project, item_id, run_id, timing, shared=shared))
        tasks.add(task)
        def finished(completed):
            tasks.discard(completed)
            running.discard(turn_id)
            if not shared:
                original_readiness.notify(project, item_id)
            if not completed.cancelled() and completed.exception() is not None:
                _LOGGER.warning("workbench_failed code=workbench_persistence_failed")
        task.add_done_callback(finished)
