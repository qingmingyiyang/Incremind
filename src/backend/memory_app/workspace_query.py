"""Project-visible search and single-consumption question previews."""

from __future__ import annotations

import json
import logging
import re
import time
from functools import partial
from .v2.policies import get, override, version
from .v2.policies.compose import evidence_contract_version
from .v2.policies.pipelines import versions_for_turn
from .v2.policies.types import RankInput, ScopeInput
from .v2.policies.scope import prefer_scene_ties, scene_priority
from collections import OrderedDict
from functools import partial
from datetime import datetime, timedelta, timezone
from threading import RLock
from urllib.parse import urlsplit
from uuid import uuid4
from fastapi import HTTPException
from starlette.concurrency import run_in_threadpool
from .model_config import ModelConfigurationError
from .model_billing_errors import model_billing_code, model_billing_status
from .structured_generation import AskOutput
from .answer_proof import REVIEW_KEY, review_messages, review_input_tokens, select_answer_input, quote_answer_messages
from .v2.answer_evidence import EvidenceFirstAskOutput, SourceQuoteExtraction, verified_quote_bundle, answer_response_model, accept_evidence_structure, final_response_model, render_coverage, EvidencePartitionOutput, build_evidence_catalog, build_partition_messages, validate_partition, partition_output_tokens, render_partition, GroundedAnswerOutput, GroundedUsageAnswerOutput, GroundedScopeAnswerOutput, FirstFactsOutput, ReviewedScopeAnswerOutput, FirstReferencedFactsOutput, ReviewedReferencedScopeOutput, FocusedReferencedFactsOutput, FocusedReviewedScopeOutput, ReconstructedReviewedOutput, first_fact_empty, first_fact_partition, validate_first_facts, reviewed_scope_answer, first_facts_output_minimum, grounded_usage_answer, grounded_scope_answer, grounded_output_minimum, grounded_output_limit, render_grounded_answer
from .kernel.answer_turns import ACTIVE_ANSWER, generate_answer
from .kernel.answer_turns import answer_observation
from backend.shared.llm.model_transport import ModelInterrupted
from .context_adapter import ContextSelectionError, format_recognition_content
from .recall_state import is_recall_excluded
from .v2.usage import recall_weight
from .v2.privacy import egress_allowed, external_egress_allowed, is_private_project
from .v2.insights import insight_view
from .v2.projects import scene_of
from .v2.layers import summary_of
from .v2.request_reads import DocumentReadSet
from .v2.indexer import RetrievalIndex, score_text, with_question_vectors
from .v2.ladder import candidate_order, plan_ladder
from .v2.budget import WINDOW_SCAN_CHARS, structured_prompt_overhead, ask_instruction, source_texts as format_source_texts, user_text as _ask_user_text
from backend.recognition import RecognitionError, RecognitionConflict, WorkScope
from backend.memory_app.source_egress import SourceEgressService
from backend.memory_app.document_visibility import LegacyDocumentVisibility
from core.search_and_recall.evidence_windows import EvidenceSelection, EvidenceWindow
from core.storage_provider.observability import stage, current_observation
from .workspace_contracts import _COLLECTION, _project, _text, _now, _ASK_PART_KEYS, _empty_ask_context
from .workspace_generation import _strip_fence
from backend.shared.llm.message_metadata import _estimate_input_tokens


_ASK_LAYERS = {"L3": "insight", "L2": "summary", "L1": "note", "L0": "source", "inspiration": "inspiration"}


def _record_elapsed(name, started):
    # Instrumentation must never interrupt generation or a delivered delta.
    try:
        observation = current_observation()
        if observation is not None:
            observation.mark_elapsed(name, started)
    except Exception:
        logging.getLogger(__name__).warning("timing_elapsed_observer_failed")


def _ask_context(chosen, source_texts, messages, budget, history="", history_count=0, profile=None, part_context=None, *, review_base=None):
    """Attribute the exact sent fragments; schema and framing belong to instructions."""
    if review_base is not None:
        # 来源及历史沿原输入归因，额外审核说明和不可信草稿统一计入指令。
        result = _ask_context(chosen, source_texts, review_base, budget, history, history_count, profile, part_context)
        if not isinstance(budget, dict):
            instruction = next(part for part in result['parts'] if part['key'] == 'instruction')
            instruction['tokens'] += _estimate_input_tokens(messages) - _estimate_input_tokens(review_base)
        return result
    result = _empty_ask_context()
    parts = {part["key"]: part for part in result["parts"]}
    if any(candidate.get('inspiration') for candidate in chosen):
        part = {'key': 'inspiration', 'count': 0, 'tokens': 0}
        result['parts'].append(part)
        parts['inspiration'] = part
    pack_rows = [candidate for candidate in chosen if candidate.get('situation_pack')]
    if pack_rows:
        part = {'key': 'situation_pack', 'count': 0, 'tokens': 0}
        result['parts'].append(part)
        parts['situation_pack'] = part
        result['situation_pack'] = {'id': pack_rows[0]['situation_pack'],
            'members': [{'id': row['id'], 'revision': row['entry']['revision']} for row in pack_rows]}
    counted_messages = [dict(messages[-2]), {"role": "user", "content": _ask_user_text([], "")}]
    previous = _estimate_input_tokens(counted_messages)
    parts["instruction"].update(count=1, tokens=previous)
    if profile and profile.get("text"):
        counted_messages.insert(0, dict(messages[0]))
        estimate = _estimate_input_tokens(counted_messages)
        parts["persona"].update(count=profile["count"], tokens=estimate - previous)
        from .v2.budget import text_tokens
        for item in profile['items']:
            result['entries'].append({'layer':'insight', 'id':item['id'], 'title':item.get('title', '已确认画像'),
                                      'tokens':text_tokens(item['content']), 'persona':True,
                                      **({'stale':True} if item.get('stale') is True else {})})
        previous = estimate
    if part_context:
        counted_messages.insert(1 if profile and profile.get('text') else 0,
            {'role':'user', 'content':part_context['text']})
        estimate = _estimate_input_tokens(counted_messages)
        parts['history'].update(count=len(part_context['originals']) + len(part_context['answers']), tokens=estimate-previous)
        previous = estimate
    if pack_rows:
        index = int(bool(profile and profile.get('text')))
        counted_messages.insert(index, dict(messages[index]))
        estimate = _estimate_input_tokens(counted_messages)
        parts['situation_pack']['tokens'] = estimate - previous
        previous = estimate
    ordinary_texts = []
    for index, candidate in enumerate(chosen, 1):
        key = ('situation_pack' if candidate.get('situation_pack') else
               'persona' if candidate.get('persona') else _ASK_LAYERS[candidate['layer']])
        parts[key]["count"] += 1
        if key == 'situation_pack':
            from .v2.budget import text_tokens
            entry_tokens = text_tokens(candidate['excerpt'])
        else:
            ordinary_texts.append(source_texts[index - 1])
            counted_messages[-1]["content"] = _ask_user_text(ordinary_texts, "")
            estimate = _estimate_input_tokens(counted_messages)
            entry_tokens = estimate - previous
            parts[key]["tokens"] += entry_tokens
            previous = estimate
        layer = _ASK_LAYERS[candidate["layer"]]
        entry = candidate["entry"]
        identity = (entry["id"] if layer in {"insight", "inspiration"} else entry["document_id"] if layer in {"summary", "note"}
                    else entry.get("item_id") or entry["source_id"])
        result["entries"].append({"layer": layer, "id": identity, "title": candidate["title"],
                                  "tokens": entry_tokens, "persona": bool(candidate.get("persona")),
                                  **({'url':candidate['href']} if candidate['kind'] == 'search' else {}),
                                  **({'situation_pack': True, 'object_revision': entry['revision']}
                                     if candidate.get('situation_pack') else {}),
                                  **({'supplemented': True, 'object_revision': entry['revision']}
                                     if candidate.get('supplemented') else {})})
    counted_messages[-1]["content"] = _ask_user_text(ordinary_texts, "", history)
    estimate = _estimate_input_tokens(counted_messages)
    parts["history"].update(count=parts['history']['count'] + history_count,
                            tokens=parts['history']['tokens'] + estimate - previous)
    previous = estimate
    original_estimate = _estimate_input_tokens(messages)
    parts["question"].update(count=1, tokens=original_estimate - previous)
    if isinstance(budget, dict):
        result.update(window=budget["window"], reserve=budget["reserve"])
        # The gateway measured the actual structured/schema-enriched messages.
        # Attribute that additional framing once, instead of inventing another
        # estimate per fragment or counting the user's profile twice.
        parts["instruction"]["tokens"] += budget["estimated_input_tokens"] - original_estimate
    return result


def _recognition_evidence_basis(candidate: dict) -> tuple | None:
    """Compare exact derivations, retaining every evidence and policy revision.

    Only the selected recognition's own ID is irrelevant to budget use. Its
    sources, body, conditions, lifecycle and complete frozen closure must match.
    This is a read-time comparison, never a stored merge or a truth judgement.
    """
    if candidate["kind"] != "recognition":
        return None
    entry, snapshot = candidate["entry"], candidate["snapshot"]
    own, ancestors = None, []
    for node in snapshot["nodes"]:
        if node["type"] == "recognition" and node["id"] == entry["id"]:
            own = {key: value for key, value in node.items() if key != "id"}
        else:
            ancestors.append(node)
    basis = (entry["project_id"], entry["content"], entry["conditions"], entry["source_refs"],
            entry["revision"], entry["status"], entry["authorized"], entry["evidence_eligible"],
            entry.get("source_evidence"), entry.get("source_evidence_complete"),
            snapshot["scope"], own, ancestors)
    return (*basis, candidate['validity']) if candidate.get('time_scope') else basis


def _documents_forgotten(records, document_ids):
    return bool(document_ids) and all(recall_weight(records, "document", identity) == 0 for identity in document_ids)


class WorkspaceQuery:
    def __init__(self, records, documents, source_store, models, service, *, read_only=False, source_index_records=None,
                 profile_owner=None, receipt_records=None, execution_owner=None, origin_admission=None,
                 origin_dispatcher=None, source_readonly=False):
        self.records = records
        self.documents = documents
        self.source_store = source_store
        self.models = models
        self.service = service
        self.profile_owner = self if profile_owner is None else profile_owner
        self.receipt_records = records if receipt_records is None else receipt_records
        self.execution_owner = self if execution_owner is None else execution_owner
        self.origin_admission, self.origin_dispatcher = origin_admission, origin_dispatcher
        self.source_readonly = source_readonly
        self.offline = read_only and not source_readonly
        if origin_admission is not None and (not read_only
                or self.execution_owner is self or self.profile_owner is not self.execution_owner
                or self.models is not self.execution_owner.models
                or self.receipt_records is not self.execution_owner.records):
            raise RecognitionConflict('material_origin_execution_owner_changed')
        self.ask_previews = OrderedDict()
        self.ask_preview_lock = RLock()
        self.retrieval_index = RetrievalIndex(self, read_only=read_only, source_records=source_index_records)
        self.retrieval_index.bootstrap()

    def validate_retrieval_origin(self):
        if self.origin_admission is not None:
            self.origin_admission.validate_execution_owner()
            self.origin_admission.lease.validate(self.origin_admission.registry, self.origin_admission.actor)
            if self.models is not self.origin_admission.application.state.recognition_models:
                raise RecognitionConflict('material_origin_model_owner_changed')

    def cache_namespace(self, namespace):
        if self.origin_admission is None:
            return namespace
        self.validate_retrieval_origin()
        return json.dumps({'namespace': namespace, 'origin': self.origin_admission.lease.payload(),
            'execution': self.origin_admission.personal}, sort_keys=True, ensure_ascii=False)

    def local_reader(self):
        """保持原查询独立，复用相同资料入口建立本机只读查询。"""
        ownership = (dict(profile_owner=self.profile_owner, receipt_records=self.receipt_records,
            execution_owner=self.execution_owner, origin_admission=self.origin_admission,
            origin_dispatcher=self.origin_dispatcher)
            if self.origin_admission is not None else {})
        reader = WorkspaceQuery(self.records, self.documents, self.source_store,
            self.models, self.service, read_only=True,
            source_index_records=self.retrieval_index.source_records, **ownership)
        if self.origin_admission is not None:
            reader.origin_factory = self.origin_factory
            reader.source_namespace = self.source_namespace
            reader.material_owner = self.material_owner
            reader.answer_turns = self.answer_turns
        return reader

    def _query_for_native_request(self, native_request):
        if native_request is None:
            return self
        marked = any(isinstance(ref.get('uri'), str) and ref['uri'].startswith('crp://material-origin/')
            for ref in native_request['input']['refs'])
        if self.origin_admission is None and self.origin_dispatcher is None:
            if marked:
                raise RecognitionConflict('material_origin_dispatcher_unavailable')
            return self
        from .v2.material_origins import ORIGIN_KIND
        store = self.execution_owner.answer_turns.application.state.ai_turn_store
        bundle = store.restore_admission(native_request)
        shared = bundle is not None and any(item.kind == ORIGIN_KIND for item in bundle.items)
        if not shared:
            if marked or self.origin_admission is not None:
                raise RecognitionConflict('material_origin_binding_missing')
            return self
        if not marked:
            raise RecognitionConflict('material_origin_binding_missing')
        if self.origin_admission is not None:
            self.origin_admission.restore(native_request)
            return self
        if self.origin_dispatcher is None:
            raise RecognitionConflict('material_origin_dispatcher_unavailable')
        query = self.origin_dispatcher(native_request)
        if (not isinstance(query, WorkspaceQuery) or query is self or query.execution_owner is not self
                or query.origin_admission is None):
            raise RecognitionConflict('material_origin_execution_owner_changed')
        return query._query_for_native_request(native_request)

    def _validate_material_model_owner(self, models):
        if self.origin_admission is None:
            return
        self.validate_retrieval_origin()
        if models is self.models:
            return
        from .model_config import _AuxiliaryGenerationConfiguration
        if not isinstance(models, _AuxiliaryGenerationConfiguration) or models.owner is not self.models:
            raise RecognitionConflict('material_origin_model_owner_changed')
        models._validate_binding()

    def freeze_materials(self, models, project, materials, *, local_only=False, purpose='generation', native_request=None):
        query = self._query_for_native_request(native_request)
        if query is not self:
            return query.freeze_materials(models, project, materials, local_only=local_only,
                purpose=purpose, native_request=native_request)
        if self.origin_admission is None:
            from .v2.privacy import freeze_turn_materials
            allowed, privacy = freeze_turn_materials(self.records, models, project, materials,
                authority=SourceEgressService(self.records), local_only=local_only, purpose=purpose)
            return allowed, privacy, None
        if native_request is None:
            raise RecognitionConflict('material_origin_binding_missing')
        self._validate_material_model_owner(models)
        from .v2.material_origin_privacy import freeze_origin_materials
        origins = self.origin_admission.restore(native_request)
        qualified = []
        for material in materials:
            owners = [owner for owner in (origins.shared, origins.profile) if owner.project_id == material['project_id']]
            if len(owners) != 1 or material.get('namespace', owners[0].namespace) != owners[0].namespace:
                raise RecognitionConflict('material_origin_scope_changed')
            qualified.append({**material, 'namespace': owners[0].namespace})
        return freeze_origin_materials(origins, models, project, qualified, local_only=local_only, purpose=purpose)

    def query_entries(self, project_id: str, *, selected: list[dict] | None = None, prepared=None) -> list[dict]:
        """Use current shared Documents and published Sources for both search and ask."""
        selected_documents = None if selected is None else {
            entry["id"] for entry in selected if entry["kind"] == "document"}
        selected_sources = None if selected is None else {
            entry["id"] for entry in selected if entry["kind"] == "source"}
        visibility = LegacyDocumentVisibility.from_repository(
            self.documents, project_id=project_id, document_ids=None if selected_sources else selected_documents,
            metadata_only=True)
        pending_sources = visibility.pending_sources
        item_rows = (prepared.items.values() if prepared is not None else
                    self.records.list_matching(_COLLECTION, project_id=project_id, status="confirmed")
                     if selected_documents is None else
                     (row for document_id in selected_documents for row in self.records.list_matching(
                         _COLLECTION, project_id=project_id, status="confirmed", document_id=document_id)))
        confirmed = {str(row.payload["document_id"]): row for row in item_rows if row.payload.get("document_id")}
        # A selected source still needs archive/link visibility across documents;
        # document-only revalidation reads only its frozen IDs and current bodies.
        all_documents = (tuple(prepared.documents.values()) if prepared is not None else
                         tuple(DocumentReadSet.load(self.records, self.documents, project_id,
                               metadata_only=True).documents.values()) if selected_sources else
                         self.documents.list(include_archived=True)
                         if selected_documents is None or selected_sources else
                         tuple(document for identity in selected_documents
                               if (document := self.documents.read(identity)) is not None))
        entries = []
        linked_sources = set()
        archived_sources = {
            str(ref["source_id"])
            for document in all_documents
            if document.get("project_id") == project_id and document.get("status") == "archived"
            for ref in document.get("source_refs", [])
            if isinstance(ref, dict) and isinstance(ref.get("source_id"), str)
        }
        for document in all_documents:
            if (document.get("project_id") != project_id or document.get("status") == "archived"
                    or not visibility.allows(document)):
                continue
            document_id = str(document["id"])
            for ref in document.get("source_refs", []):
                if isinstance(ref, dict) and isinstance(ref.get("source_id"), str):
                    linked_sources.add(ref["source_id"])
            if selected_documents is not None and document_id not in selected_documents:
                continue
            markdown = prepared.markdown.get(document_id) if prepared is not None else self.documents.markdown(document_id)
            if markdown is None:
                continue
            item_row = confirmed.get(document_id)
            original = str(item_row.payload.get("source_text") or "") if item_row else ""
            entries.append({
                "kind": "document", "id": document_id, "document_id": document_id,
                "item_id": item_row.object_id if item_row else None,
                "citation_id": item_row.object_id if item_row else document_id,
                "title": str(document.get("title") or document_id),
                "content": markdown + ("\n原文摘录：\n" + original if original else ""),
                "href": f"#view=rebuild-library-overview&project_id={project_id}&item_id={document_id}&action=inspect",
                "revision": int(document["revision"]),
                "item_revision": item_row.revision if item_row else None,
            })
        sources = (self.source_store.list("sources") if selected_sources is None else
                   (source for identity in selected_sources
                    if (source := self.source_store.read("sources", identity)) is not None))
        for source in sources:
            from backend.recognition.material_logical_scope import material_scope_visible
            source_id = str(source.get("id") or "")
            if (not source_id or source.get("project_id", "default") != project_id
                    or not material_scope_visible(self.records, material_type='original_source', identity=source_id,
                        project_id=project_id, namespace_id=self.documents.namespace_id)
                    or source_id in pending_sources
                    or (source_id in archived_sources and source_id not in linked_sources)
                    or (source_id in linked_sources and source.get("identity_method") == "workspace_confirmation")):
                continue
            metadata = source.get("metadata")
            content = (metadata.get("content_snapshot") or metadata.get("content") or "") if isinstance(metadata, dict) else ""
            if not isinstance(content, str) or not content.strip():
                continue
            entries.append({
                "kind": "source", "id": source_id, "source_id": source_id,
                "title": str(source.get("title") or source_id), "content": content,
                "href": f"#view=rebuild-library-overview&project_id={project_id}&item_id={source_id}&action=inspect",
                "revision": self.source_store.revision("sources", source_id),
            })
        return entries

    def search(self, project_id: str = "default", q: str = ""):
        project_id = _project(project_id)
        query = q.strip().casefold()
        if not query or len(query) > 200:
            raise HTTPException(400, "invalid_query")
        items = []
        for entry in self.query_entries(project_id):
            if query not in (entry["title"] + " " + entry["content"]).casefold():
                continue
            selection = score_text(entry["content"], q, title=entry["title"],
                                                max_chars=280, max_windows=1)
            windows = [{"start": window.start, "end": window.end} for window in selection.windows]
            items.append({key: value for key, value in entry.items() if key != "content"} | {
                "snippet": selection.excerpt, "windows": windows,
                "start": windows[0]["start"] if windows else 0,
                "end": windows[0]["end"] if windows else 0,
                "match_in": selection.match_in,
                "coordinate_space": "workspace_query_content_v1",
            })
            if len(items) >= 50:
                break
        return {"items": items}

    def freeze_answer_privacy(self, project, *, local_only):
        if self.origin_admission is not None:
            self._validate_material_model_owner(self.models)
            from .v2.material_origin_admission import BoundMaterialOrigins
            from .v2.material_origin_privacy import freeze_origin_materials
            origins = BoundMaterialOrigins(self.origin_admission, self.origin_admission.lease, {})
            return freeze_origin_materials(origins, self.models, project, [], local_only=local_only)[1]
        from .v2.privacy import freeze_turn_materials
        _, privacy = freeze_turn_materials(self.records, self.models, project, (),
            authority=SourceEgressService(self.records), local_only=local_only)
        return privacy

    def validate_answer_request(self, models, request):
        query = self._query_for_native_request(request)
        if query is not self:
            return query.validate_answer_request(models, request)
        from .v2.turn_requests import validate_frozen_inputs
        if self.origin_admission is None:
            validate_frozen_inputs(self.records, models, request, query=self)
        else:
            from .v2.material_origin_privacy import validate_origin_privacy
            from .v2.part_context import validate_bound_context
            self._validate_material_model_owner(models)
            origins = self.origin_admission.restore(request)
            validate_origin_privacy(origins, models, request['scope']['project_id'], request['privacy'])
            validate_bound_context(self.execution_owner.records, models, request, self)
        constraints = getattr(self, 'project_constraint_input', None)
        if constraints is not None:
            constraints.validate(request)

    def prepare_model_material_proof(self, models, request, logical_invocation, messages, *, invocation_key=None):
        query = self._query_for_native_request(request)
        if query is not self:
            return query.prepare_model_material_proof(models, request, logical_invocation, messages,
                invocation_key=invocation_key)
        if self.origin_admission is None:
            return None
        self._validate_material_model_owner(models)
        from .v2.model_material_coverage import build_primary_material_proof
        return build_primary_material_proof(self, request, logical_invocation, messages, invocation_key=invocation_key)

    def validate_model_material_proof(self, models, material_proof, *, native_request, messages,
            logical_invocation=None, input_ref=None, invocation_key=None):
        query = self._query_for_native_request(native_request)
        if query is not self:
            return query.validate_model_material_proof(models, material_proof, native_request=native_request,
                messages=messages, logical_invocation=logical_invocation, input_ref=input_ref, invocation_key=invocation_key)
        if self.origin_admission is None:
            if material_proof is not None:
                raise RecognitionConflict('material_origin_binding_missing')
            return
        from .v2.model_material_coverage import validate_primary_material_proof
        validate_primary_material_proof(self, models, material_proof, native_request=native_request,
            messages=messages, logical_invocation=logical_invocation, input_ref=input_ref, invocation_key=invocation_key)

    def ask_target(self) -> dict:
        narrow = getattr(self.models, 'public_for_purpose', None)
        lock = getattr(self.models, '_lock', None)
        mode_reader = getattr(self.models, 'generation_mode', None)
        if callable(narrow) and lock is not None and callable(mode_reader):
            # 与旧完整投影相同的一把锁内冻结用途及模式，不跨调用保留授权。
            with lock:
                generation = narrow('generation')
                mode = mode_reader()
        else:
            public = getattr(self.models, "public", None)
            settings = public() if callable(public) else {}
            generation = settings.get("generation", {}) if isinstance(settings, dict) else {}
            mode = settings.get("generation_mode", {}) if isinstance(settings, dict) else {}
        generation = generation if isinstance(generation, dict) else {}
        mode = mode if isinstance(mode, dict) else {}
        base_url = str(generation.get("base_url") or "")
        try:
            host = urlsplit(base_url).hostname
        except ValueError:
            host = None
        # An unrecognised nonempty endpoint is never treated as safe local use.
        location = "local" if not base_url or host in {"localhost", "127.0.0.1", "::1"} else "remote"
        return {
            "provider": generation.get("provider") or "local",
            "base_url": base_url,
            "model": generation.get("model") or "",
            "revision": generation.get("revision") or 0,
            "mode_revision": mode.get("revision") or 0,
            "execution_location": location,
            **({"subscription_binding": generation["subscription_binding"]} if generation.get("subscription_binding") else {}),
            **({'server_model_binding': dict(generation['server_model_binding'])}
               if generation.get('server_model_binding') is not None else {}),
        }

    @with_question_vectors
    def collect_candidates(self, project_id: str, question: str, *, scene=None, situation=None, local_only=False,
                           rank_reference=None, external_client=None, external_authority=None) -> dict:
        if type(local_only) is not bool:
            raise ValueError('local_only_must_be_bool')
        if local_only and not self.retrieval_index.read_only:
            raise ValueError('local_coverage_requires_readonly_index')
        if external_authority is not None and (not callable(external_authority)
                or external_client is None or self.origin_admission is None):
            raise RecognitionError('external_agent_remote_blocked')
        def validate_external():
            allowed = external_egress_allowed if external_authority is None else external_authority
            if external_client is not None and not allowed(self.records, project_id, external_client):
                raise RecognitionError('external_agent_remote_blocked')
        validate_external()
        selections = versions_for_turn('project.answer' if external_client is None else 'external.context')
        entrypoint = partial(self._collect_candidates, local_only=local_only,
            rank_reference=rank_reference, external_client=external_client, external_authority=external_authority)
        with override(**selections), stage("build_entries"):
            result = get('retrieve')(entrypoint, project_id, question, scene=scene,
                                     **({'situation': situation} if situation is not None else {}))
        validate_external()
        return {**result, 'policy_versions': selections}

    @with_question_vectors
    def collect_initial_candidates(self, project_id, question, *, scene=None, policy_versions=None):
        """Candidate-only upper-layer probe through the existing retrieval owner."""
        selections = policy_versions or versions_for_turn('project.answer')
        with override(**selections), stage('build_entries'):
            policy = get('retrieve')
            if not getattr(policy, 'initial_memory_probe', False):
                raise ValueError('initial_memory_policy_required')
            layers = policy(None, operation='initial_layers')
            result = policy(partial(self._collect_candidates, only_layers=layers),
                            project_id, question, scene=scene)
        return {**result, 'policy_versions': selections,
                '_initial_binding': {'project': project_id, 'question': question, 'scene': scene}}

    def validate_initial_candidates(self, project_id, question, initial, *, scene=None):
        """A request-local cached probe retains the same current source/scene authority."""
        if initial.get('_initial_binding') != {'project': project_id, 'question': question, 'scene': scene}:
            raise RecognitionConflict('initial_memory_binding_changed')
        rows = initial['candidates']
        self.validate_ask_plan({'project_id': project_id, 'scope': WorkScope('local-user', project_id),
                               'target': self.ask_target(), 'chosen': rows})
        from .v2.reranking import _validate_scene
        scope_policy = get('scope', version=initial['policy_versions']['scope'])
        documents = (self.records.list_matching('documents', project_id=project_id)
                     if any(row['kind'] == 'source' for row in rows) else ())
        for row in rows:
            _validate_scene(self, project_id, scene, row, scope_policy, documents)

    @with_question_vectors
    def collect_initial_remainder(self, project_id, question, initial, *, scene=None):
        """Complete an unchanged probe query at L0 without recollecting its upper layers."""
        self.validate_initial_candidates(project_id, question, initial, scene=scene)
        selections = initial['policy_versions']
        with override(**selections), stage('build_entries'):
            policy = get('retrieve')
            if not getattr(policy, 'initial_memory_probe', False):
                raise ValueError('initial_memory_policy_required')
            lower = policy(partial(self._collect_candidates, only_layers=('L0',),
                                   rank_reference=initial.get('rank_reference')),
                           project_id, question, scene=scene)
            from .v2.multi_query import fuse_candidates
            candidates = fuse_candidates([initial['candidates'], lower['candidates']])
        return {**initial, 'candidates': candidates,
                'excluded_sources': [*initial['excluded_sources'], *lower['excluded_sources']][:20]}

    @with_question_vectors
    def collect_lower_candidates(self, project_id: str, question: str, *, scene=None,
                                 policy_versions=None, time_scope=None, time_documents=None,
                                 time_candidates=(), rank_reference=None) -> dict:
        """Reuse the real collector, limiting work to the two unfinished layers."""
        selections = policy_versions or versions_for_turn('project.answer')
        with override(**selections), stage("build_entries"):
            result = self._collect_candidates(project_id, question, scene=scene, only_layers=('L1', 'L0'),
                rank_reference=rank_reference)
            if time_scope:
                scope = WorkScope('local-user', project_id)
                if any(row['layer'] != 'L3' or row['kind'] != 'recognition' or row['scope'] != scope
                       or not get('scope')(ScopeInput(scene, row['scene'])) for row in time_candidates):
                    raise RecognitionError('drilldown_time_basis_outside_scope')
                # These frozen owners qualify document history only. They are
                # validated by ID, never recollected or included in RRF votes.
                self.validate_ask_plan({'project_id': project_id, 'scope': scope,
                    'target': self.ask_target(), 'chosen': time_candidates})
                qualified = self.filter_time_candidates([*time_candidates, *result['candidates']],
                    time_scope, time_documents or {})
                result['candidates'] = [row for row in qualified if row['layer'] in {'L1', 'L0'}]
                result.update(time_scope=time_scope, time_documents=time_documents or {})
        return {**result, 'policy_versions': selections}

    def filter_time_candidates(self, candidates, time_scope, time_documents, *, apply_angle_rank=True):
        """Use the same frozen date meaning for variants and authorized bookshelf evidence."""
        if time_scope is None:
            return candidates
        from .v2.insight_validity import read_validity, COLLECTION
        prepared = []
        for row in candidates:
            if row['kind'] == 'recognition':
                marker = self.records.read(COLLECTION, row['id'])
                row = {**row, 'validity': read_validity(self.records, row['id']) or {},
                    'validity_revision': marker.revision if marker else 0,
                    'time_match_score': getattr(get('rank'), 'rescore', lambda score, candidate: score)(
                        score_text(row['entry']['content'], time_scope['query'], max_chars=1800).score, row)}
            elif row.get('sort_time') is None:
                record = self.records.read('documents', row['entry']['id']) if row['kind'] == 'document' else None
                if record:
                    row = {**row, 'sort_time': record.payload.get('created_at')}
            prepared.append(row)
        qualified = get('retrieve')(None, prepared, time_scope, time_documents, operation='time_candidates')
        angle_bonus = getattr(get('rank'), 'angle_bonus', None)
        if angle_bonus is not None and apply_angle_rank:
            qualified = [{**row, 'score': angle_bonus(row['score'], matched=True, exact=False)}
                         if row['kind'] == 'recognition' and row.get('_angle_rank_matched') else row for row in qualified]
        return qualified

    def _collect_candidates(self, project_id: str, question: str, *, scene=None, method_query=None, situation=None,
                            time_query=None, local_only=False, rank_reference=None, only_layers=None,
                            external_client=None, external_authority=None) -> dict:
        if local_only and not self.retrieval_index.read_only:
            raise ValueError('local_coverage_requires_readonly_index')
        scope = WorkScope("local-user", project_id)
        rank_policy = get('rank')
        angle_bonus = getattr(rank_policy, 'angle_bonus', None) if external_client is None else None
        topic_policy = getattr(rank_policy, 'topic_grouping', None) if external_client is None else None
        angles, topic_entries, exact_documents = (), [], set()
        original_question = question
        if angle_bonus is not None:
            from .v2.project_angles import active_angles
            from .v2.policies.angle_route import section_matches
            angles = get('angle_route', version=rank_policy.angle_route_version)(
                question, active_angles(self.records, project_id))
        if callable(getattr(rank_policy, 'decorate', None)):
            from .v2.insight_validity import now
            rank_reference = rank_reference or now()
        else:
            rank_reference = None
        time_scope = None
        if time_query is not None:
            from .v2.insight_validity import now
            time_scope = get('retrieve')(None, time_query, rank_reference or now(), operation='time')
            if time_scope:
                question = time_scope['query']
        fields = self.retrieval_index.fields(project_id, question, scene=scene)
        authority = SourceEgressService(self.records)
        dynamic_policy = get('ladder') if callable(getattr(get('ladder'), 'demand', None)) else None
        dynamic_budget = self.ask_budget()[1] if dynamic_policy is not None else None
        candidates, methods = [], []
        excluded = []
        entries, prepared, indexed_documents, indexed_sources, indexed_originals = self.retrieval_index.indexed_entries(project_id)
        from .v2.outcomes import hidden_outcome_ids
        hidden = hidden_outcome_ids(self.records, project_id)
        entries = [entry for entry in entries if entry['kind'] != 'document' or entry['id'] not in hidden]
        if not local_only and is_private_project(self.records, project_id):
            entries = []
        source_documents = {}
        documents_by_id = {identity: document for identity, document in prepared.documents.items()
                           if document.get('status') != 'archived'}
        for document in documents_by_id.values():
            if document.get("project_id") != project_id:
                continue
            assignment = scene_of(self.records, "document", document["id"])
            assigned = assignment["scene"] if assignment and assignment.get("project_id") == project_id else None
            for ref in document.get("source_refs", []):
                if isinstance(ref, dict) and ref.get("source_id"):
                    source_documents.setdefault(ref["source_id"], []).append((document["id"], assigned))
        for entry in entries:
            try:
                snapshot = self.original_snapshot(scope,entry,authority)
                if snapshot is not None and not local_only:
                    authority.require(snapshot,"generation")
            except RecognitionError:
                excluded.append({"type":entry["kind"],"id":entry["id"],"revision":entry["revision"],
                                 "reason":"source_unavailable" if local_only else "private"})
                continue
            assignment = scene_of(self.records, "document", entry["id"]) if entry["kind"] == "document" else None
            if assignment is None and entry.get("item_id"):
                assignment = scene_of(self.records, "item", entry["item_id"])
            linked = sorted(source_documents.get(entry["id"], [])) if entry["kind"] == "source" else []
            if scene is not None:
                linked = [(identity, assigned) for identity, assigned in linked if get('scope')(ScopeInput(scene, assigned))]
                # A source linked only to sibling documents is not project-level material.
                if entry["kind"] == "source" and source_documents.get(entry["id"]) and not linked:
                    continue
                linked.sort(key=lambda value: (scene_priority(ScopeInput(scene, value[1]), get('scope')), value[0]))
            recall_documents = [entry["id"]] if entry["kind"] == "document" else [identity for identity, _ in linked]
            if _documents_forgotten(self.records, recall_documents):
                continue
            assigned_scene = (assignment["scene"] if assignment and assignment.get("project_id") == project_id
                              else linked[0][1] if linked else None)
            if not get('scope')(ScopeInput(scene, assigned_scene)):
                continue
            spans = []
            sort_times = {}
            context_summary = ""
            if entry["kind"] == "document":
                if topic_policy is not None and snapshot is not None and not local_only:
                    topic_entries.append((entry, scope, snapshot))
                document = documents_by_id[entry["id"]]
                sort_times.update(L1=document.get("updated_at") or document.get("created_at"),
                                  L2=document.get("updated_at") or document.get("created_at"))
                projection = indexed_documents[entry['id']]
                context_summary = projection['summary']
                spans.extend((span['layer'], span['start'], span['end'], 'document_markdown_v1',
                              tuple(EvidenceWindow(**value) for value in span['chunks']))
                             for span in projection['spans'])
                if entry.get("item_id"):
                    item = prepared.items.get(entry["item_id"])
                    original = indexed_originals.get(entry['item_id'])
                    sort_times["L0"] = item.payload.get("created_at") if item else None
                    if original and original['length']:
                        spans.append(('L0', 0, original['length'], 'workspace_source_text_v1',
                                      tuple(EvidenceWindow(**value) for value in original['chunks'])))
            else:
                source = next((value for value in indexed_sources if value['source_id'] == entry['id']), None)
                sort_times["L0"] = source.get("created_at") if source else None
                spans.append(('L0', 0, source['length'], 'source_content_v1',
                              tuple(EvidenceWindow(**value) for value in source['chunks'])))
            retrieval_summary = fields.context_summary(entry, context_summary)
            from .v2.shared_vector_keys import contextual_cache_prefix
            context_prefix = contextual_cache_prefix(context_summary, retrieval_summary)
            exact_fields = (fields.exact_fields(entry, question=original_question)
                            if entry['kind'] == 'document' and entry.get('item_id') else ())
            layers = {}
            layer_vectors = {}
            layer_discovery = {}
            current = hydrated = None
            def current_text(coordinates):
                if coordinates == 'document_markdown_v1':
                    return hydrated.markdown[entry['id']]
                if coordinates == 'workspace_source_text_v1':
                    item = hydrated.items.get(entry['item_id'])
                    return str(item.payload.get('source_text') or '') if item else ''
                return current['content']
            chunk_inventory = [(layer, slot, chunks) for slot, (layer, _, _, _, chunks) in enumerate(spans)
                               if layer != 'L2']
            for span_slot, (layer, start, end, coordinates, chunks) in enumerate(spans):
                if only_layers is not None and layer not in only_layers:
                    continue
                vectors = {}
                literal_selection = None
                exact_selection = (fields.exact_original(entry, exact_fields, chunks, max_chars=WINDOW_SCAN_CHARS)
                    if exact_fields and coordinates == 'workspace_source_text_v1' else None)
                if (getattr(get('retrieve'), 'raw_evidence_probe', False)
                        and entry['kind'] == 'source' and layer == 'L0'
                        and coordinates == 'source_content_v1' and start == 0
                        and 0 < end <= WINDOW_SCAN_CHARS):
                    # Plain copular notes need not start with the entity name.
                    # Retain complete related originals under the new candidate;
                    # only the aggregate contract establishes literal support.
                    # Keep the default dialogue ownership ladder unchanged.
                    if current is None:
                        current, hydrated = self.retrieval_index.hydrate(project_id, entry)
                    if current is not None and all(current.get(key) == entry.get(key)
                            for key in ('revision', 'item_revision', 'title', 'item_id')):
                        body = current_text(coordinates)
                        if len(body) == end:
                            from .v2.raw_answer import parse_question
                            request = parse_question(question)
                            # Discovery is relevance, not sufficiency. Retain
                            # all same-subject/property records, including
                            # exceptions, conflicts and unparsed qualifiers.
                            # The aggregate contract must decide admission.
                            if (request is not None and request['subject'] in body
                                    and request['predicate'] in body):
                                literal_selection = EvidenceSelection(
                                    (EvidenceWindow(0, end, body),), body, 1, 'content')
                if literal_selection is not None:
                    selection = literal_selection
                elif layer == "L2" and dynamic_policy is None:
                    selection = fields.text(context_summary,
                        title=entry["title"], max_chars=WINDOW_SCAN_CHARS)
                else:
                    vectors = {}
                    with stage("vector"):
                        if layer != 'L2' and not local_only and external_client is None:
                            vectors = fields.chunk_vectors(entry, scope, snapshot, chunks,
                                layer=layer, span_start=start, span_slot=span_slot,
                                summary=retrieval_summary, chunk_inventory=chunk_inventory, context_prefix=context_prefix)
                    # An optional provider can fail, but changed privacy never
                    # becomes permission to return the old lexical material.
                    if not local_only and is_private_project(self.records, project_id):
                        layers.clear()
                        break
                    if snapshot is not None:
                        try:
                            authority.validate_snapshot(scope, snapshot)
                            if not local_only:
                                authority.require(snapshot, "generation")
                        except RecognitionError:
                            layers.clear()
                            break
                    with stage("keyword"):
                        if dynamic_policy is None:
                            selection = fields.indexed_chunks(end-start,
                                title=entry["title"], summary=retrieval_summary, chunks=chunks,
                                vector_scores=vectors, max_chars=WINDOW_SCAN_CHARS)
                        else:
                            from .v2.budget import text_tokens
                            # 摘要投影没有分块；原摘要本身就是其唯一真实种子。
                            seeds = chunks or ((EvidenceWindow(0, end-start, context_summary),)
                                if layer == 'L2' and end > start else ())
                            if exact_selection is not None and text_tokens(exact_selection.excerpt) > dynamic_budget:
                                exact_selection = None
                            if not dynamic_policy.seed_order(seeds, question, entry['title'], retrieval_summary, vectors):
                                if exact_selection is None:
                                    continue
                                selection = exact_selection
                            else:
                                if current is None:
                                    current, hydrated = self.retrieval_index.hydrate(project_id, entry)
                                    if current is None or any(current.get(key) != entry.get(key) for key in
                                            ('revision', 'item_revision', 'title', 'item_id')):
                                        self.retrieval_index.schedule(entry['kind'], entry['id'])
                                        layers.clear()
                                        break
                                # 层边界来自既有投影，先切真实父正文，再恢复全局坐标。
                                parent = current_text(coordinates)[start:end]
                                if getattr(dynamic_policy, 'bounded_discovery', False):
                                    from .v2.policies.ladder import discover_chains_v14
                                    layer_discovery.setdefault(layer, []).extend(discover_chains_v14(
                                        parent, question, seeds, vectors, title=entry['title'], summary=retrieval_summary,
                                        offset=start, span_slot=span_slot))
                                selection = fields.dynamic_chunks(parent, title=entry['title'],
                                    summary=retrieval_summary, chunks=seeds, vector_scores=vectors,
                                    admission=lambda value: text_tokens(value.excerpt) <= dynamic_budget)
                if not selection.score and exact_selection is not None:
                    selection = exact_selection
                if selection.score:
                    windows = tuple(EvidenceWindow(w.start+start, w.end+start, w.text) for w in selection.windows)
                    layers.setdefault(layer, []).append((selection, windows, coordinates))
                    if dynamic_policy is not None and layer != 'L2':
                        layer_vectors.setdefault(layer, []).extend((chunk.start+start, chunk.end+start, vectors[index])
                            for index, chunk in enumerate(chunks) if index in vectors
                            and any(window.start <= chunk.start and chunk.end <= window.end for window in selection.windows))
            if layers:
                if current is None:
                    current, hydrated = self.retrieval_index.hydrate(project_id, entry)
                if current is None or any(current.get(key) != entry.get(key) for key in
                        ('revision', 'item_revision', 'title', 'item_id')):
                    self.retrieval_index.schedule(entry['kind'], entry['id'])
                    continue
                if any(current_text(coordinates)[window.start:window.end] != window.text
                       for selections in layers.values() for _, windows, coordinates in selections for window in windows):
                    self.retrieval_index.schedule(entry['kind'], entry['id'])
                    if entry.get('item_id'):
                        self.retrieval_index.schedule('original', entry['item_id'])
                    continue
                entry = current
            exact = bool(angle_bonus is not None and layers and exact_fields)
            if exact:
                exact_documents.add(entry['id'])
            sections = (fields.angle_sections(entry)
                        if angles and 'L1' in layers and entry['kind'] == 'document' else ())
            for layer, selections in layers.items():
                # 同一对象和层只合并真实窗口；动态版的范围由问题及预算决定。
                windows = []
                for selection, pieces, coordinates in sorted(selections, key=lambda value: -value[0].score):
                    for window in pieces:
                        windows.append(window)
                windows.sort(key=lambda w: w.start)
                if not windows:
                    continue
                selection = max(selections, key=lambda value: value[0].score)[0]
                usage_weight = recall_weight(self.records, 'document', entry['id']) if entry['kind'] == 'document' else 1.0
                matched_angle = bool(angles and layer == 'L1' and section_matches(angles, sections, windows))
                candidates.append({"score": selection.score * usage_weight, "kind": entry["kind"],
                                   "id": entry.get("citation_id", entry["id"]),
                                   "title": entry["title"], "excerpt": "\n…\n".join(w.text for w in windows),
                                   "windows": tuple(windows), "match_in": selection.match_in,
                                   "href": entry["href"], "entry": entry, "snapshot": snapshot,
                                   "layer": layer, "scope": scope, "scene": assigned_scene,
                                   "sort_time": sort_times.get(layer),
                                   "document_id": entry.get("document_id"),
                                   "document_ids": [identity for identity, _ in linked], "coordinate_space": coordinates,
                                   **({'_angle_rank_matched': True} if matched_angle else {}),
                                   **({'vector_score': max(value[2] for value in layer_vectors[layer]),
                                       '_vector_spans': tuple(layer_vectors[layer])} if layer_vectors.get(layer) else {})})
                if layer_discovery.get(layer):
                    from .v2.policies.ladder import _DiscoveryChains, source_identity_v14
                    row = candidates[-1]
                    row['_discovery_chains'] = _DiscoveryChains(question, source_identity_v14(row), layer_discovery[layer])

        recognition_entries, time_documents = [], {}
        for own_scope in (() if project_id == "me" or (only_layers is not None and 'L3' not in only_layers) else (scope,)):
            if local_only or not is_private_project(self.records, own_scope.project_id):
                recognition_entries.extend((entry, own_scope) for entry in self.service.retrieval_entries(scope=own_scope))
        from .v2.links import InsightLinks
        # 先按状态、遗忘和场景筛选，避免不合资格的认识成为连接扩展的锚点。
        def qualified_insight(entry, own_scope):
            if is_recall_excluded(self.records, own_scope, entry['id']):
                return None
            view = insight_view(self.records, own_scope, entry['id'], service=self.service)
            if view is not None and view['state'] == 'active' and get('scope')(ScopeInput(scene, view['scene'])):
                return view
            return None
        recognition_entries = [(entry, own_scope) for entry, own_scope in recognition_entries
                               if qualified_insight(entry, own_scope) is not None]
        insight_vectors = {}
        # rank@3 adds keyword-and-meaning recall; earlier versions stay keyword-only.
        meaning = getattr(rank_policy, 'meaning', None)
        if meaning is not None and recognition_entries and not local_only and external_client is None:
            with stage("vector"):
                insight_vectors = fields.insight_vectors(scope,
                    [entry for entry, _ in recognition_entries])
        # 编码期间可能改变遗忘或场景；来源快照不覆盖这些旁路状态，扩展前重新读取。
        recognition_entries = [(entry, own_scope) for entry, own_scope in recognition_entries
                               if qualified_insight(entry, own_scope) is not None]
        external_allowed = external_egress_allowed if external_authority is None else external_authority
        semantic_condition = getattr(get('retrieve'), 'condition_score', None)
        local_methods = (method_query and external_client is None and (semantic_condition is not None or version('compose') == '@38')
            and self.ask_target()['execution_location'] == 'local')
        def methods_allowed():
            return bool(method_query and ((local_only or local_methods or egress_allowed(self.records, self.models, project_id, 'generation'))
                if external_client is None else external_allowed(self.records, project_id, external_client)))
        condition_vectors = {}
        if semantic_condition is not None and not local_only and external_client is None and methods_allowed():
            with stage('vector'):
                condition_vectors = fields.condition_scores(scope,
                    [entry for entry, _ in recognition_entries], method_query)
        selections = {entry['id']: fields.text(entry['content'], max_chars=1800)
                      for entry, _ in recognition_entries}
        recalls = {identity: (meaning(selection.score, insight_vectors.get(identity)) if meaning is not None
                             else selection.score or None) for identity, selection in selections.items()}
        # 语义命中的认识与关键词命中的认识沿同一条相关、支持、矛盾连接扩展。
        anchors = {identity for identity, recall in recalls.items() if recall}
        expansion_ids = (InsightLinks(self.records, self.service).expansion_ids(project_id, anchors)
                         if only_layers is None or 'L3' in only_layers else set())
        for entry, own_scope in recognition_entries:
            scope = own_scope
            view = qualified_insight(entry, own_scope)
            if view is None:
                continue
            if time_scope:
                for identity in view['document_ids']:
                    time_documents.setdefault(identity, []).append(entry['id'])
            selection = selections[entry['id']]
            # Keyword hits lead; meaning orders ties and recalls insights no keyword reached.
            recall = recalls[entry['id']]
            from .v2.policies.method_situation import condition_score
            method_score = 0
            if methods_allowed():
                method_score = (condition_score(entry['conditions'], method_query) if semantic_condition is None
                    else semantic_condition(entry['conditions'], method_query, condition_vectors.get(entry['id'])))
            if not recall and entry["id"] not in expansion_ids and not method_score:
                continue
            try:
                snapshot = authority.snapshot(scope, [{"type": "recognition", "id": entry["id"],
                                                       "revision": entry["revision"]}])
                if not local_only:
                    authority.require(snapshot, "generation")
            except RecognitionError:
                if local_only:
                    excluded.append({'type': 'recognition', 'id': entry['id'],
                                     'revision': entry['revision'], 'reason': 'source_unavailable'})
                continue
            # A published recognition is one statement with its conditions.
            # Trimming even a complete match can remove negation or exceptions.
            try:
                excerpt = format_recognition_content(entry)
            except ContextSelectionError:
                if len(excluded) < 20:
                    excluded.append({"type": "recognition", "id": entry["id"],
                                     "revision": entry["revision"],
                                     "reason": "recognition_source_evidence_incomplete"})
                continue
            record = self.records.read("recognitions", entry["id"])
            rank_input = RankInput(recall or 0, recall_weight(self.records, 'insight', entry['id']),
                                   conditions=entry['conditions'], reference=rank_reference)
            candidate = {"score": rank_policy(rank_input), "kind": "recognition", "id": entry["id"],
                               "sort_time": (record.payload.get("updated_at") or record.payload.get("created_at")) if record else None,
                               "title": "已发布认识", "excerpt": excerpt,
                               "windows": (EvidenceWindow(0, len(entry["content"]), entry["content"]),),
                               "match_in": selection.match_in if selection.score or not recall else "content",
                               "href": f"#view=recognition&project_id={scope.project_id}",
                               "entry": entry, "snapshot": snapshot,
                               "scope": scope, "layer": "L3", "scene": view["scene"],
                               "document_ids": view["document_ids"], "document_id": None,
                               "persona": scope.project_id == "me" and project_id != "me",
                               "expansion_only": not recall}
            if angles:
                matched = any(angle in angles for angle in fields.insight_angles(entry))
                if matched:
                    candidate['_angle_rank_matched'] = True
            if dynamic_policy is not None and entry['id'] in insight_vectors:
                candidate['vector_score'] = insight_vectors[entry['id']]
            if callable(getattr(rank_policy, 'decorate', None)):
                candidate = rank_policy.decorate(candidate, rank_input)
            if time_scope:
                from .v2.insight_validity import read_validity, COLLECTION
                candidate.update(validity=read_validity(self.records, entry['id']) or {},
                    time_match_score=selection.score,
                    validity_revision=(marker.revision if (marker := self.records.read(COLLECTION, entry['id'])) else 0))
            if recall or entry['id'] in expansion_ids:
                candidates.append(candidate)
            if method_score:
                methods.append({**candidate, 'score': getattr(rank_policy, 'rescore', lambda score, candidate: score)(method_score, candidate),
                    'expansion_only': False, **({'condition_matched': True} if semantic_condition is not None else {})})
        if time_scope:
            candidates = self.filter_time_candidates(candidates, time_scope, time_documents, apply_angle_rank=False)
            methods = self.filter_time_candidates(methods, time_scope, time_documents)
        for candidate in candidates:
            priority = scene_priority(ScopeInput(scene, candidate["scene"]), get('scope'))
            if priority:
                candidate["scope_priority"] = priority
        candidates.sort(key=lambda value: (-round(value["score"], 3), value["kind"],
                                           candidate_order(value)[1], value["entry"]["id"]))
        candidates = prefer_scene_ties(candidates, score_key=lambda value: -round(value["score"], 3))
        chosen, bases = [], []
        for candidate in candidates:
            basis = _recognition_evidence_basis(candidate)
            duplicate = next((previous for previous, previous_basis in zip(chosen, bases)
                              if basis is not None and basis == previous_basis), None)
            if duplicate is not None:
                if len(excluded) < 20:
                    excluded.append({"type": "recognition", "id": candidate["id"],
                                     "revision": candidate["entry"]["revision"],
                                     "reason": "duplicate_recognition_evidence",
                                     "duplicate_of": {"id": duplicate["id"],
                                                      "revision": duplicate["entry"]["revision"]}})
                continue
            chosen.append(candidate)
            bases.append(basis)
        grouped = fields.topic_documents(topic_entries, topic_policy) if topic_entries else frozenset()
        boosted = False
        for row in chosen:
            document = row['kind'] == 'document'
            identity = row['entry']['id']
            matched = row.pop('_angle_rank_matched', False) if document else row.get('_angle_rank_matched', False)
            exact = document and identity in exact_documents
            if matched or exact:
                row['score'] = angle_bonus(row['score'], matched=matched, exact=exact)
                boosted = True
            if document and identity in grouped and not exact:
                row['score'] = topic_policy.bonus(row['score'])
                boosted = True
        if boosted:
            chosen.sort(key=lambda value: (-round(value['score'], 3), value['kind'],
                candidate_order(value)[1], value['entry']['id']))
            chosen = prefer_scene_ties(chosen, score_key=lambda value: -round(value['score'], 3))
        result = {"candidates": chosen, "excluded_sources": excluded}
        if angle_bonus is not None:
            result['angles'] = list(angles)
        if rank_reference is not None:
            result['rank_reference'] = rank_reference
        from .v2.inspirations import collect_inspirations
        inspirations = collect_inspirations(self.records, project_id, question, scene, instruction=situation)
        if inspirations:
            result['inspiration_candidates'] = inspirations
        if time_scope:
            result.update(time_scope=time_scope, time_documents=time_documents)
        if method_query is not None:
            from .v2.context_feedback import struck_methods
            struck = struck_methods(self.records, project_id)
            methods.sort(key=lambda row: (row['id'] in struck, -row['score'],
                                         scene_priority(ScopeInput(scene, row['scene']), get('scope')), row['id']))
            result['method_candidates'] = [{**row, 'previously_struck': row['id'] in struck} for row in methods]
        return result

    def local_coverage(self, project_id: str, question: str, *, scene=None) -> dict:
        """检查本机原证据，不调用模型、缓存或索引修复。"""
        if not self.retrieval_index.read_only:
            raise ValueError('local_coverage_requires_readonly_index')

        def basis(rows):
            # 强度会随读取时间衰减；比较事实和资格，不比较瞬时分数与新采样的参考时钟。
            result = {}
            for row in rows:
                value = {key: item for key, item in row.items() if key not in {'score', 'time_scope'}}
                if row.get('time_scope'):
                    value['time_scope'] = {key: item for key, item in row['time_scope'].items() if key != 'reference'}
                result[(row['kind'], row['id'], row['layer'])] = value
            return result

        def unresolved(collected):
            return (self.retrieval_index.unavailable_for(project_id)
                    or any(row['reason'] in {'source_unavailable', 'recognition_source_evidence_incomplete'}
                           for row in collected['excluded_sources']))

        try:
            # 清单包含缺失的来源记录；索引为空不能证明项目没有证据。
            with self.retrieval_index.readonly_inventory():
                collected = self.collect_candidates(project_id, question, scene=scene, local_only=True)
                if unresolved(collected):
                    raise RecognitionConflict('local_coverage_unavailable')
            from .v2.links import InsightLinks
            from .v2.multi_query import fuse_candidates
            links = InsightLinks(self.records, self.service)
            with override(**collected['policy_versions']), stage('ladder'):
                planned = plan_ladder(collected['candidates'], question,
                    neighbors=lambda identity: links.neighbors(project_id, identity),
                    methods=fuse_candidates([collected.get('method_candidates', [])]), situation=question,
                    **({'fit': self._fit_dynamic_candidate} if callable(getattr(get('ladder'), 'demand', None)) else {}))
            plan = {**planned, 'project_id': project_id, 'scope': WorkScope('local-user', project_id)}

            def validate_current():
                with self.retrieval_index.readonly_inventory():
                    self._validate_ask_sources(plan, local_only=True)
                    with override(**collected['policy_versions']):
                        current = self.collect_candidates(project_id, question, scene=scene, local_only=True)
                    if (unresolved(current)
                            or basis(current['candidates']) != basis(collected['candidates'])
                            or basis(current.get('method_candidates', [])) != basis(collected.get('method_candidates', []))
                            or current['excluded_sources'] != collected['excluded_sources']):
                        raise RecognitionConflict('local_coverage_changed')

            validate_current()
            return {**planned, 'status': 'known', 'coverage': planned['trace'][-1]['coverage'],
                    'stopped': planned['trace'][-1]['stopped'], 'policy_versions': collected['policy_versions'],
                    'validate_current': validate_current}
        except (RecognitionError, ValueError, TypeError, KeyError, OSError):
            return {'status': 'unknown', 'coverage': None, 'stopped': None, 'chosen': [], 'trace': []}

    def _fit_dynamic_candidate(self, candidate, question, *, limit=None, admission=None):
        """资格读取方提供真实父正文，扩窗不跨摘要、整理稿或原件边界。"""
        from .v2.budget import dynamic_candidate, text_tokens
        def bind_similarity(value):
            value = {key: item for key, item in value.items() if key != '_vector_spans'}
            if candidate.get('_vector_spans'):
                values = [score for start, end, score in candidate['_vector_spans']
                    if any(window.start <= start and end <= window.end for window in value['windows'])]
                value.pop('vector_score', None)
                if values:
                    value['vector_score'] = max(values)
            return value
        def admissible(value):
            value = bind_similarity(value)
            return ((limit is None or text_tokens(value['excerpt']) <= limit)
                    and (admission is None or admission(value) is True))
        if candidate['layer'] == 'L3' or candidate.get('coordinate_space') in {
                'search_result_text_v1', 'recognition_experience_content_v1'}:
            fitted = dynamic_candidate(candidate, question, limit=limit, admission=admissible)
            return bind_similarity(fitted) if fitted is not None and admissible(fitted) else None
        entry = candidate['entry']
        current, hydrated = self.retrieval_index.hydrate(candidate['scope'].project_id, entry)
        if current is None or any(current.get(key) != entry.get(key) for key in
                ('revision', 'item_revision', 'title', 'item_id')):
            raise RecognitionConflict('dynamic_parent_changed')
        coordinates = candidate.get('coordinate_space')
        if coordinates == 'document_markdown_v1' and candidate['kind'] == 'document':
            content = hydrated.markdown[entry['id']]
            _, start, end = summary_of(content)
            bounds = [(start, end)] if candidate['layer'] == 'L2' else [
                (left, right) for left, right in ((0, start), (end, len(content))) if right > left]
            if candidate['layer'] not in {'L1', 'L2'}:
                raise RecognitionConflict('dynamic_layer_coordinates_invalid')
        elif coordinates == 'workspace_source_text_v1' and candidate['kind'] == 'document' and candidate['layer'] == 'L0':
            item = hydrated.items.get(entry.get('item_id'))
            if item is None:
                raise RecognitionConflict('dynamic_parent_unavailable')
            content = str(item.payload.get('source_text') or '')
            bounds = [(0, len(content))]
        elif coordinates == 'source_content_v1' and candidate['kind'] == 'source' and candidate['layer'] == 'L0':
            content = current['content']
            if content != entry.get('content'):
                raise RecognitionConflict('dynamic_parent_changed')
            bounds = [(0, len(content))]
        else:
            raise RecognitionConflict('dynamic_layer_coordinates_invalid')
        windows = candidate.get('windows', ())
        if (not windows or candidate['excerpt'] != '\n…\n'.join(window.text for window in windows)
                or any(type(window.start) is not int or type(window.end) is not int
                    or not 0 <= window.start < window.end <= len(content)
                    or content[window.start:window.end] != window.text
                    or not any(left <= window.start < window.end <= right for left, right in bounds)
                    for window in windows)):
            raise RecognitionConflict('dynamic_layer_window_changed')
        if getattr(get('ladder'), 'bounded_discovery', False) and candidate.get('_discovered_chain'):
            from .v2.policies.ladder import chain_binding_v14
            # 完整chain在父正文与层边界校验后只原样准入，不能重新拟合后借分。
            if not chain_binding_v14(candidate, question):
                return None
            from copy import deepcopy
            return deepcopy(candidate) if admissible(candidate) else None
        selected = []
        def restore(value, offset):
            pieces = sorted([*selected, *(EvidenceWindow(window.start+offset, window.end+offset, window.text)
                for window in value['windows'])], key=lambda window: window.start)
            return bind_similarity({**candidate, 'windows': tuple(pieces), 'excerpt': '\n…\n'.join(window.text for window in pieces)})
        for left, right in bounds:
            parent = content[left:right]
            # collector 会合并相邻记录；拟合时重新取原完整单元作为种子，不能把整窗当成一个原子。
            ranges = get('ladder').context_ranges(parent)
            spans = {(max(window.start-left, start), min(window.end-left, end))
                for window in windows if left <= window.start < window.end <= right
                for start, end in ranges if start < window.end-left and end > window.start-left}
            # 原编码块可能跨记录，保留其真实种子后扩成完整记录，避免借用未入选块的相似度。
            spans.update((start-left, end-left) for start, end, _ in candidate.get('_vector_spans', ())
                if left <= start < end <= right
                and any(window.start <= start and end <= window.end for window in windows))
            seeds = tuple(EvidenceWindow(start, end, parent[start:end]) for start, end in sorted(spans))
            if not seeds:
                continue
            vectors = {index: max(score for start, end, score in candidate['_vector_spans']
                    if left+seed.start <= start and end <= left+seed.end)
                for index, seed in enumerate(seeds) if any(left+seed.start <= start and end <= left+seed.end
                    for start, end, _ in candidate.get('_vector_spans', ()))}
            order = get('ladder').seed_order(seeds, question, candidate['title'], '', vectors)
            seeds = tuple(seeds[index] for index in order)
            vectors = {new: vectors[old] for new, old in enumerate(order) if old in vectors}
            if not seeds:
                continue
            relative = {**candidate, 'windows': seeds, 'excerpt': '\n…\n'.join(window.text for window in seeds)}
            fitted = dynamic_candidate(relative, question, content=parent, vector_scores=vectors,
                admission=lambda value: admissible(restore(value, left)))
            if fitted is not None:
                selected = list(restore(fitted, left)['windows'])
        result = bind_similarity({**candidate, 'windows': tuple(selected), 'excerpt': '\n…\n'.join(window.text for window in selected)})
        return result if selected and admissible(result) else None

    def _answer_output_budget(self, target, *, preparing=False):
        """冻结现有网关声明的输出预留，不把它当第三方最大能力实测。"""
        reader = getattr(self.models, 'generation_budget_limits', None)
        limits = reader(expected_revision=target['revision'],
            max_tokens=512 if target['execution_location'] == 'local' else 7000) if callable(reader) else None
        if (not isinstance(limits, dict) or type(limits.get('window')) is not int
                or type(limits.get('reserve')) is not int or not 0 < limits['reserve'] < limits['window']):
            if preparing and limits is None:
                public = getattr(self.models, 'public_for_purpose', None)
                generation = public('generation') if callable(public) else None
                if (isinstance(generation, dict) and generation.get('revision') == target['revision']
                        and generation.get('configured') is False):
                    raise ModelConfigurationError('model_not_configured')
            raise ValueError('grounded_output_budget_unavailable')
        return {'window': limits['window'], 'reserve': limits['reserve'], 'target_revision': target['revision']}

    def ask_budget(self):
        target = self.ask_target()
        reader = getattr(self.models, "generation_budget_limits", None)
        limits = reader(expected_revision=target["revision"], max_tokens=512 if target["execution_location"] == "local" else 7000) if callable(reader) else None
        valid = (isinstance(limits, dict) and type(limits.get("window")) is int and type(limits.get("reserve")) is int
                 and limits["window"] > 0 and 0 <= limits["reserve"])
        policy = get('ladder')
        caps = policy()
        if callable(getattr(policy, 'input_budget', None)):
            budget = policy.input_budget(limits['window'] if valid else None, limits['reserve'] if valid else None)
        else:
            numerator, denominator = caps.get('input_budget_share', (1, 2))
            budget = (max(0, min(caps["budget_cap"], (limits["window"] - limits["reserve"]) * numerator // denominator)) if valid
                      else caps["fallback_budget"])
        overhead = structured_prompt_overhead() if (evidence_contract_version(version('compose')) in {'@12', '@14', '@15', '@16', '@17', '@18', '@19', '@20', '@21', '@22', '@23', '@24', '@25', '@26', '@27', '@28', '@29', '@30', '@31', '@32', '@33', '@34', '@35', '@36'} or answer_response_model(version('compose')) is EvidenceFirstAskOutput or any(callable(getattr(self.models, name, None))
            for name in ("complete_structured", "complete_stream"))) else 0
        return target, budget, overhead

    def prepare_ask(self, project_id: str, question: str, *, scene=None, retrieval_question=None, history="", collected=None, coverage_questions=None, situation=None, part_context=None, evidence_limit=None, profile_limit=None) -> dict:
        selections = (collected or {}).get('policy_versions') or versions_for_turn('project.answer')
        with override(**selections):
            plan = self._prepare_ask(project_id, question, scene=scene, retrieval_question=retrieval_question,
                history=history, collected=collected, coverage_questions=coverage_questions, situation=situation,
                part_context=part_context, evidence_limit=evidence_limit, profile_limit=profile_limit)
        return {**plan, 'policy_versions': selections}

    def prepare_drilldown(self, project_id: str, question: str, *, scene=None, retrieval_question=None,
                          history="", collected=None, coverage_questions=None, situation=None, part_context=None) -> dict:
        """Freeze the ordinary plan once, pausing selection after its upper layers."""
        selections = (collected or {}).get('policy_versions') or versions_for_turn('project.answer')
        with override(**selections):
            plan = self._prepare_ask(project_id, question, scene=scene, retrieval_question=retrieval_question,
                history=history, collected=collected, coverage_questions=coverage_questions,
                situation=situation, part_context=part_context, _pause_after='L2')
        return {**plan, 'policy_versions': selections}

    def gap_materials(self, plan, models, *, local_only, native_request=None):
        """Rebuild the selected upper text through its original domain owners."""
        if native_request is None:
            active = ACTIVE_ANSWER.get()
            if active is not None:
                native_request = active[1].get_request(active[0]['turn_id'])
                if native_request is None or native_request['turn_id'] != active[0]['turn_id']:
                    raise RecognitionConflict('gap_turn_identity_changed')
        query = self._query_for_native_request(native_request)
        if query is not self:
            return query.gap_materials(plan, models, local_only=local_only, native_request=native_request)
        if '_rag' in plan:
            from .v2.agentic_rag import material_input
            return material_input(self, plan, models, local_only=local_only)
        from .v2.privacy import freeze_turn_materials
        from .v2.turn_requests import validate_frozen_inputs
        from .model_config import ModelConfigurationError
        self.validate_ask_plan(plan)
        descriptors = []
        for candidate in plan['chosen']:
            entry = candidate['entry']
            kind = candidate['kind']
            if (candidate['layer'], kind) not in {('L2', 'document'), ('L3', 'recognition')}:
                raise RecognitionConflict('gap_requires_upper_materials')
            descriptors.append({'type': kind, 'id': entry['id'], 'revision': entry['revision'],
                'project_id': candidate.get('scope', plan['scope']).project_id})
        if not descriptors:
            raise ModelConfigurationError('gap_materials_unavailable')
        allowed, privacy = freeze_turn_materials(self.records, models, plan['project_id'], descriptors,
            authority=SourceEgressService(self.records), local_only=local_only)
        if len(allowed) != len(descriptors) or (not local_only and not privacy['allow_remote']):
            raise ModelConfigurationError('gap_egress_unavailable')
        texts, selection = [], []
        for candidate, descriptor in zip(plan['chosen'], descriptors):
            entry = candidate['entry']
            if candidate['layer'] == 'L3':
                current = self.service.get_recognition(scope=candidate.get('scope', plan['scope']),
                    recognition_id=descriptor['id'])
                if current is None or not current.authorized:
                    raise RecognitionConflict('gap_recognition_unavailable')
                projection = current.retrieval_projection()
                if any(entry.get(key) != value for key, value in projection.items()):
                    raise RecognitionConflict('gap_recognition_changed')
                text = format_recognition_content(projection)
                expected = (EvidenceWindow(0, len(projection['content']), projection['content']),)
                if candidate['windows'] != expected:
                    raise RecognitionConflict('gap_window_changed')
            else:
                markdown = self.documents.markdown(descriptor['id'], revision=descriptor['revision'])
                if not isinstance(markdown, str) or candidate.get('coordinate_space') != 'document_markdown_v1':
                    raise RecognitionConflict('gap_document_unavailable')
                _, start, end = summary_of(markdown)
                windows = candidate['windows']
                if not windows or any(type(w.start) is not int or type(w.end) is not int
                        or not start <= w.start < w.end <= end or markdown[w.start:w.end] != w.text for w in windows):
                    raise RecognitionConflict('gap_window_changed')
                text = '\n…\n'.join(markdown[w.start:w.end] for w in windows)
            if candidate['excerpt'] != text:
                raise RecognitionConflict('gap_excerpt_changed')
            texts.append(text)
            selection.append({**descriptor, 'layer': candidate['layer'],
                'coordinate_space': candidate.get('coordinate_space', 'recognition_content_v1'),
                'windows': [{'start': w.start, 'end': w.end} for w in candidate['windows']]})
        self.validate_ask_plan(plan)
        validation_request = {'scope': {'project_id': plan['project_id']}, 'privacy': privacy}
        if plan['policy_versions']['retrieve'] == '@5':
            active = ACTIVE_ANSWER.get()
            if active is None or active[2] is not self:
                raise RecognitionConflict('gap_turn_authority_unavailable')
            request, store, _, _ = active
            frozen = store.get_request(request['turn_id'])
            if (frozen['turn_id'] != request['turn_id'] or frozen['scope']['project_id'] != plan['project_id']
                    or frozen['input']['text'] != plan['question'] or frozen['policy_versions'] != plan['policy_versions']):
                raise RecognitionConflict('gap_turn_identity_changed')
            # 使用同轮真实输入校验依赖，局部资料只替换本次外发的隐私快照。
            validation_request = {**frozen, 'privacy': privacy}
        validate_frozen_inputs(self.records, models, validation_request,
            **({'query': self} if plan['policy_versions']['retrieve'] == '@5' else {}))
        with override(**plan['policy_versions']):
            messages = get('retrieve')(None, plan['_drilldown']['retrieval_question'], texts, operation='gap_messages')
        return {'messages': messages, 'privacy': privacy, 'selection': selection}

    def select_rag_answer(self, plan, rows):
        """最终证据整体复用原两轮容量合同；拒绝时保留原选择和真实窗口。"""
        if len(rows) > 8:
            return False
        with override(**plan['policy_versions']):
            self.validate_ask_plan({**plan, 'chosen': rows})
            selected = evidence_contract_version(version('compose'))
            if selected in {'@18', '@19', '@20', '@21', '@22', '@23', '@24', '@25', '@26', '@27', '@28', '@29', '@30', '@31', '@32', '@33', '@34', '@35', '@36'}:
                catalog = build_evidence_catalog(rows, compose_version=selected)
                arguments = dict(history=plan.get('history', ''), profile=plan.get('profile', {}),
                    part_context=plan.get('part_context'), compose_version=selected)
                first = build_partition_messages(rows, plan['question'], **arguments)
                facts = selected in {'@24', '@25', '@26', '@27', '@28', '@29', '@30', '@31', '@32', '@33', '@34', '@35', '@36'}
                partition = {'selected_ids': [unit['id'] for unit in catalog['units']],
                    'irrelevant_ids': [], 'uncertain_ids': []}
                final = build_partition_messages(rows, plan['question'], **arguments,
                    **({'first_output': first_fact_empty(selected, catalog)} if facts else {'partition': partition}))
                cost = max(review_input_tokens(first, response_model=answer_response_model(selected)),
                    review_input_tokens(final, response_model=final_response_model(selected, plan['question'])) + 3)
                required = (grounded_output_minimum(catalog, compose_version=selected)
                    if selected not in {'@18', '@19'} else partition_output_tokens(catalog))
                if selected in {'@23', '@24', '@25', '@26', '@27', '@28', '@29', '@30', '@31', '@32', '@33', '@34', '@35', '@36'}:
                    required = max(required, first_facts_output_minimum(catalog, compose_version=selected)
                        if facts else partition_output_tokens(catalog))
                reserve = plan.get('answer_output_budget', {}).get('reserve',
                    512 if plan['target']['execution_location'] == 'local' else 7000)
                if cost > plan['budget'] or required > reserve:
                    return False
            else:
                from .v2.budget import input_tokens
                if input_tokens(rows, plan['question'], reserve_refutes=True,
                        history=plan.get('history', '')) + plan['prompt_overhead'] > plan['budget']:
                    return False
            plan['chosen'] = list(rows)
            return True

    def rag_read(self, plan, candidate, depth):
        """目录限定原 owner；按现有坐标读取对应正文或原件，容量不足不外扩。"""
        from .v2.budget import input_tokens
        from .v2.insights import source_documents
        self.validate_ask_plan({**plan, 'chosen': [candidate]})
        if candidate['kind'] == 'recognition' and depth != 'summary':
            documents = source_documents(self.records, candidate['scope'],
                [node['id'] for node in candidate['snapshot']['nodes'] if node['type'] == 'experience'])
            entries = self.query_entries(candidate['scope'].project_id,
                selected=[{'kind': 'document', 'id': identity} for identity in sorted(documents)])
            result = []
            for entry in entries:
                scope = candidate['scope']
                related = {**candidate, 'kind': 'document', 'id': entry['id'], 'entry': entry,
                    'title': entry['title'], 'href': entry['href'],
                    'snapshot': self.original_snapshot(scope, entry, SourceEgressService(self.records))}
                result.extend(self.rag_read({**plan, 'chosen': [*plan['chosen'], *result]}, related, depth))
            return result
        row = {key: value for key, value in candidate.items() if not key.startswith('_')}
        entry = row['entry']
        if row['kind'] == 'document':
            current, hydrated = self.retrieval_index.hydrate(row['scope'].project_id, entry)
            if current is None:
                raise RecognitionConflict('rag_material_changed')
            if depth == 'original':
                item = hydrated.items.get(entry.get('item_id'))
                if item is None:
                    from .original_sources import document_roots
                    document = self.documents.read(entry['id'])
                    roots = document_roots(self.records, row['scope'], document.get('source_refs', []))
                    identities = {identity for kind, identity, _ in roots if kind == 'original_source'}
                    sources = self.query_entries(row['scope'].project_id,
                        selected=[{'kind': 'source', 'id': identity} for identity in sorted(identities)])
                    result = []
                    for source in sources:
                        if source['id'] not in identities:
                            continue
                        original = {**row, 'kind': 'source', 'id': source['id'], 'entry': source,
                            'layer': 'L0', 'coordinate_space': 'source_content_v1', 'title': source['title'],
                            'href': source['href'], 'document_ids': [entry['id']],
                            'snapshot': self.original_snapshot(row['scope'], source, SourceEgressService(self.records))}
                        result.extend(self.rag_read({**plan, 'chosen': [*plan['chosen'], *result]}, original, depth))
                    return result
                content = str(item.payload.get('source_text') or '')
                row.update(layer='L0', coordinate_space='workspace_source_text_v1')
                bounds = [(0, len(content))]
            else:
                content = hydrated.markdown[entry['id']]
                _, start, end = summary_of(content)
                bounds = [(start, end)] if depth == 'summary' else [(0, start), (end, len(content))]
                row.update(layer='L2' if depth == 'summary' else 'L1', coordinate_space='document_markdown_v1')
            row['windows'] = tuple(EvidenceWindow(left, right, content[left:right]) for left, right in bounds if right > left)
            row['excerpt'] = '\n…\n'.join(window.text for window in row['windows'])
        elif row['kind'] in {'source', 'search'}:
            content = entry['content']
            row.update(windows=(EvidenceWindow(0, len(content), content),), excerpt=content)
        def fits(value):
            chosen = [*plan['chosen'], value]
            if getattr(get('retrieve', version=plan['policy_versions']['retrieve']), 'explicit_answer_evidence', False):
                from .v2.agentic_rag import _merge_observed
                # 与调查和最终证据使用同一坐标并集，已读原文不重复占用容量。
                chosen = _merge_observed(chosen)
            return input_tokens(chosen, plan['question'], reserve_refutes=True,
                history=plan.get('history', '')) + plan['prompt_overhead'] <= plan['budget']
        # 目录已明确选中读取对象，容量足够时保留原窗口，不再按问题启发式丢弃事实。
        fitted = row if fits(row) else self._fit_dynamic_candidate(row, plan['question'], limit=plan['budget'], admission=fits)
        if fitted is None:
            return []
        self.validate_ask_plan({**plan, 'chosen': [fitted]})
        return [fitted]

    def resume_drilldown(self, plan, *, collected=None, queries=()):
        """Continue the same selection and budget; upper evidence is never reranked."""
        pending = plan['_drilldown']
        with override(**plan['policy_versions']):
            self.validate_ask_plan(plan)
            if collected is not None:
                queries = get('retrieve')(None, pending['retrieval_question'],
                    {'queries': list(queries)}, operation='gap_queries')
                rows = collected['candidates']
                if any(row['layer'] not in {'L1', 'L0'} for row in rows):
                    raise RecognitionError('drilldown_requires_lower_candidates')
                from .v2.recall_dedup import cached_candidate_vectors
                vectors = cached_candidate_vectors(self, rows)
                pending['selection'].replace_lower(rows,
                    coverage_questions=[pending['retrieval_question'], *queries], cached_vectors=vectors)
            with stage('ladder'):
                planned = pending['selection'].advance()
            result = {key: value for key, value in plan.items() if key != '_drilldown'}
            result.update(planned)
            if collected is not None:
                result['excluded_sources'] = collected['excluded_sources']
            self.validate_ask_plan(result)
            return result

    def _prepare_ask(self, project_id: str, question: str, *, scene=None, retrieval_question=None, history="", collected=None, coverage_questions=None, situation=None, part_context=None, _pause_after=None, evidence_limit=None, profile_limit=None) -> dict:
        if evidence_limit is not None and (type(evidence_limit) is not int or evidence_limit < 0):
            raise ValueError('invalid_query_evidence_limit')
        if profile_limit is not None and (type(profile_limit) is not int or profile_limit < 0):
            raise ValueError('invalid_query_profile_limit')
        retrieval_question = retrieval_question or question
        if collected is None:
            collected = self.collect_candidates(project_id, retrieval_question, scene=scene, situation=situation or question)
        elif 'method_candidates' in collected and (situation or retrieval_question != question):
            original = self.collect_candidates(project_id, retrieval_question, scene=scene, situation=situation or question,
                rank_reference=collected.get('rank_reference'))
            collected = {**collected, 'method_candidates': original.get('method_candidates', []),
                         'inspiration_candidates': original.get('inspiration_candidates', [])}
            if original.get('time_scope') and not collected.get('time_scope'):
                from .v2.multi_query import fuse_candidates
                collected = {**collected, **{key: original[key] for key in ('time_scope', 'time_documents')},
                    'candidates': fuse_candidates([collected['candidates'], original['candidates']])}
        from .v2.overviews import navigation_candidates
        navigation, overview_guard = navigation_candidates(self, project_id, question, scene)
        if navigation:
            replaced = {(candidate["kind"], candidate["id"], candidate["layer"]) for candidate in navigation}
            collected = {**collected, "candidates": [candidate for candidate in collected["candidates"]
                if (candidate["kind"], candidate["id"], candidate["layer"]) not in replaced] + navigation}
        if collected.get('time_scope'):
            collected = {**collected, 'candidates': self.filter_time_candidates(collected['candidates'],
                collected['time_scope'], collected['time_documents'])}
        from .v2.links import InsightLinks
        links = InsightLinks(self.records, self.service)
        target, budget, overhead = self.ask_budget()
        constraint_input = getattr(self, 'project_constraint_input', None)
        constraint_snapshot = constraint_input.snapshot(project_id) if constraint_input is not None else None
        constraint_tokens = (_estimate_input_tokens([{'role': 'system', 'content': constraint_snapshot['prompt']}])
            if constraint_snapshot is not None and constraint_snapshot['prompt'] else 0)
        overhead += constraint_tokens
        if overhead > budget:
            raise RecognitionError('project constraints exceed input budget')
        # 本机检索使用输入预算，实际生成的输出预算绑定到已配置模型。
        answer_output_budget = None
        if target['model'] and evidence_contract_version(version('compose')) in {
            '@20', '@21', '@22', '@23', '@24', '@25', '@26', '@27', '@28', '@29', '@30', '@31',
            '@32', '@33', '@34', '@35', '@36',
        }:
            answer_output_budget = self._answer_output_budget(target, preparing=True)
        from .v2.profile import confirmed_profile
        profile = confirmed_profile(self.profile_owner.records, self.profile_owner.service,
            rank_reference=collected.get('rank_reference'))
        ordinary_limit = evidence_limit
        if evidence_limit is not None or profile_limit is not None:
            from .v2.profile import bounded_profile
            selected_limit = len(profile.get('items', []))
            if profile_limit is not None:
                selected_limit = min(selected_limit, profile_limit)
            if evidence_limit is not None:
                selected_limit = min(selected_limit, evidence_limit)
            profile = bounded_profile(profile, selected_limit)
            if evidence_limit is not None:
                ordinary_limit = evidence_limit - len(profile['items'])
        if part_context:
            from .v2.part_context import validate_context, fit_attachment_context
            def dependency_fits(value):
                messages = build_partition_messages([], question, history=history, profile=profile,
                    part_context=value, compose_version=version('compose'))
                return review_input_tokens(messages, response_model=answer_response_model(version('compose'))) <= budget
            part_context = fit_attachment_context(self.records, self, part_context, question, dependency_fits)
            validate_context(self.records, self, part_context)
            overhead += _estimate_input_tokens([{'role':'user', 'content':part_context['text']}])
            if overhead > budget:
                raise RecognitionError('part dependency exceeds question budget')
        overhead += _estimate_input_tokens([{"role":"system", "content":profile["text"]}]) if profile["text"] else 0
        if profile.get('instruction'):
            # 单独按原估算器预留提示，最终发送仍合入原指令并据实归属。
            overhead += _estimate_input_tokens([{'role':'system', 'content':profile['instruction']}])
        from .v2.situation_packs import prepare as prepare_situation_pack
        pack = (prepare_situation_pack(self, project_id, scene, situation or question,
                    methods=collected.get('method_candidates') if situation or retrieval_question == question else None)
                if target['model'] and not getattr(get('retrieve'), 'initial_memory_probe', False) else None)
        pack_rows = pack['rows'] if pack else []
        from .v2.recall_dedup import cached_candidate_vectors
        with stage("vector"):
            vectors = cached_candidate_vectors(self, collected["candidates"])
        with stage("ladder"):
            from .v2.multi_query import fuse_candidates
            from .v2.reranking import layer_reranker
            rerank_state = collected.get('_rerank_state', {'used_layers': [], 'failed': False})
            options = dict(token_budget=budget, prompt_overhead=overhead,
                history=history, answer_question=question, coverage_questions=coverage_questions,
                neighbors=lambda identity: links.neighbors(project_id, identity), cached_vectors=vectors,
                methods=fuse_candidates([collected.get('method_candidates', [])]), situation=situation or question,
                inspirations=collected.get('inspiration_candidates', ()), evidence_limit=ordinary_limit,
                layer_order=layer_reranker(self, project_id, retrieval_question, scene=scene,
                    token_budget=budget, state=rerank_state))
            if callable(getattr(get('ladder'), 'demand', None)):
                options['fit'] = self._fit_dynamic_candidate
                options['semantic_anchors'] = tuple(dict.fromkeys((retrieval_question, *(coverage_questions or ()))))
                if target['model'] and evidence_contract_version(version('compose')) in {
                    '@18', '@19', '@20', '@21', '@22', '@23', '@24', '@25', '@26', '@27', '@28',
                    '@29', '@30', '@31', '@32', '@33', '@34', '@35', '@36',
                }:
                    # 两轮共用真实目录；原文、画像、历史、依赖及三种包装全部计入。
                    def partition_cost(rows):
                        rows = [*rows, *pack_rows]
                        catalog = build_evidence_catalog(rows, compose_version=version('compose'))
                        first = build_partition_messages(rows, question, history=history,
                            profile=profile, part_context=part_context, compose_version=version('compose'))
                        worst = {'selected_ids': [unit['id'] for unit in catalog['units']],
                            'irrelevant_ids': [], 'uncertain_ids': []}
                        final = build_partition_messages(rows, question, history=history,
                            profile=profile, part_context=part_context, compose_version=version('compose'),
                            **({'first_output': first_fact_empty(version('compose'), catalog)} if evidence_contract_version(version('compose')) in {'@24', '@25', '@26', '@27', '@28', '@29', '@30', '@31', '@32', '@33', '@34', '@35', '@36'} else {'partition': worst}))
                        return constraint_tokens + max(review_input_tokens(first, response_model=answer_response_model(version('compose'))),
                            review_input_tokens(final, response_model=final_response_model(version('compose'), question)) + 3)
                    def partition_admission(rows):
                        # 分类输出有界；实际公开原话仍在末轮渲染时单独检查，不能预先截资料。
                        catalog = build_evidence_catalog([*rows, *pack_rows], compose_version=version('compose'))
                        required = (grounded_output_minimum(catalog, compose_version=version('compose')) if evidence_contract_version(version('compose')) in {'@20', '@21', '@22', '@23', '@24', '@25', '@26', '@27', '@28', '@29', '@30', '@31', '@32', '@33', '@34', '@35', '@36'}
                            else partition_output_tokens(catalog))
                        if evidence_contract_version(version('compose')) in {'@23', '@24', '@25', '@26', '@27', '@28', '@29', '@30', '@31', '@32', '@33', '@34', '@35', '@36'}:
                            required = max(required, first_facts_output_minimum(catalog, compose_version=version('compose')) if evidence_contract_version(version('compose')) in {'@24', '@25', '@26', '@27', '@28', '@29', '@30', '@31', '@32', '@33', '@34', '@35', '@36'} else partition_output_tokens(catalog))
                        return required <= (
                            answer_output_budget['reserve'] if answer_output_budget is not None
                            else 512 if target['execution_location'] == 'local' else 7000)
                    options.update(cost=partition_cost, admission=partition_admission)
                    if pack and (partition_cost([]) > budget or not partition_admission([])):
                        pack, pack_rows = None, []
                    if partition_cost([]) > budget or not partition_admission([]):
                        raise RecognitionError('question context exceeds structured answer budget')
            if pack:
                identities = {row['id'] for row in pack_rows}
                options['methods'] = [row for row in options['methods'] if row['id'] not in identities]
                collected = {**collected, 'candidates': [row for row in collected['candidates']
                    if row['kind'] != 'recognition' or row['id'] not in identities]}
            if _pause_after is None:
                planned = plan_ladder(collected['candidates'], retrieval_question, **options)
            else:
                from .v2.ladder import start_ladder
                selection = start_ladder(collected['candidates'], retrieval_question, **options,
                    lower_order=get('retrieve')(None, operation='lower_order'))
                planned = selection.advance(stop_after=_pause_after)
        from .v2.budget import trim_candidate
        # Preserve the existing body-free rejection metadata when the token
        # window refuses an atomic recognition; ladder trace still counts it.
        excluded = list(collected["excluded_sources"])
        for candidate in collected["candidates"]:
            if (len(excluded) < 20 and candidate["kind"] == "recognition"
                    and trim_candidate(candidate, retrieval_question) is None):
                excluded.append({"type":"recognition", "id":candidate["id"],
                                 "revision":candidate["entry"]["revision"],
                                 "reason":"recognition_evidence_budget_insufficient"})
        plan = {"project_id": project_id, "question": question, "scope": WorkScope("local-user", project_id),
                **({'_situation_pack': pack, '_situation_query': situation} if pack else {}),
                **({'_project_constraints': constraint_snapshot} if constraint_snapshot is not None else {}),
                **({'rank_reference': collected['rank_reference']} if collected.get('rank_reference') else {}),
                **({key: collected[key] for key in ('time_scope', 'time_documents')} if collected.get('time_scope') else {}),
                "target": target, **({'answer_output_budget': answer_output_budget} if answer_output_budget is not None else {}), **planned, '_rerank_state': rerank_state, "profile": profile, **({'part_context':part_context} if part_context else {}), "overview_guard": overview_guard, "history": history, "prompt_overhead": overhead, "excluded_sources": excluded, "state": "pending",
                "expires_monotonic": time.monotonic() + 300,
                "expires_at": (datetime.now(timezone.utc) + timedelta(minutes=5)).isoformat()}
        selected_rank = get('rank')
        if callable(getattr(selected_rank, 'angle_bonus', None)):
            if 'angles' in collected:
                angles = collected['angles']
            else:
                from .v2.project_angles import active_angles
                angles = list(get('angle_route', version=selected_rank.angle_route_version)(
                    question, active_angles(self.records, project_id)))
            plan['trace'][0]['angles'] = angles
        if getattr(get('retrieve'), 'evidence_answer_probe', False):
            plan.update(retrieval_question=retrieval_question, situation=situation)
        if self.origin_admission is not None:
            plan['origin_lease'] = self.origin_admission.lease.payload()
        if _pause_after is not None:
            plan['drilldown_needed'] = get('retrieve')(None,
                {**plan, 'policy_versions': collected.get('policy_versions') or versions_for_turn('project.answer')},
                operation='gap_needed', **({'semantic_anchors': options['semantic_anchors']}
                    if 'semantic_anchors' in options else {}))
            plan['_drilldown'] = {'selection': selection, 'collected': collected, 'scene': scene,
                                  'retrieval_question': retrieval_question}
        return plan

    def public_ask_preview(self, preview_id: str, plan: dict) -> dict:
        chosen = plan["chosen"]
        if not chosen and not plan.get("profile", {}).get("text") and not plan.get('part_context'):
            return {"no_match": True, "answer": "当前项目中没有匹配且可用于回答的资料。",
                    "sources": [], "model_used": False, "excluded_sources": plan["excluded_sources"]}
        sources = []
        for number, candidate in enumerate(chosen, 1):
            entry = candidate["entry"]
            windows = [{"start": window.start, "end": window.end} for window in candidate["windows"]]
            sources.append({"number": number, "type": candidate["kind"], "id": candidate["id"],
                            "title": candidate["title"], "excerpt": candidate["excerpt"],
                            "href": candidate["href"], "revision": entry["revision"],
                            "windows": windows, "start": windows[0]["start"] if windows else 0,
                            "end": windows[0]["end"] if windows else 0,
                            "match_in": candidate["match_in"],
                            **({"conditions": entry["conditions"]} if candidate["kind"] == "recognition" else {}),
                            "coordinate_space": candidate.get("coordinate_space", "workspace_query_content_v1")})
        return {"preview_id": preview_id, "expires_at": plan["expires_at"],
                "project_id": plan["project_id"], "question": plan["question"],
                "execution_location": plan["target"]["execution_location"],
                "model_target": plan["target"], "sources": sources,
                "excluded_sources": plan["excluded_sources"]}

    def store_ask_preview(self, plan: dict) -> str:
        preview_id = "ask-" + uuid4().hex
        with self.ask_preview_lock:
            now = time.monotonic()
            for old_id, old in list(self.ask_previews.items()):
                if old["expires_monotonic"] <= now:
                    del self.ask_previews[old_id]
            while len(self.ask_previews) >= 128:
                self.ask_previews.popitem(last=False)
            self.ask_previews[preview_id] = plan
        return preview_id

    def original_snapshot(self, scope, entry, authority):
        from .original_sources import resolve, original, document_roots
        from core.storage_provider.sqlite_uow import begin_read
        with begin_read(self.records) as reader:
            if entry["kind"] == "source":
                kind,identity = resolve(reader,scope,entry["id"],kind="source")
                roots = ((kind,identity,original(reader,scope,kind,identity).revision),)
            else:
                document = reader.read("documents",entry["id"])
                if document is None:
                    raise RecognitionConflict("document is unavailable")
                from backend.recognition.document_filings import filing_experience, DocumentFilingError
                try:
                    copied = filing_experience(reader, scope, entry['id'])
                except DocumentFilingError as error:
                    raise RecognitionConflict(str(error)) from error
                roots = ((('experience', copied.object_id, copied.revision),) if copied is not None
                    else document_roots(reader,scope,document.payload.get("source_refs",[]),optional=True))
        return authority.snapshot(scope,[{"type":kind,"id":identity,"revision":revision}
            for kind,identity,revision in roots]) if roots else None

    def validate_ask_plan(self, plan: dict) -> None:
        if self.origin_admission is not None:
            if (plan.get('origin_lease') not in (None, self.origin_admission.lease.payload())
                    or plan['project_id'] != self.origin_admission.lease.project_id):
                raise RecognitionConflict('material_origin_binding_changed')
            self.validate_retrieval_origin()
        constraints = getattr(self, 'project_constraint_input', None)
        if constraints is not None:
            constraints.validate_plan(plan)
        if '_rag_proof' in plan:
            from .v2.agentic_rag import validate_rag_proof
            validate_rag_proof(self, plan)
        if plan.get('part_context'):
            from .v2.part_context import validate_context
            validate_context(self.records, self, plan['part_context'])
        if (plan["chosen"] and plan["target"]["execution_location"] == "remote"
                and not egress_allowed(self.records, self.models, plan["project_id"], "generation")):
            code = ("private_project_remote_blocked" if is_private_project(self.records, plan["project_id"])
                    else "remote_disabled")
            raise ModelConfigurationError(code)
        if plan['target']['model'] and evidence_contract_version(plan.get('policy_versions', {}).get('compose')) in {
            '@20', '@21', '@22', '@23', '@24', '@25', '@26', '@27', '@28', '@29', '@30', '@31',
            '@32', '@33', '@34', '@35', '@36',
        }:
            if self._answer_output_budget(plan['target']) != plan.get('answer_output_budget'):
                raise ValueError('grounded_output_budget_changed')
        if self.ask_target() != plan["target"]:
            raise ModelConfigurationError("ask_model_target_changed")
        if plan.get("profile") is not None:
            from .v2.profile import validate_profile
            validate_profile(self.profile_owner.records, self.profile_owner.service, plan["profile"])
        if plan.get("overview_guard") is not None:
            plan["overview_guard"]()
        if plan.get("bookshelf_guard") is not None:
            plan["bookshelf_guard"]()
        if plan.get("history_guard") is not None:
            plan["history_guard"]()
        pack_rows = [row for row in plan['chosen'] if row.get('situation_pack')]
        if pack_rows:
            from .v2.situation_packs import validate as validate_situation_pack
            from .v2.policies.situation_pack import version_for_compose
            pack = plan.get('_situation_pack')
            if (pack is None or pack['project_id'] != plan['project_id'] or pack_rows != pack['rows']
                    or pack['policy'] != version_for_compose(plan.get('policy_versions', {}).get('compose'))):
                raise RecognitionConflict('situation_pack_binding_changed')
            validate_situation_pack(self, pack, pack_rows)
        self._validate_ask_sources(plan)
        if plan.get('initial_answer_proof') is not None:
            from .v2.initial_answer import validate_plan
            validate_plan(self, plan)
        if 'raw_answer_proof' in plan:
            from .v2.raw_fast_path import validate_raw_plan
            validate_raw_plan(self, plan)
        if 'evidence_answer_proof' in plan:
            from .v2.evidence_fast_path import validate_evidence_plan
            validate_evidence_plan(self, plan)

    def _validate_ask_sources(self, plan, *, local_only=False):
        project_id = plan["project_id"]
        selected = [candidate["entry"] for candidate in plan["chosen"]
                    if candidate["kind"] not in {"recognition", "search"} and not candidate.get('inspiration')]
        current_entries = {(entry["kind"], entry["id"]): entry for entry in self.query_entries(project_id, selected=selected)}
        authority = SourceEgressService(self.records)
        generation_allowed = {}
        for candidate in plan["chosen"]:
            if candidate['kind'] == 'search':
                if not callable(plan.get('search_guard')):
                    raise RecognitionConflict('search_proof_missing')
                continue
            frozen = candidate["entry"]
            own_scope = candidate.get("scope", plan["scope"])
            if candidate.get('inspiration'):
                from .v2.inspirations import validate_inspiration
                validate_inspiration(self.records, project_id, candidate,
                                     remote=not local_only and plan['target']['execution_location'] == 'remote')
                continue
            if not local_only and is_private_project(self.records, own_scope.project_id):
                raise RecognitionError("source excluded from recall during question")
            if not local_only and plan["target"]["execution_location"] == "remote":
                # 仅本次来源复验按项目复用；me独立检查，下一chunk重新读取。
                if own_scope.project_id not in generation_allowed:
                    generation_allowed[own_scope.project_id] = egress_allowed(
                        self.records, self.models, own_scope.project_id, "generation")
                if not generation_allowed[own_scope.project_id]:
                    raise ModelConfigurationError("remote_disabled")
            if candidate["kind"] != "recognition":
                current_snapshot = self.original_snapshot(own_scope,frozen,authority)
                if current_snapshot != candidate["snapshot"]:
                    raise RecognitionConflict("original privacy changed during question")
                if current_snapshot is not None:
                    authority.validate_snapshot(own_scope,current_snapshot)
                    if not local_only:
                        authority.require(current_snapshot,"generation")
            if candidate["kind"] == "recognition":
                if candidate.get('time_scope'):
                    from .v2.insight_validity import read_validity, COLLECTION
                    marker = self.records.read(COLLECTION, frozen['id'])
                    if ((marker.revision if marker else 0) != candidate['validity_revision']
                            or read_validity(self.records, frozen['id']) != candidate['validity']):
                        raise RecognitionConflict('insight validity changed during question')
                if is_recall_excluded(self.records, own_scope, frozen["id"]) and not (candidate.get("bookshelf") and plan.get("bookshelf_guard")):
                    raise RecognitionError("source excluded from recall during question")
                authority.validate_snapshot(own_scope, candidate["snapshot"])
                if not local_only:
                    authority.require(candidate["snapshot"], "generation")
                recognition = self.service.get_recognition(scope=own_scope, recognition_id=frozen["id"])
                current = recognition.retrieval_projection() if recognition is not None and recognition.authorized else None
            else:
                recall_documents = [frozen["id"]] if candidate["kind"] == "document" else candidate.get("document_ids", [])
                if _documents_forgotten(self.records, recall_documents):
                    raise RecognitionError("source excluded from recall during question")
                current = current_entries.get((frozen["kind"], frozen["id"]))
            if (current is None or current.get("revision") != frozen["revision"]
                    or current.get("content") != frozen["content"]
                    or current.get("title") != frozen.get("title")
                    or current.get("item_id") != frozen.get("item_id")
                    or current.get("item_revision") != frozen.get("item_revision")):
                raise RecognitionError("source changed during question")
        # 普通材料读取后复验搜索证明；空材料与直接调用也保留这次末端检查。
        if plan.get('search_guard') is not None:
            plan['search_guard']()

    def mark_ask_receipt(self, preview_id: str, status: str, *, usage: dict | None = None, unverified_claims=None) -> None:
        if unverified_claims is not None and (type(unverified_claims) is not int or unverified_claims < 0):
            raise ValueError('unverified_claims_invalid')
        with self.receipt_records.begin() as tx:
            row = tx.read("workspace_ask_receipts", preview_id)
            if row is None:
                return
            payload = {**row.payload, "status": status, "updated_at": _now()}
            if usage is not None:
                payload["usage"] = usage
            if unverified_claims is not None:
                payload['unverified_claims'] = unverified_claims
            tx.put("workspace_ask_receipts", preview_id, payload, expected_revision=row.revision)
            tx.commit()

    def _closed_shared_answer_stop(self, interrupted):
        from backend.shared.llm.model_transport import is_provider_closed_witness

        active = ACTIVE_ANSWER.get()
        if (self.origin_admission is None or active is None or interrupted.interruption != 'stopped'
                or not is_provider_closed_witness(interrupted.close_witness)):
            return False
        request, store, owner, handles = active
        state = self.execution_owner.answer_turns.application.state
        runtime = state.ai_runtime
        lease = runtime._run_lease_context.get()
        identity = request['turn_id']
        stops = runtime.product_stops
        return (owner is self.execution_owner and stops is not None and store is state.ai_turn_store
            and stops.records is self.receipt_records and stops.store is store
            and lease is not None and lease.turn_id == identity and store.assert_active_run_lease(lease) is not None
            and stops.requested(identity) and any(getattr(call, 'close_witness', None) is interrupted.close_witness
                and getattr(call, 'interruption', None) == 'stopped' for call in handles.values()))

    async def execute_ask(self, preview_id: str, project_id: str, question: str, consent: bool, *, on_delta=None, continuation=None, on_retry=None):
        from .v2.shared_projects import SharedProjectError
        if ACTIVE_ANSWER.get() is None:
            from uuid import uuid5, NAMESPACE_URL
            with self.ask_preview_lock:
                preview = self.ask_previews.get(preview_id)
                if preview is None or preview["expires_monotonic"] <= time.monotonic():
                    raise HTTPException(409, "ask_preview_expired")
                if preview["project_id"] != project_id or preview["question"] != question:
                    raise HTTPException(404, "ask_preview_not_found")
                if preview["state"] == "completed":
                    return preview["result"]
                if preview["state"] != "pending":
                    raise HTTPException(409, "ask_preview_used")
            return await self.answer_turns.run(turn_id="turn-" + uuid5(NAMESPACE_URL, "workspace-ask:" + preview_id).hex, project=project_id,
                question=question, policy_versions=preview.get('policy_versions'),
                **({'admission_prepare': self.origin_admission.prepare,
                    'privacy_prepare': self.freeze_answer_privacy} if self.origin_admission is not None else {}),
                operation=lambda: self.execute_ask(preview_id, project_id, question, consent, on_delta=on_delta, on_retry=on_retry))
        with self.ask_preview_lock:
            plan = self.ask_previews.get(preview_id)
            if plan is None or plan["expires_monotonic"] <= time.monotonic():
                raise HTTPException(409, "ask_preview_expired")
            if plan["project_id"] != project_id or plan["question"] != question:
                raise HTTPException(404, "ask_preview_not_found")
            if plan["state"] == "completed":
                return plan["result"]
            if plan["state"] != "pending":
                raise HTTPException(409, "ask_preview_used")
            try:
                self.validate_ask_plan(plan)
            except SharedProjectError as failure:
                raise HTTPException(failure.status, str(failure)) from None
            except RecognitionError:
                raise HTTPException(409, "source_changed_retry") from None
            except ModelConfigurationError as failure:
                billing = model_billing_code(failure, ModelConfigurationError)
                if billing is not None:
                    raise HTTPException(model_billing_status(billing), billing) from None
                code = str(failure)
                raise HTTPException(409, code if code in {"remote_disabled", "private_project_remote_blocked"}
                                    else "ask_model_target_changed") from None
            if not plan['target']['model']:
                raise HTTPException(409, 'model_not_configured')
            with self.receipt_records.begin() as tx:
                tx.put("workspace_ask_receipts", preview_id, {
                    "id": preview_id, "project_id": project_id, "status": "started",
                    "created_at": _now(), "updated_at": _now(),
                    "consented_at": _now() if plan["target"]["execution_location"] == "remote" else None,
                    "consent_basis": {"scope": "global_setting", "settings_revision": {
                        "generation": plan["target"]["revision"], "mode": plan["target"]["mode_revision"]}},
                    "target": plan["target"],
                    "trace": plan.get("trace", []),
                    "sources": [{"kind": c["kind"], "id": c["entry"]["id"],
                                 "revision": c["entry"]["revision"],
                                 "item_revision": c["entry"].get("item_revision"),
                                 "windows": [{"start": w.start, "end": w.end} for w in c["windows"]],
                                 "coordinate_space": c.get("coordinate_space", "workspace_query_content_v1")}
                                for c in plan["chosen"]] + [
                                    {'kind':'recognition', 'id':item['id'], 'revision':item['revision'],
                                     'item_revision':None, 'windows':[], 'coordinate_space':'profile_block_v1'}
                                    for item in plan.get('profile', {}).get('items', [])],
                    "attempt": 1,
                }, expected_revision=0)
                tx.commit()
            plan["state"] = "running"

        chosen = plan["chosen"]
        answer_sources = [{"number": index, "type": c["kind"], "id": c["id"],
                           "title": c["title"], "excerpt": c["excerpt"], "href": c["href"],
                           "windows": [{"start": w.start, "end": w.end} for w in c["windows"]],
                           "start": c["windows"][0].start if c["windows"] else 0,
                           "end": c["windows"][0].end if c["windows"] else 0,
                           "match_in": c["match_in"],
                           **({"conditions": c["entry"]["conditions"]} if c["kind"] == "recognition" else {}),
                           "coordinate_space": c.get("coordinate_space", "workspace_query_content_v1")}
                          for index, c in enumerate(chosen, 1)]
        if 'evidence_answer_proof' in plan or 'raw_answer_proof' in plan:
            try:
                evidence_answer = 'evidence_answer_proof' in plan
                if evidence_answer:
                    from .v2.evidence_fast_path import frozen_result, INVOCATION
                    from .answer_proof import select_evidence_answer_input as select_input
                else:
                    from .v2.raw_fast_path import frozen_result, INVOCATION
                    from .answer_proof import select_raw_answer_input as select_input
                output, messages, metadata = frozen_result(self, plan)
                self.validate_ask_plan(plan)
                result = {'answer': output.answer.strip(),
                    **({'unverified_claims': 0, 'unverified_claim_spans': []}
                        if plan.get('policy_versions', {}).get('compose') in {'@37', '@38'} else {}),
                    'sources': [answer_sources[number - 1] for number in dict.fromkeys(output.citations)],
                    'model_used': True, 'model_usage': metadata.get('usage', {}),
                    'excluded_sources': plan['excluded_sources'],
                    'context': _ask_context(chosen, format_source_texts(chosen), messages,
                        metadata.get('context_budget'))}
                active_request, store, _, _ = ACTIVE_ANSWER.get()
                identity = active_request['turn_id']
                sent = store.get_immutable_payload(identity, 'answer-model-input-' + INVOCATION)
                received = store.get_immutable_payload(identity, 'answer-model-result-' + INVOCATION)
                capsule = store.get_immutable_payload(identity, 'answer-continuation-plan-v1')
                if select_input(store.get_request(identity), result,
                        sent[1] if sent else None, received[1] if received else None,
                        capsule[1] if capsule else None) is None:
                    raise ValueError('evidence_answer_public_binding_changed' if evidence_answer
                                     else 'raw_answer_public_binding_changed')
                self.mark_ask_receipt(preview_id, 'completed', usage=result['model_usage'],
                    **({'unverified_claims': 0} if plan.get('policy_versions', {}).get('compose') in {'@37', '@38'} else {}))
                with self.ask_preview_lock:
                    plan.update(result=result, state='completed', chosen=[])
                if on_delta is not None:
                    on_delta(result['answer'])
                return result
            except RecognitionError:
                self.mark_ask_receipt(preview_id, 'failed')
                plan['state'] = 'failed'
                raise HTTPException(409, 'source_changed_retry') from None
            except (ValueError, ModelConfigurationError) as failure:
                self.mark_ask_receipt(preview_id, 'failed')
                plan['state'] = 'failed'
                if isinstance(failure, SharedProjectError):
                    raise HTTPException(failure.status, str(failure)) from None
                billing = model_billing_code(failure, ModelConfigurationError)
                if billing is not None:
                    raise HTTPException(model_billing_status(billing), billing) from None
                raise HTTPException(502, 'answer_generation_failed') from None
        with stage("prompt_build"):
            source_texts = format_source_texts(chosen)
            messages = [{"role": "system", "content": get('compose')(ask_instruction, chosen)},
                        {"role": "user", "content": get('compose')(_ask_user_text, source_texts, question, plan.get('history', ''))}]
            from .v2.profile import profile_messages
            messages = profile_messages(plan.get("profile", {}), messages)
            if plan.get('part_context'):
                messages.insert(1 if plan.get('profile', {}).get('text') else 0,
                    {'role':'user', 'content':plan['part_context']['text']})
        invocation_key = continuation['invocation_key'] if continuation else 'answer'
        publication_version = plan.get('policy_versions', {}).get('compose')
        compose_version = evidence_contract_version(publication_version)
        publication = {}
        review_required = compose_version in {'@12', '@14', '@15', '@16', '@17', '@18', '@19', '@20', '@21', '@22', '@23', '@24', '@25', '@26', '@27', '@28', '@29', '@30', '@31', '@32', '@33', '@34', '@35', '@36'}
        response_model = answer_response_model(plan.get('policy_versions', {}).get('compose'))
        if continuation:
            # 续答恢复同轮实际冻结的合同，不把旧两字段输出升级为新合同。
            active_request, turn_store, _, _ = ACTIVE_ANSWER.get()
            frozen_input = turn_store.get_immutable_payload(active_request['turn_id'], 'answer-model-input-answer')
            if frozen_input is None or not isinstance(frozen_input[1].get('response_schema'), dict):
                raise ValueError('answer_response_schema_unavailable')
            response_model = answer_response_model(None, frozen_schema=frozen_input[1].get('response_schema'))
            messages = get('retry')({'kind': 'continue_messages', 'messages': continuation['messages'],
                'partial': continuation['partial']})
            if review_required:
                if continuation['partial'] or response_model is not (FocusedReferencedFactsOutput if compose_version in {'@27', '@28', '@29', '@30', '@31', '@32', '@33', '@34', '@35', '@36'} else FirstReferencedFactsOutput if compose_version == '@26' else FirstFactsOutput if compose_version in {'@24', '@25', '@26', '@27', '@28', '@29', '@30', '@31', '@32', '@33', '@34', '@35', '@36'} else EvidencePartitionOutput if compose_version in {'@18', '@19', '@20', '@21', '@22', '@23', '@24', '@25', '@26', '@27', '@28', '@29', '@30', '@31', '@32', '@33', '@34', '@35', '@36'} else SourceQuoteExtraction if compose_version in {'@15', '@16', '@17', '@18', '@19', '@20', '@21', '@22', '@23', '@24', '@25', '@26', '@27', '@28', '@29', '@30', '@31', '@32', '@33', '@34', '@35', '@36'} else AskOutput):
                    raise ValueError('answer_review_continuation_unavailable')
                # 新合同没有公开草稿段落；恢复同轮键可复用已完成草稿及审核，不另发草稿调用。
                messages, invocation_key, continuation = frozen_input[1]['messages'], 'answer', None
        evidence_first = response_model is EvidenceFirstAskOutput
        rejected_usage = None
        review_started, review_usage = False, None
        context_messages = messages
        partition_catalog, partition_tokens = None, None
        try:
            if compose_version in {'@18', '@19', '@20', '@21', '@22', '@23', '@24', '@25', '@26', '@27', '@28', '@29', '@30', '@31', '@32', '@33', '@34', '@35', '@36'}:
                if continuation is None:
                    messages = build_partition_messages(chosen, question, history=plan.get('history', ''),
                        profile=plan.get('profile', {}), part_context=plan.get('part_context'), compose_version=compose_version)
                context_messages = messages
                partition_catalog = build_evidence_catalog(chosen, compose_version=compose_version)
                partition_tokens = partition_output_tokens(partition_catalog)
            if self.origin_admission is not None or compose_version in {'@15', '@16', '@17', '@18', '@19', '@20', '@21', '@22', '@23', '@24', '@25', '@26', '@27', '@28', '@29', '@30', '@31', '@32', '@33', '@34', '@35', '@36'}:
                from .kernel.answer_continuations import PLAN_KIND, save_plan
                active_request, turn_store, _, _ = ACTIVE_ANSWER.get()
                if turn_store.get_immutable_payload(active_request['turn_id'], PLAN_KIND) is None:
                    frozen_request = turn_store.get_request(active_request['turn_id'])
                    if (not isinstance(frozen_request, dict)
                            or frozen_request.get('turn_id') != active_request['turn_id']
                            or plan.get('policy_versions') != frozen_request.get('policy_versions')
                            or plan.get('scope') != WorkScope('local-user', project_id)):
                        raise ValueError('answer_plan_freeze_binding_changed')
                    # 普通问答和提醒没有线程历史；非空历史必须由工作台原入口冻结其真实证明。
                    if (plan.get('history', '') != '' or plan.get('history_count', 0) != 0
                            or plan.get('history_guard') is not None):
                        raise ValueError('answer_history_freeze_unavailable')
                    save_plan(self, active_request['turn_id'], plan, {'text': '', 'turns': []},
                        request=active_request, store=turn_store,
                        runtime=self.answer_turns.application.state.ai_runtime)
            review_budget = get('compose')(None, operation='review_budget') if review_required else None
            if compose_version in {'@14', '@15', '@16', '@17', '@18', '@19', '@20', '@21', '@22', '@23', '@24', '@25', '@26', '@27', '@28', '@29', '@30', '@31', '@32', '@33', '@34', '@35', '@36'}:
                review_budget = plan.get('budget')
                if type(review_budget) is not int or review_budget <= 0:
                    raise ValueError('answer_review_budget_unavailable')
                if review_input_tokens(messages, response_model=response_model) > review_budget:
                    raise ValueError('answer_draft_budget_exceeded')
            if compose_version in {'@18', '@19', '@20', '@21', '@22', '@23', '@24', '@25', '@26', '@27', '@28', '@29', '@30', '@31', '@32', '@33', '@34', '@35', '@36'}:
                output_limit = (grounded_output_limit(plan, review_input_tokens(messages, response_model)) if compose_version in {'@20', '@21', '@22', '@23', '@24', '@25', '@26', '@27', '@28', '@29', '@30', '@31', '@32', '@33', '@34', '@35', '@36'}
                    else 512 if plan['target']['execution_location'] == 'local' else 7000)
                required_output = (grounded_output_minimum(partition_catalog, compose_version=compose_version) if compose_version in {'@20', '@21', '@22', '@23', '@24', '@25', '@26', '@27', '@28', '@29', '@30', '@31', '@32', '@33', '@34', '@35', '@36'} else partition_tokens)
                if compose_version in {'@23', '@24', '@25', '@26', '@27', '@28', '@29', '@30', '@31', '@32', '@33', '@34', '@35', '@36'}:
                    # 旧首全集或26稀疏首外壳各按真实合同准入，事实容量仍须首后重核。
                    required_output = max(required_output, first_facts_output_minimum(partition_catalog, compose_version=compose_version) if compose_version in {'@24', '@25', '@26', '@27', '@28', '@29', '@30', '@31', '@32', '@33', '@34', '@35', '@36'} else partition_tokens)
                if required_output > output_limit:
                    raise ValueError('evidence_partition_output_budget_exceeded')
                # 首wire前核真实Schema与最小外壳；空facts只是预估，首后重核完整原件，不换资料。
                worst_partition = {'selected_ids': [unit['id'] for unit in partition_catalog['units']],
                    'irrelevant_ids': [], 'uncertain_ids': []}
                worst_review = build_partition_messages(chosen, question, history=plan.get('history', ''),
                    profile=plan.get('profile', {}), part_context=plan.get('part_context'), compose_version=compose_version,
                    **({'first_output': first_fact_empty(compose_version, partition_catalog)} if compose_version in {'@24', '@25', '@26', '@27', '@28', '@29', '@30', '@31', '@32', '@33', '@34', '@35', '@36'} else {'partition': worst_partition}))
                if review_input_tokens(worst_review, response_model=final_response_model(compose_version, question)) + 3 > review_budget:
                    raise ValueError('answer_review_budget_exceeded')
            dispatched_at = time.perf_counter()

            def generate():
                _record_elapsed("gateway_send", dispatched_at)
                started = time.perf_counter()
                first_seen = False
                # Legacy adapters emit their entire answer only after completion;
                # that callback cannot establish a streamed time-to-first-token.
                streaming = on_delta is not None and callable(getattr(self.models, "complete_stream", None))

                def measured_delta(text):
                    nonlocal first_seen
                    if streaming and text and not first_seen and not review_required:
                        first_seen = True
                        _record_elapsed("first_token", started)
                    # 新合同验收前缓冲公开输出，避免无效引文伴随的答案先到达界面。
                    if on_delta is not None and not evidence_first and not review_required:
                        on_delta(text)

                try:
                    return generate_answer(self.models, messages, response_model=response_model,
                        max_tokens=(output_limit if compose_version in {'@24', '@25', '@26', '@27', '@28', '@29', '@30', '@31', '@32', '@33', '@34', '@35', '@36'} else partition_tokens if compose_version in {'@18', '@19', '@20', '@21', '@22', '@23', '@24', '@25', '@26', '@27', '@28', '@29', '@30', '@31', '@32', '@33', '@34', '@35', '@36'} else min(get('compose')(None, operation='answer_contract')['draft_max_tokens'],
                            512 if plan["target"]["execution_location"] == "local" else 7000)
                            if compose_version in {'@14', '@15', '@16', '@17', '@18', '@19', '@20', '@21', '@22', '@23', '@24', '@25', '@26', '@27', '@28', '@29', '@30', '@31', '@32', '@33', '@34', '@35', '@36'} else 512 if plan["target"]["execution_location"] == "local" else 7000),
                        validate_current=lambda: self.validate_ask_plan(plan),
                        phase='first' if review_required else 'single', phase_logical=invocation_key,
                        on_delta=measured_delta if on_delta is not None and compose_version not in {'@15', '@16', '@17', '@18', '@19', '@20', '@21', '@22', '@23', '@24', '@25', '@26', '@27', '@28', '@29', '@30', '@31', '@32', '@33', '@34', '@35', '@36'} else None, invocation_key=invocation_key,
                        **({'on_retry': on_retry} if on_retry is not None else {}))
                finally:
                    _record_elapsed("generation", started)

            output, meta = await run_in_threadpool(generate)
            rejected_usage = meta.get('usage', {}) if evidence_first or review_required else None
            self.validate_ask_plan(plan)
            if evidence_first:
                output = accept_evidence_structure(output, chosen)
            if compose_version in {'@15', '@16', '@17', '@18', '@19', '@20', '@21', '@22', '@23', '@24', '@25', '@26', '@27', '@28', '@29', '@30', '@31', '@32', '@33', '@34', '@35', '@36'}:
                if compose_version in {'@18', '@19', '@20', '@21', '@22', '@23', '@24', '@25', '@26', '@27', '@28', '@29', '@30', '@31', '@32', '@33', '@34', '@35', '@36'}:
                    if compose_version in {'@24', '@25', '@26', '@27', '@28', '@29', '@30', '@31', '@32', '@33', '@34', '@35', '@36'}:
                        validate_first_facts(output, partition_catalog, chosen=chosen, question=question, compose_version=compose_version)
                    else:
                        validate_partition(output, partition_catalog)
                else:
                    verified_quote_bundle(output, chosen)
                extracted_output = output.model_dump()
                answer, citations = 'internal extraction', []
            else:
                answer, citations = output.answer, output.citations
            if continuation:
                answer = continuation['partial'] + answer
                if isinstance(citations, list):
                    citations = [*(int(square or fullwidth) for square, fullwidth in
                                   re.findall(r'\[(\d+)\]|【(\d+)】', continuation['partial'])),
                                 *citations]
                from .v2.followup import sum_usage
                meta = {**meta, 'usage': sum_usage(continuation['usage'], meta.get('usage', {}))}
            if (not isinstance(answer, str) or not answer.strip() or not isinstance(citations, list)
                    or any(type(number) is not int or number < 1 or number > len(answer_sources) for number in citations)):
                raise ValueError("invalid_answer")
            if review_required:
                reviewed = (build_partition_messages(chosen, question, history=plan.get('history', ''),
                    profile=plan.get('profile', {}), part_context=plan.get('part_context'), compose_version=compose_version,
                    **({'first_output': output.model_dump()} if compose_version in {'@24', '@25', '@26', '@27', '@28', '@29', '@30', '@31', '@32', '@33', '@34', '@35', '@36'} else {'partition': output.model_dump()})) if compose_version in {'@18', '@19', '@20', '@21', '@22', '@23', '@24', '@25', '@26', '@27', '@28', '@29', '@30', '@31', '@32', '@33', '@34', '@35', '@36'} else
                    quote_answer_messages(messages, output.model_dump(), chosen, compose_version=compose_version, question=question) if compose_version in {'@15', '@16', '@17', '@18', '@19', '@20', '@21', '@22', '@23', '@24', '@25', '@26', '@27', '@28', '@29', '@30', '@31', '@32', '@33', '@34', '@35', '@36'} else
                    review_messages(messages, output.model_dump(), get('compose')(None, operation='review_instruction')))
                final_model = final_response_model(compose_version, question)
                if review_input_tokens(reviewed, response_model=final_model) > review_budget:
                    raise ValueError('answer_review_budget_exceeded')
                review_started = True
                final_output_limit = (grounded_output_limit(plan, review_input_tokens(reviewed, final_model))
                    if compose_version in {'@20', '@21', '@22', '@23', '@24', '@25', '@26', '@27', '@28', '@29', '@30', '@31', '@32', '@33', '@34', '@35', '@36'} else None)
                if compose_version == '@32':
                    from .v2.answer_evidence import review_output_minimum
                    if review_output_minimum(partition_catalog, extracted_output, chosen=chosen, question=question) > final_output_limit:
                        raise ValueError('grounded_output_budget_exceeded')
                if compose_version in {'@24', '@25', '@26', '@27', '@28', '@29', '@30', '@31', '@32', '@33', '@34', '@35', '@36'} and grounded_output_minimum(partition_catalog, compose_version=compose_version) > final_output_limit:
                    raise ValueError('grounded_output_budget_exceeded')
                def review():
                    return generate_answer(self.models, reviewed, response_model=final_model,
                        max_tokens=(final_output_limit if final_model in (GroundedAnswerOutput, GroundedUsageAnswerOutput, GroundedScopeAnswerOutput, ReviewedScopeAnswerOutput, ReviewedReferencedScopeOutput, FocusedReviewedScopeOutput, ReconstructedReviewedOutput) else partition_tokens if final_model is EvidencePartitionOutput else
                            512 if plan['target']['execution_location'] == 'local' else 7000),
                        validate_current=lambda: self.validate_ask_plan(plan), invocation_key=REVIEW_KEY,
                        phase='final-review', phase_logical=REVIEW_KEY,
                        **({'on_retry': on_retry} if on_retry is not None else {}))
                output, reviewed_meta = await run_in_threadpool(review)
                review_usage = reviewed_meta.get('usage', {})
                from .v2.followup import sum_usage
                rejected_usage = sum_usage(rejected_usage, review_usage)
                self.validate_ask_plan(plan)
                if final_model in (GroundedAnswerOutput, GroundedUsageAnswerOutput, GroundedScopeAnswerOutput, ReviewedScopeAnswerOutput, ReviewedReferencedScopeOutput, FocusedReviewedScopeOutput, ReconstructedReviewedOutput):
                    if final_model in (ReviewedScopeAnswerOutput, ReviewedReferencedScopeOutput, FocusedReviewedScopeOutput, ReconstructedReviewedOutput):
                        projection = {}
                        output = reviewed_scope_answer(output, partition_catalog, extracted_output,
                            chosen=chosen, question=question, compose_version=publication_version,
                            **({'_on_projection': projection.update} if compose_version in {'@35', '@36'} else {}))
                        if projection:
                            plan['trace'][0]['calendar_review'] = projection
                    elif final_model is GroundedScopeAnswerOutput:
                        output = grounded_scope_answer(output, partition_catalog, extracted_output, chosen=chosen)
                    elif final_model is GroundedUsageAnswerOutput:
                        output = grounded_usage_answer(output, partition_catalog, extracted_output, chosen=chosen)
                    if plan.get('initial_answer_proof') is not None:
                        from .v2.initial_answer import validate_output
                        validate_output(plan, output, partition_catalog)
                    output = render_grounded_answer(output, partition_catalog, first_fact_partition(extracted_output, partition_catalog, compose_version=compose_version) if compose_version in {'@24', '@25', '@26', '@27', '@28', '@29', '@30', '@31', '@32', '@33', '@34', '@35', '@36'} else extracted_output,
                        max_output_tokens=final_output_limit, chosen=chosen, **get('compose')(None,
                            operation='grounded_render', question=question),
                        **({'_on_publication': publication.update} if publication_version in {'@37', '@38'} else {}))
                elif final_model is EvidencePartitionOutput:
                    output = render_partition(output, partition_catalog,
                        **get('compose')(None, question, operation='render_limits',
                            execution_location=plan['target']['execution_location']))
                elif final_model is not AskOutput:
                    output = render_coverage(output, extracted_output, chosen,
                        **get('compose')(None, question, operation='render_limits',
                            execution_location=plan['target']['execution_location']))
                answer, citations = output.answer, output.citations
                if (not isinstance(answer, str) or not answer.strip() or not isinstance(citations, list)
                        or any(type(number) is not int or not 1 <= number <= len(answer_sources) for number in citations)):
                    raise ValueError('invalid_review_answer')
                active_request, turn_store, _, _ = ACTIVE_ANSWER.get()
                frozen_request = turn_store.get_request(active_request['turn_id'])
                if not isinstance(frozen_request, dict) or frozen_request.get('turn_id') != active_request['turn_id']:
                    raise ValueError('answer_review_turn_binding_changed')
                frozen = [turn_store.get_immutable_payload(active_request['turn_id'], kind) for kind in (
                    'answer-model-input-answer', 'answer-model-result-answer',
                    'answer-model-input-' + REVIEW_KEY, 'answer-model-result-' + REVIEW_KEY)]
                public_proof = {'answer': answer.strip(), 'sources': [{'number': number} for number in dict.fromkeys(citations)], **publication}
                selected = select_answer_input(frozen_request, public_proof,
                    *(payload[1] if payload else None for payload in frozen),
                    capsule=(turn_store.get_immutable_payload(active_request['turn_id'], 'answer-continuation-plan-v1') or (None, None))[1])
                if frozen[-2] is None or selected is not frozen[-2][1]:
                    raise ValueError('answer_review_final_binding_changed')
                messages, meta = reviewed, {**reviewed_meta, 'usage': rejected_usage}
            if (evidence_first or review_required) and on_delta is not None:
                if review_required:
                    _record_elapsed('first_token', dispatched_at)
                on_delta(output.answer.strip())
            result = {"answer": answer.strip(), "sources": [answer_sources[number - 1]
                      for number in dict.fromkeys(citations)], "model_used": True,
                      **publication,
                      "model_usage": meta.get("usage", {}), "excluded_sources": plan["excluded_sources"],
                      "context": _ask_context(chosen, source_texts, messages, meta.get("context_budget"),
                          plan.get("history", ""), plan.get("history_count", 0), plan.get("profile"), plan.get('part_context'),
                          review_base=context_messages if review_required else None)}
            if any(candidate.get('supplemented') for candidate in chosen) and ACTIVE_ANSWER.get() is not None:
                result['context']['feedback'] = {'turn_id': ACTIVE_ANSWER.get()[0]['turn_id'],
                                                 'project_id': project_id}
            self.mark_ask_receipt(preview_id, "completed", usage=result["model_usage"],
                **({'unverified_claims': publication['unverified_claims']} if publication else {}))
            with self.ask_preview_lock:
                plan["result"] = result
                plan["state"] = "completed"
                plan["chosen"] = []  # Idempotent replay needs only the bounded public result.
            return result
        except ModelInterrupted as interrupted:
            if review_required and interrupted.interruption != 'stopped':
                try:
                    self.validate_ask_plan(plan)
                    error = HTTPException(502, 'answer_generation_failed')
                except RecognitionError:
                    error = HTTPException(409, 'source_changed_retry')
                except ModelConfigurationError as failure:
                    code = str(failure)
                    billing = model_billing_code(failure, ModelConfigurationError)
                    error = (HTTPException(model_billing_status(billing), billing) if billing is not None else
                        HTTPException(409, code) if code in {
                        'ask_model_target_changed', 'remote_disabled', 'private_project_remote_blocked'
                    } else HTTPException(502, 'answer_generation_failed'))
            else:
                source_lost = False
                try:
                    self.validate_ask_plan(plan)
                except (RecognitionError, SharedProjectError):
                    if not self._closed_shared_answer_stop(interrupted):
                        raise
                    source_lost = True
                observation = answer_observation(invocation_key)
                from .v2.followup import sum_usage
                usage = sum_usage(*observation['observations'])
                if continuation:
                    usage = sum_usage(continuation['usage'], usage)
                if not observation['complete']:
                    usage['observed_only'] = True
                self.mark_ask_receipt(preview_id, 'failed', usage=usage)
                with self.ask_preview_lock:
                    plan['state'] = 'failed'
                if source_lost:
                    # 原执行保存实际关闭证明，失效来源不再生成新的公开片段。
                    raise interrupted
                return {'answer': None, 'partial': (continuation['partial'] if continuation else '') + (interrupted.partial
                        if interrupted.interruption == 'stopped' or not evidence_first else ''),
                    'interruption': interrupted.interruption, 'sources': [],
                    'model_used': True, 'model_usage': usage, 'excluded_sources': plan['excluded_sources'],
                    'context': _ask_context(chosen, source_texts, messages, None,
                        plan.get('history', ''), plan.get('history_count', 0), plan.get('profile'))}
        except SharedProjectError as failure:
            error = HTTPException(failure.status, str(failure))
        except RecognitionError:
            error = HTTPException(409, "source_changed_retry")
        except ModelConfigurationError as failure:
            code = str(failure)
            billing = model_billing_code(failure, ModelConfigurationError)
            if plan["target"]["execution_location"] == "remote" and code in {
                "model_configuration_changed_before_request", "model_egress_remote_not_consented"
            }:
                if not egress_allowed(self.records, self.models, plan["project_id"], "generation"):
                    code = "private_project_remote_blocked" if is_private_project(self.records, plan["project_id"]) else "remote_disabled"
                elif code == "model_configuration_changed_before_request" or self.ask_target() != plan["target"]:
                    code = "ask_model_target_changed"
            error = (HTTPException(model_billing_status(billing), billing) if billing is not None else
                HTTPException(409, code) if code in {"ask_model_target_changed", "remote_disabled", "private_project_remote_blocked"}
                else HTTPException(502, "answer_generation_failed"))
        except Exception as failure:
            from .answer_diagnostics import log_answer_validation_failure
            log_answer_validation_failure(failure, compose_version=publication_version)
            error = HTTPException(502, "answer_generation_failed")
        try:
            if review_required and review_started and review_usage is None:
                from .v2.followup import sum_usage
                observation = answer_observation(REVIEW_KEY)
                rejected_usage = sum_usage(rejected_usage, *observation['observations'])
                if not observation['complete']:
                    rejected_usage['observed_only'] = True
            elif (evidence_first or review_required) and rejected_usage is None:
                # Schema 解析或模型内部复验可能在返回 metadata 前失败，仍保留已观察到的用量。
                observation = answer_observation(invocation_key)
                from .v2.followup import sum_usage
                rejected_usage = sum_usage(*observation['observations'])
                if continuation:
                    rejected_usage = sum_usage(continuation['usage'], rejected_usage)
                if not observation['complete']:
                    rejected_usage['observed_only'] = True
            self.mark_ask_receipt(preview_id, "failed", usage=rejected_usage)
        finally:
            with self.ask_preview_lock:
                plan["state"] = "failed"
        raise error

    async def ask_preview(self, body: dict):
        project_id = _project(body.get("project_id", "default"))
        question = _text(body.get("question"), "question")
        if len(question) > 1000:
            raise HTTPException(400, "question_too_long")
        plan = self.prepare_ask(project_id, question)
        from .v2.situation_packs import attach
        attach(plan)
        if not plan["chosen"] and not plan.get("profile", {}).get("text") and not plan.get('part_context'):
            return self.public_ask_preview("", plan)
        preview_id = self.store_ask_preview(plan)
        return self.public_ask_preview(preview_id, plan)

    async def ask(self, body: dict):
        project_id = _project(body.get("project_id", "default"))
        question = _text(body.get("question"), "question")
        if len(question) > 1000:
            raise HTTPException(400, "question_too_long")
        preview_id = body.get("preview_id")
        if preview_id is not None:
            if not isinstance(preview_id, str) or not re.fullmatch(r"ask-[0-9a-f]{32}", preview_id):
                raise HTTPException(400, "invalid_ask_preview_id")
            return await self.execute_ask(preview_id, project_id, question,
                                          True)
        if (self.ask_target()["execution_location"] == "remote"
                and is_private_project(self.records, project_id)):
            raise HTTPException(409, "private_project_remote_blocked")
        plan = self.prepare_ask(project_id, question)
        from .v2.situation_packs import attach
        attach(plan)
        if not plan["chosen"] and not plan.get("profile", {}).get("text") and not plan.get('part_context'):
            return self.public_ask_preview("", plan)
        preview_id = self.store_ask_preview(plan)
        return await self.execute_ask(preview_id, project_id, question, True)
