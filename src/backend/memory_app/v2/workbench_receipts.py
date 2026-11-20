"""Receipt projection and durable turn persistence for the workbench."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any
from uuid import uuid4

from fastapi import HTTPException
from core.storage_provider.observability import timed_stage

from ..server_jobs import QuotaError
from ..workspace_contracts import _empty_ask_context, _now, _project
from .intent import parse_scope_tag
from .policies.insight_time import LOCAL, instant, valid
from .task_do import TASK_EXECUTIONS


ITEM_STATES = "v2_workbench_item_states"
_DIVISIONS = ('division', 'experts')
_CONTEXT_SOURCES = ('entries', 'feedback')


def _receipt(turn, intent):
    receipt = turn.get('receipt') if isinstance(turn, Mapping) and turn.get('intent') == intent else None
    value = receipt.get(intent) if isinstance(receipt, Mapping) else None
    return value if isinstance(value, Mapping) else {}


def _parts(turn):
    receipt = turn.get('receipt') if isinstance(turn, Mapping) and turn.get('intent') == 'multi' else None
    parts = receipt.get('parts') if isinstance(receipt, Mapping) else None
    return parts if isinstance(parts, list) else ()


def _has_ask_sources(turn):
    ask = _receipt(turn, 'ask')
    return (ask.get('context') not in (None, _empty_ask_context())
        or any(ask.get(field) for field in ('citations', 'trace', 'egress_receipt_id', 'excluded_sources', 'search', 'elsewhere'))
        or any((ask.get('layers') or {}).values()))


def has_receipt_sources(turn):
    if _has_ask_sources(turn) or any(_has_ask_sources(part) for part in _parts(turn)):
        return True
    task = _receipt(turn, 'do')
    context = task.get('context')
    if isinstance(context, Mapping) and any(key in context for key in _CONTEXT_SOURCES):
        return True
    for field in _DIVISIONS:
        rows = task.get(field)
        if isinstance(rows, (tuple, list)) and any(isinstance(row, Mapping) and row.get('recalled') for row in rows):
            return True
    return False


def _without_ask_sources(turn):
    ask = _receipt(turn, 'ask')
    public = {key: ask[key] for key in ('answer', 'partial', 'interruption', 'error', 'no_match',
        'model_usage', 'model_cost') if key in ask}
    public.update(citations=[], layers=dict.fromkeys(('insight', 'summary', 'note', 'source', 'persona'), 0),
        trace=[], egress_receipt_id=None, excluded_sources=[], context=None, sources_available=False)
    return {**turn, 'receipt': {**turn['receipt'], 'ask': public}}


def _without_sources(turn):
    if turn['intent'] == 'ask':
        return _without_ask_sources(turn)
    if turn['intent'] == 'multi':
        return {**turn, 'receipt': {**turn['receipt'], 'parts': [
            _without_ask_sources(part) if _has_ask_sources(part) else part for part in _parts(turn)]}}
    task = dict(_receipt(turn, 'do'))
    for field in _DIVISIONS:
        if isinstance(task.get(field), (tuple, list)):
            task[field] = [{key: value for key, value in row.items() if key != 'recalled'}
                if isinstance(row, Mapping) and 'recalled' in row else row for row in task[field]]
    if isinstance(task.get('context'), Mapping):
        task['context'] = {key: value for key, value in task['context'].items() if key not in _CONTEXT_SOURCES}
    return {**turn, 'receipt': {**turn['receipt'], 'do': task}}


def persist_workbench_turn(tx, *, turn_id, project, thread_id, cleaned, now, created_at,
                           intent, receipt, item_id, item, instance, run_id, title_prefix,
                           replace_turn, research_state, parent_turn_id=None, route_meta=None, track_item=True):
    """共用原创建写入，完成回执与提交仍由调用方的同一事务负责。"""
    thread = tx.read("v2_threads", thread_id)
    if thread is not None and thread.payload.get("project_id") != project:
        raise HTTPException(404, "workbench_not_found")
    if thread is None:
        tx.put("v2_threads", thread_id, {"project_id": project, "title": cleaned[:40] or item["title"],
            **({'parent_turn_id':parent_turn_id} if parent_turn_id else {}),
            "created_at": now, "updated_at": now}, expected_revision=0)
    else:
        tx.put("v2_threads", thread_id, {**thread.payload, "updated_at": now}, expected_revision=thread.revision)
    saved = tx.put("v2_turns", turn_id, {"project_id": project, "thread_id": thread_id,
        "intent": intent, "user_text": cleaned, "created_at": created_at, "updated_at": now,
        "receipt": receipt, "item_id": item_id, "instance": instance, "run_id": run_id,
        **({'parent_turn_id':parent_turn_id} if parent_turn_id else {}),
        **({'route':route_meta} if route_meta else {}),
        **({"favorite_title_prefix": title_prefix} if title_prefix else {})},
        expected_revision=tx.read("v2_turns", turn_id).revision if replace_turn else 0)
    if intent == "remember" and track_item:
        tx.put(ITEM_STATES, turn_id, {"project_id": project, "item_id": item_id,
            "turn_id": turn_id, "thread_id": thread_id, "state": "processing", "error": None,
            "created_at": now, "updated_at": now}, expected_revision=0)
    if research_state is not None:
        tx.put(TASK_EXECUTIONS, turn_id, research_state, expected_revision=0)
    return saved


_ERRORS = {"processing_failed", "insight_generation_failed", "insight_invalid_output",
    "insight_private_project", "confirmation_failed", "related_retrieval_failed", "interrupted",
    "remote_disabled", "private_project_remote_blocked", "scene_assignment_failed",
    "storage_quota_exceeded", "job_quota_exceeded"}
_ASK_LAYERS = {"L3": "insight", "L2": "summary", "L1": "note", "L0": "source", "inspiration": "inspiration"}


def _validity_label(marker):
    if not valid(marker):
        return None
    start = instant(marker['valid_from']).astimezone(LOCAL).date().isoformat()
    end = instant(marker.get('valid_until'))
    return f'{start} 至 {end.astimezone(LOCAL).date().isoformat()}' if end is not None else f'{start} 起，作答时有效'


def _ask_receipt(plan, chosen, result, egress_receipt_id, egress=None, *, audio_positions=None):
    layers = dict.fromkeys(('insight', 'summary', 'note', 'source', 'persona'), 0)
    if any(candidate['layer'] == 'inspiration' for candidate in chosen):
        layers['inspiration'] = 0
    layers['persona'] = plan.get('profile', {}).get('count', 0)
    for candidate in chosen:
        if candidate.get('situation_pack'):
            layers['situation_pack'] = layers.get('situation_pack', 0) + 1
        else:
            layers[_ASK_LAYERS[candidate["layer"]]] += 1
        layers["persona"] += int(bool(candidate.get("persona")))
    citations = []
    for source in result["sources"]:
        candidate = chosen[source["number"] - 1]
        entry = candidate["entry"]
        layer = _ASK_LAYERS[candidate["layer"]]
        identity = (entry["id"] if layer in {"insight", "inspiration"} else entry["document_id"] if layer in {"summary", "note"}
                    else entry.get("item_id") or entry["source_id"])
        windows = [{**window, 'seconds': audio_positions.citation_seconds(
            candidate, window, source['coordinate_space']) if audio_positions is not None else None}
            for window in source['windows']]
        validity = candidate.get('validity') if layer == 'insight' and candidate.get('temporal') else None
        validity = validity if isinstance(validity, dict) else {}
        validity_label = _validity_label(validity)
        citations.append({"n": source["number"], "layer": layer, "persona": bool(candidate.get("persona")),
            "id": identity, "title": source["title"], "quote": source["excerpt"],
            "locator": {"coordinate_space": source["coordinate_space"], "windows": windows},
            **({'url':candidate['url']} if candidate.get('url') else {}),
            **({"bookshelf": True} if candidate.get("bookshelf") else {}),
            **({"stale": True} if layer == "insight" and candidate.get("stale") is True else {}),
            **({'historical': True} if validity.get('valid_until') else {}),
            **({'validity_label': validity_label} if validity_label else {})})
    context = result.get("context") if not result.get("no_match") else _empty_ask_context()
    if isinstance(context, dict):
        egress = egress or {}
        basis = egress.get('consent_basis', {})
        context = {**context, 'egress': {'model': egress.get('target', {}).get('model'),
            'consent_scope': basis.get('scope'), 'settings_revision': basis.get('settings_revision'),
            'excluded_private': None}}
    if isinstance(context, dict) and plan.get("bookshelf", {}).get("hits"):
        context["bookshelf"] = plan["bookshelf"]
    return {"answer": result["answer"], "citations": citations, "layers": layers,
        "trace": [{**row, "layer": _ASK_LAYERS[row["layer"]]} for row in plan["trace"]],
        "egress_receipt_id": egress_receipt_id, "no_match": result.get("no_match", False),
        "context": context,
        **({key: result[key] for key in ('unverified_claims', 'unverified_claim_spans')}
            if 'unverified_claims' in result else {}),
        "model_usage": result.get("model_usage", {}), "excluded_sources": result.get("excluded_sources", []),
        **({key: result[key] for key in ('partial', 'interruption')} if 'interruption' in result else {})}


def _safe_error(error, fallback):
    if isinstance(error, QuotaError):
        code = str(error)
        return code if code in {"storage_quota_exceeded", "job_quota_exceeded"} else fallback
    code = getattr(error, "detail", None)
    return code if isinstance(code, str) and code in _ERRORS else fallback


def _shared_stopped_ask(ask, *, partial):
    return {'answer': None, 'partial': partial, 'interruption': 'stopped', 'citations': [],
        'layers': dict.fromkeys((*_ASK_LAYERS.values(), 'persona'), 0), 'trace': [], 'egress_receipt_id': None,
        'no_match': False, 'context': None, 'model_usage': ask['model_usage'], 'model_cost': ask.get('model_cost'),
        'excluded_sources': []}


@dataclass(frozen=True)
class WorkbenchReceipts:
    application: Any
    records: Any
    complete_route_example: Any
    project_for_tag: Any
    scoped: Any
    shared_remember: Any

    @timed_stage("persist")
    def save(self, turn_id, receipt, *, run_id):
        records, complete_route_example, application = (
            self.records, self.complete_route_example, self.application)
        with records.begin() as tx:
            row = tx.read("v2_turns", turn_id)
            if row is None or row.payload.get("run_id") != run_id:
                return
            now = _now()
            tx.put("v2_turns", turn_id, {**row.payload, "receipt": receipt, "updated_at": now}, expected_revision=row.revision)
            thread = tx.read("v2_threads", row.payload["thread_id"])
            tx.put("v2_threads", thread.object_id, {**thread.payload, "updated_at": now}, expected_revision=thread.revision)
            remember = receipt.get("remember")
            if remember:
                current = tx.read(ITEM_STATES, turn_id)
                tx.put(ITEM_STATES, turn_id, {"project_id": row.payload["project_id"],
                    "item_id": remember["item_id"], "turn_id": turn_id, "thread_id": thread.object_id,
                    "state": remember["state"], "error": remember["error"], "updated_at": now},
                    expected_revision=current.revision if current else 0)
            tx.commit()
        complete_route_example(turn_id)
        learning = getattr(application.state, 'product_steer_learning', None)
        if learning is not None:
            learning.observe_public(row.payload.get('parent_turn_id') or turn_id)

    def accept_turn(self, tx, body, *, request_key, accepted_at):
        application, project_for_tag, scoped, shared_remember = (
            self.application, self.project_for_tag, self.scoped, self.shared_remember)
        learning = getattr(application.state, 'product_steer_learning', None)
        if learning is None:
            return None
        text = body.get('text', '')
        if not isinstance(text, str) or len(text) > 60000:
            raise HTTPException(400, 'invalid_text')
        project = _project(body.get('project_id', 'default'))
        tag = parse_scope_tag(text)[0]
        if tag:
            project = project_for_tag(tag, rows=tx.list('v2_projects'))
        thread = body.get('thread_id')
        origin = 'outcome_update' if 'context_ids' in body else 'user'
        if '_redo' in body:
            previous = scoped('v2_turns', _project(body['_redo']), project, read=tx.read)
            thread, origin = previous.payload['thread_id'], 'redo'
        if thread is not None:
            thread = _project(thread)
            scoped('v2_threads', thread, project, read=tx.read)
        acceptance = learning.order.reserve(tx, public_id='turn-' + uuid4().hex,
            project_id=project, thread_id=thread or 'thread-' + uuid4().hex,
            body=body, accepted_at=accepted_at, request_key=request_key, origin=origin, new_thread=thread is None)
        shared_remember.reserve(tx, body, request_key, acceptance)
        return acceptance

