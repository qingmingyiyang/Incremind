"""Intake and model processing orchestration; no route registration."""

from __future__ import annotations

from core.storage_provider.source_retrieval_index import project_original

import asyncio
import base64
from copy import deepcopy
import json
import mimetypes
import os
import sqlite3
import time
from concurrent.futures import ThreadPoolExecutor
from contextvars import copy_context, ContextVar
from functools import partial, wraps
from pathlib import Path
from types import MappingProxyType, SimpleNamespace
from urllib.parse import urlsplit, urlunsplit
from uuid import uuid4
from fastapi import File, Form, HTTPException, UploadFile
from starlette.concurrency import run_in_threadpool
from .model_config import ModelConfigurationError
from .processing_lease import ProcessingLeaseConflict
from backend.memory_app.workspace_media_url import media_platform
from core.product_core.local_document_text_extractor import BuiltinDocumentTextExtractor, LocalDocumentInputError
from core.product_core.cloud_asr_provider_settings import DEEPSEEK_ASR_MODEL
from . import workspace_audio as audio
from . import workspace_generation as generation
from . import workspace_links as links
from .workspace_contracts import _COLLECTION, _MAX_FILE, _MAX_TEXT, _now, _project, _public, _text, _optional_title
from .privacy_policy import egress_allowed, is_private_project


_PROCESSING_HEARTBEAT_INTERVAL = 10
_PROCESSING_HEARTBEAT_RETRY_INTERVAL = 1
_PROCESSING_HEARTBEAT_MAX_RETRIES = 3
_PROCESSING_HEARTBEAT_DRAIN_TIMEOUT = 10
# Shared execution capacity, not request-local pools. Model/ASR work must not
# consume the workers needed to renew or interrupt its own lease.
_LEASE_EXECUTOR = ThreadPoolExecutor(max_workers=2, thread_name_prefix="workspace-lease")
_INTAKE_BUDGET = ContextVar('workspace_intake_budget', default=None)


def _admitted(operation):
    @wraps(operation)
    async def run(owner, *args, **kwargs):
        if owner.admission is None:
            return await operation(owner, *args, **kwargs)
        async with owner.admission() as check:
            token = _INTAKE_BUDGET.set(check)
            try:
                return await operation(owner, *args, **kwargs)
            finally:
                _INTAKE_BUDGET.reset(token)
    return run


def _check_intake_bytes(size):
    check = _INTAKE_BUDGET.get()
    if check is not None:
        check(size)


def _upload_name(value):
    name = Path(value or 'upload').name
    suffix = Path(name).suffix
    stem = name[:-len(suffix)] if suffix else name
    # 显示名只缩短主名，类型判断和原件路径继续使用真实后缀。
    return stem[:max(0, 180 - len(suffix))] + suffix


async def _run_lease_operation(operation, *args):
    return await asyncio.get_running_loop().run_in_executor(
        _LEASE_EXECUTOR, copy_context().run, operation, *args)


def _authorization_snapshot(models, asr_target):
    public = getattr(models, "public", None)
    configuration = public() if callable(public) else {}
    # ASR settings live in the existing cloud provider store rather than in
    # ModelConfiguration. Adapt that actual target to the shared privacy gate.
    return {**configuration, "asr": {"enabled": asr_target is not None}}


def _settings_revision(configuration):
    return {"generation": configuration.get("generation", {}).get("revision", 0),
            "mode": configuration.get("generation_mode", {}).get("revision", 0)}


def _sqlite_lock_contention(exc: sqlite3.OperationalError) -> bool:
    code = getattr(exc, "sqlite_errorcode", None)
    if isinstance(code, int):
        return (code & 0xFF) in {sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED}
    # Older adapters/test doubles may omit SQLite's structured error code.
    return str(exc).lower() in {"database is locked", "database table is locked", "database is busy"}


async def _read_existing_source(owner, item, project_id, item_id, run_id, asr_target, checkpoint, validate_remote):
    return item, item["source_text"]


def _vision_requires_remote(owner, project_id, materials):
    from .source_egress import SourceEgressService
    from .v2.privacy import freeze_turn_materials, is_private_project

    records = owner.items.records
    if is_private_project(records, project_id):
        return False
    configuration = owner.models.vision_binding()
    if configuration['mode'] == 'remote' and configuration['has_key'] and egress_allowed(
            records, owner.models, project_id, 'vision'):
        return False
    allowed, _ = freeze_turn_materials(records, owner.models, project_id, materials,
        authority=SourceEgressService(records), purpose='generation')
    return bool(allowed)


async def _read_file_source(owner, item, project_id, item_id, run_id, asr_target, checkpoint, validate_remote):
    from backend.recognition import RecognitionConflict
    from backend.shared.llm.deepseek_tools import is_official_deepseek_base_url
    from backend.shared.llm.oxr_gateway import is_oxr_endpoint
    from .uploaded_media import original_path, UploadedImageReference
    from .v2.image_read import read_uploaded_images, effective_image_read, uploaded_images
    from .v2.privacy import freeze_turn_materials
    from .source_egress import SourceEgressService
    if Path(item.get('original_path', '')).suffix.lower() != '.pdf':
        return item, item['source_text']
    row = owner.items.item_for(item_id, project_id)
    materials = [{'type': 'original_item', 'id': item_id, 'revision': row.revision, 'project_id': project_id}]
    images = uploaded_images(owner.items.records, owner.runtime_root, project_id, materials)
    def validate():
        owner.items.processing_lease.guard(item_id, project_id, run_id)
        current = owner.items.item_for(item_id, project_id)
        if (current.revision != row.revision or current.payload['status'] != 'processing'
                or current.payload.get('processing_run_id') != run_id
                or uploaded_images(owner.items.records, owner.runtime_root, project_id, materials) != images):
            raise RecognitionConflict('image_original_changed')
    validate()
    retained = effective_image_read(owner.items.records, row)
    if retained is not None and retained['run_id'] == run_id:
        if retained['images'] != images:
            raise RecognitionConflict('image_original_changed')
        return item, retained['source_text']
    configuration = owner.models.vision_binding()
    # 资料资格沿用原 generation 上限，识图外发另查 vision 独立开关。
    allowed, _ = freeze_turn_materials(owner.items.records, owner.models, project_id, materials,
        authority=SourceEgressService(owner.items.records), purpose='generation')
    remote = (configuration['mode'] == 'remote' and configuration['has_key'] and bool(allowed)
        and egress_allowed(owner.items.records, owner.models, project_id, 'vision')
        and (is_oxr_endpoint(configuration.get('base_url') or '', configuration.get('model'))
             or is_official_deepseek_base_url(configuration.get('base_url') or '')))
    if remote:
        source = await run_in_threadpool(read_uploaded_images, owner, project_id, item_id, run_id, UploadedImageReference)
        source = _text(source, 'source_text')
        item = owner.items.update(item_id, project_id, {'processing'}, expected_run_id=run_id, source_text=source)
        return item, source
    # 私密或关闭外发时继续读取本机文本，扫描件明确报告无法提取。
    try:
        source = await run_in_threadpool(BuiltinDocumentTextExtractor().extract,
            original_path(owner.runtime_root, item), 'application/pdf')
    except LocalDocumentInputError as error:
        if error.code == 'document_text_empty':
            validate()
            if _vision_requires_remote(owner, project_id, materials):
                raise ValueError('vision_remote_disabled') from None
            raise ValueError('source_text_empty') from None
        raise
    validate()
    source = _text(source, 'source_text')
    if source != item['source_text']:
        item = owner.items.update(item_id, project_id, {'processing'}, expected_run_id=run_id, source_text=source)
    return item, source


async def _read_media_source(reader, owner, item, project_id, item_id, run_id, validate_remote):
    media = await run_in_threadpool(reader, item["media_request_url"], owner.runtime_root,
        project_id=project_id, item_id=item_id, run_id=run_id,
        validate_remote=lambda: validate_remote("asr"), models=owner.models)
    source = media["source_text"]
    if not isinstance(source, str) or not source.strip():
        raise ValueError("source_text_empty")
    raw = source
    source = source.strip()
    if len(source) > _MAX_TEXT:
        raise ValueError("source_text_too_large")
    sections = media.get('_source_sections')
    if sections is not None:
        from .v2.source_sections import trimmed_capture
        sections = trimmed_capture(raw, sections)
    item = owner.items.update(item_id, project_id, {"processing"}, expected_run_id=run_id,
        source_sections=sections,
        source_text=source, title=media["title"], url=media["canonical_url"],
        acquisition_method=media["acquisition_method"], content_kind=media["content_kind"],
        media_request_url=None)
    return item, source


async def _read_bilibili_source(owner, item, project_id, item_id, run_id, asr_target, checkpoint, validate_remote):
    from .workspace_bilibili_media import read_bilibili_media
    from .platform_sessions import PlatformSessions
    sessions = PlatformSessions(owner.items.records, owner.models.secrets)
    return await _read_media_source(partial(read_bilibili_media, with_sections=True, platform_sessions=sessions), owner, item, project_id, item_id, run_id, validate_remote)


async def _read_xiaohongshu_source(owner, item, project_id, item_id, run_id, asr_target, checkpoint, validate_remote):
    from .workspace_xhs_media import read_xiaohongshu_media
    from .platform_sessions import PlatformSessions
    sessions = PlatformSessions(owner.items.records, owner.models.secrets)
    return await _read_media_source(partial(read_xiaohongshu_media, platform_sessions=sessions), owner, item, project_id, item_id, run_id, validate_remote)


async def _read_audio_source(owner, item, project_id, item_id, run_id, asr_target, checkpoint, validate_remote):
    if checkpoint is not None:
        return item, checkpoint["text"]
    from .uploaded_media import original_path
    try:
        transcription_path = original_path(owner.runtime_root, item)
        original_identity = audio._audio_original_identity(transcription_path)
        if item["input_kind"] == "video" and not transcription_path.resolve().is_relative_to(owner.root.resolve()):
            raise ValueError("audio_transcription_evidence_invalid")
        if item["input_kind"] == "video" and asr_target is None:
            transcription_path, _ = await run_in_threadpool(audio._cloud_audio_derivative,
                transcription_path, owner.runtime_root, run_id)
        deepseek = bool(asr_target and asr_target.get('model') == DEEPSEEK_ASR_MODEL)

        def validate_audio_remote():
            validate_remote('asr')
            if deepseek and audio._audio_original_identity(original_path(owner.runtime_root, item)) != original_identity:
                raise ValueError('audio_transcription_evidence_invalid')

        audio_run_id = run_id
        if deepseek:
            await run_in_threadpool(validate_audio_remote)
            audio_run_id = await run_in_threadpool(audio._deepseek_audio_run, owner.items.records, project_id, item_id, run_id,
                                                   original_identity)

        output = await run_in_threadpool(audio._transcribe_output, transcription_path, owner.runtime_root,
            project_id, item_id, audio_run_id, validate_remote=validate_audio_remote, models=owner.models)
        source = str(output["text"]).strip()
        checkpoint = audio._make_audio_transcription(item, owner.runtime_root, audio_run_id, output, original_identity,
            store_kind="rebuild" if asr_target else "workspace_asr_internal")
        item = owner.items.update(item_id, project_id, {"processing"}, expected_run_id=run_id,
            source_text=source, audio_transcription=checkpoint)
        if audio._audio_original_identity(original_path(owner.runtime_root, item)) != original_identity:
            raise ValueError("audio_transcription_evidence_invalid")
    except ValueError as exc:
        if str(exc) in {"asr_unavailable", "remote_processing_target_changed", "audio_transcription_evidence_invalid"}:
            raise
        raise ValueError("audio_transcription_failed") from None
    except HTTPException:
        raise
    except Exception:
        raise ValueError("audio_transcription_failed") from None
    return item, source


async def _read_image_source(owner, item, project_id, item_id, run_id, asr_target, checkpoint, validate_remote):
    from core.product_core.local_ocr_provider import LocalOcrProviderError
    from .uploaded_media import UploadedImageReference, group_entries

    try:
        source = await run_in_threadpool(owner.read_images, project_id, item_id, run_id, UploadedImageReference)
    except LocalOcrProviderError as error:
        if str(error) in {'Windows OCR returned no text', 'local OCR provider returned empty text'}:
            row = owner.items.item_for(item_id, project_id)
            owner.items.processing_lease.guard(item_id, project_id, run_id)
            materials = [{'type': 'original_item', 'id': item_id, 'revision': row.revision, 'project_id': project_id}]
            if len(group_entries(owner.items.records, row.payload)) == 1 and _vision_requires_remote(
                    owner, project_id, materials):
                raise ValueError('vision_remote_disabled') from None
        raise ValueError('image_processing_failed') from None
    except Exception:
        # 外部异常可能带有原件路径或提供方内容，保留固定错误。
        raise ValueError('image_processing_failed') from None
    if not isinstance(source, str):
        raise ValueError('source_text_empty')
    if source:
        source = _text(source, "source_text")
    item = owner.items.update(item_id, project_id, {"processing"}, expected_run_id=run_id, source_text=source)
    return item, source


async def _read_xhs_images_source(owner, item, project_id, item_id, run_id, capture, binding, validate_remote):
    from backend.recognition import RecognitionError, RecognitionConflict
    from .uploaded_media import UploadedImageReference
    from .v2.image_read import read_uploaded_images, validate_image_request
    from .v2.source_sections import paired_input, build_xhs_capture
    from .workspace_xhs_media import _read_captured_note

    def validate():
        row = owner.items.item_for(item_id, project_id)
        if (row.payload.get('status') != 'processing' or row.payload.get('processing_run_id') != run_id
                or paired_input(owner.items.records, row) != binding):
            raise RecognitionConflict('comment_source_invalid')
        validate_remote('generation')
        return row

    validate()
    media = await run_in_threadpool(_read_captured_note, capture, owner.runtime_root,
        project_id=project_id, item_id=item_id, run_id=run_id, allow_nonvideo=True,
        validate_remote=lambda: validate_remote('asr'), models=owner.models)
    validate()
    if not isinstance(media['source_text'], str) or not media['source_text'].strip():
        raise ValueError('source_text_empty')
    if len(media['source_text']) > _MAX_TEXT:
        raise ValueError('source_text_too_large')
    unavailable, ocr, spans = False, '', []
    try:
        ocr, spans = await run_in_threadpool(read_uploaded_images, owner, project_id, item_id, run_id,
            UploadedImageReference, with_ranges=True)
    except (RecognitionError, ProcessingLeaseConflict, HTTPException):
        raise
    except Exception:
        # Provider/command failure may lose OCR, never current authority checks.
        validate()
        identity = {'kind': 'media.image_read', 'project': project_id,
            'key': 'image:' + item_id + ':' + run_id, 'purpose': 'vision'}
        turn = next((saved for saved in owner.items.records.list('v2_memory_turn_keys')
            if saved.payload['identity'] == identity), None)
        if turn is not None and owner.items.records.read('v2_image_read_bindings', turn.object_id) is not None:
            validate_image_request(owner.items.records, owner.models, turn.payload['request'])
        unavailable = True
    row = validate()
    sections = build_xhs_capture(owner.items.records, row, binding, media, ocr, spans,
        run_id=run_id, maximum=_MAX_TEXT, unavailable=unavailable)
    item = owner.items.update(item_id, project_id, {'processing'}, expected_run_id=run_id,
        source_text=sections['source_text'], source_sections=sections,
        title=media['title'], platform='xiaohongshu', acquisition_method=media['acquisition_method'],
        content_kind=media['content_kind'])
    return item, sections['source_text']


SOURCE_READERS = MappingProxyType({
    "text": _read_existing_source, "file": _read_file_source, "link": _read_existing_source,
    "image": _read_image_source, "video": _read_audio_source, "audio": _read_audio_source, "bilibili": _read_bilibili_source, "xiaohongshu": _read_xiaohongshu_source,
})


class GeneratedTaskFiles:
    def __init__(self, intake, proof):
        from .v2.external_task_files import QualifiedTaskFiles
        from .v2.external_workspace import validate_task_path
        if type(proof) is not QualifiedTaskFiles or proof.records is not intake.items.records:
            raise ValueError('generated_file_authority_invalid')
        self.intake, self.proof = intake, proof
        value = proof.validate(proof.records)
        if not value['files']:
            raise ValueError('generated_files_missing')
        self.payloads, self.attachments, self._identities = [], [], {}
        self._publication = None
        for ordinal, file in enumerate(value['files'], 1):
            data = base64.b64decode(file['content'], validate=True)
            name = Path(file['name']).name
            suffix = Path(name).suffix.lower()
            identity = 'workspace-agent-' + proof.request['turn_id'].removeprefix('turn-') + '-' + str(ordinal)
            path = intake.root / (identity + suffix)
            validate_task_path(path)
            created_identity = None
            try:
                with path.open('xb') as output:
                    output.write(data)
                    output.flush()
                    os.fsync(output.fileno())
                    actual = os.fstat(output.fileno())
                    created_identity = [actual.st_dev, actual.st_ino, actual.st_mode, actual.st_size, actual.st_mtime_ns]
            except FileExistsError:
                # 复用副本前，下一步会在实际打开的同一fd核验字节、身份及单链接。
                pass
            self._identities[str(path)] = self._managed_identity(path, data, expected_identity=created_identity)
            self.payloads.append(dict(id=identity, project_id=proof.request['scope']['project_id'],
                input_kind='file', title=_upload_name(name), source_text=data.decode('utf-8'),
                status='confirmed', draft=None, error=None, document_id=None,
                created_at=value['captured_at'], original_path=str(path), original_name=_upload_name(name)))
            self.attachments.append({'source_id': identity, 'name': file['name'], 'bytes': len(data)})
        self.inputs = {'immutable_ref': value['immutable_ref'], 'files': self.attachments}
        self._prepared = deepcopy((self.payloads, self.attachments, self.inputs, self._identities))

    def validate(self, tx):
        self.proof.validate(tx)
        if (self.payloads, self.attachments, self.inputs, self._identities) != self._prepared:
            raise ValueError('generated_file_authority_invalid')

    @staticmethod
    def _managed_identity(path, expected, *, expected_identity=None):
        from .v2.external_workspace import verify_task_material
        return verify_task_material(path, expected, expected_identity=expected_identity, require_single_link=True)

    def check_managed_files(self):
        for payload in self.payloads:
            path = Path(payload['original_path'])
            self._managed_identity(path, payload['source_text'].encode('utf-8'), expected_identity=self._identities[str(path)])

    def enlist(self, tx, operation, result):
        self.validate(tx)
        self._publication = (tx, operation, deepcopy(result), deepcopy(self.proof.value))

    def validate_publication(self, tx, document_id):
        from .v2.external_task_files import FILES_KIND
        if (self._publication is None or self._publication[0] is not tx or self._publication[2]['document_id'] != document_id
                or self.intake.items.records is not self.proof.records
                or (self.payloads, self.attachments, self.inputs, self._identities) != self._prepared
                or self.proof.value != self._publication[3]):
            raise ValueError('generated_file_authority_invalid')
        product = tx.read('v2_turns', self.proof.product_id)
        execution = tx.read('v2_task_executions', self.proof.product_id)
        operation = tx.read('v2_task_draft_operations', self._publication[1])
        value = self.proof.value
        if (product is None or execution is None or execution.payload.get('owner') is not None
                or execution.payload.get('request') != self.proof.request or execution.payload.get('started') is not True
                or product.payload.get('project_id') != self.proof.request['scope']['project_id']
                or product.payload.get('receipt', {}).get('do', {}).get('state') != 'done'
                or product.payload['receipt']['do'].get('document_id') != document_id
                or product.payload['receipt']['do'].get('kernel_turn_id') != self.proof.request['turn_id']
                or operation is None or operation.payload.get('result') != self._publication[2]
                or self.proof.turns.get_immutable_payload(self.proof.request['turn_id'], FILES_KIND)
                    != (value['immutable_ref'], {key: item for key, item in value.items() if key != 'immutable_ref'})):
            raise ValueError('generated_file_authority_invalid')

    def save_in_uow(self, tx, document_id, parent):
        from .transaction_records import TransactionRecords
        from core.storage_provider.record_lineage import capture_lineage
        self.validate_publication(tx, document_id)
        self.check_managed_files()
        items = self.intake.items.with_records(TransactionRecords(tx))
        births = []
        for payload in self.payloads:
            created = items.create_upload({**payload, 'document_id': document_id,
                'provenance': {'source_refs': [{'type': 'experience', 'id': parent.object_id, 'revision': parent.revision}]}})
            births.append({'source_id': created['id'], 'revision': created['revision'],
                'payload': {key: value for key, value in created.items() if key != 'revision'},
                'lineage': capture_lineage(tx, 'workspace_items', created['id'])})
        return births


class WorkspaceIntake:
    def __init__(self, runtime_root, items, models, *, admission=None, job_submitter=None, source_factory=None):
        self.runtime_root = runtime_root
        self.root = runtime_root / "workspace"
        self.items = items
        self.models = models
        self.admission = admission
        self.job_submitter = job_submitter
        if source_factory is not None:
            from .v2.shared_organize import SharedOrganizeFactory
            if not isinstance(source_factory, SharedOrganizeFactory) or source_factory.query.models is not models:
                raise ValueError('shared_organize_owner_changed')
        self.source_factory = source_factory

    def with_items(self, items, models):
        """Reuse intake behavior with an enlisted transactional item store."""
        return WorkspaceIntake(self.runtime_root, items, models, admission=self.admission,
            job_submitter=self.job_submitter, source_factory=self.source_factory)

    @_admitted
    async def prepare_generated_task_files(self, proof):
        # 只接受真实冻结产物的内部资格对象，公开上传入口仍按原合同处理。
        from .v2.external_task_files import QualifiedTaskFiles
        if type(proof) is not QualifiedTaskFiles or proof.records is not self.items.records:
            raise ValueError('generated_file_authority_invalid')
        value = proof.validate(proof.records)
        _check_intake_bytes(sum(len(base64.b64decode(file['content'], validate=True)) for file in value['files']))
        return await run_in_threadpool(GeneratedTaskFiles, self, proof)

    def read_images(self, project_id, item_id, run_id, reference_factory):
        from .v2.image_read import read_uploaded_images
        return read_uploaded_images(self, project_id, item_id, run_id, reference_factory)

    async def acquire_source(self, item, project_id, item_id, run_id, asr_target, checkpoint, validate_remote,
                             *, xhs_capture=None, xhs_binding=None):
        if xhs_binding is not None:
            return await _read_xhs_images_source(self, item, project_id, item_id, run_id,
                xhs_capture, xhs_binding, validate_remote)
        if item.get('source_text'):
            from .v2.source_sections import validated_xhs_text
            retained = validated_xhs_text(self.items.records, self.items.item_for(item_id, project_id))
            if retained is not None:
                return item, retained
        key = (item["platform"] if item.get("platform") in {"bilibili", "xiaohongshu"}
               and not item["source_text"] else item["input_kind"])
        reader = SOURCE_READERS.get(key, _read_existing_source)
        item, source = await reader(self, item, project_id, item_id, run_id, asr_target, checkpoint, validate_remote)
        if key in {"bilibili", "xiaohongshu"} and item["input_kind"] == "audio":
            return await SOURCE_READERS["audio"](self, item, project_id, item_id, run_id, asr_target, checkpoint, validate_remote)
        return item, source

    @_admitted
    async def add_text(self, body: dict, *, preserve_text: bool = False, stage_created=None, created_item_id=None):
        if {'stage_created', 'created_item_id'} & set(body):
            raise HTTPException(400, 'invalid_text_fields')
        if stage_created is not None and not callable(stage_created):
            raise TypeError('intake_stage_created_must_be_callable')
        text = _text(body.get("text"), "text")
        title = _optional_title(body.get("title")) or text.splitlines()[0][:80]
        text = body["text"] if preserve_text else text
        _check_intake_bytes(len(text.encode('utf8')))
        return self.items.create(_project(body.get("project_id", "default")), "text", title, text,
            stage_created=stage_created, created_item_id=created_item_id)

    async def bind_link_images(self, item_id, project_id, url, *, expected_revision):
        if (not isinstance(url, str) or len(url) > 2048 or url != url.strip()
                or media_platform(url) != 'xiaohongshu'):
            raise HTTPException(400, 'invalid_url')
        return self.items.bind_link_images(item_id, _project(project_id), url,
            expected_revision=expected_revision, runtime_root=self.runtime_root)

    @_admitted
    async def add_link(self, body: dict, *, stage_created=None, created_item_id=None):
        if {'stage_created', 'created_item_id'} & set(body):
            raise HTTPException(400, 'invalid_link_fields')
        if stage_created is not None and not callable(stage_created):
            raise TypeError('intake_stage_created_must_be_callable')
        project_id = _project(body.get("project_id", "default"))
        url = body.get("url")
        if not isinstance(url, str) or len(url) > 2048:
            raise HTTPException(400, "invalid_url")
        platform = media_platform(url)
        _check_intake_bytes(0)
        if platform:
            parsed = urlsplit(url)
            public_url = urlunsplit((parsed.scheme, parsed.netloc, parsed.path, "", ""))
            return _public(self.items.create(project_id, "link", f"{platform} 视频", "", url=public_url,
                                  platform=platform, content_kind="video", media_request_url=url,
                                  stage_created=stage_created, created_item_id=created_item_id))
        # Fetch before creating an item so rejected addresses never become retryable work.
        title = None
        try:
            content = await run_in_threadpool(links._fetch_url, url)
        except HTTPException as error:
            content, title = await self._remote_fetch(project_id, url, error)
        _check_intake_bytes(len(content.encode('utf8')))
        return self.items.create(project_id, "link", title or urlsplit(url).hostname or url, content, url=url,
            stage_created=stage_created, created_item_id=created_item_id)

    def _personal_deepseek_key(self):
        """个人生成配置是官方 DeepSeek 且保存了密钥时返回密钥值；共享配置和订阅返回 None。"""
        from backend.shared.llm.deepseek_tools import generation_deepseek_secret_ref
        row = self.items.records.read('recognition_model_config', 'generation')
        reference = generation_deepseek_secret_ref(row.payload) if row is not None else None
        if reference is None or not self.models.secrets.has_secret(reference):
            return None
        access = getattr(self.models, 'server_model_access', None)
        if access is not None and access.selection('generation')['mode'] == 'shared':
            return None
        public = self.models.public()['generation']
        if public.get('server_managed') or public.get('subscription_binding') is not None:
            return None
        value = self.models.secrets.get_snapshot(reference).value
        return value if value and '\x00' not in value else None

    async def _remote_fetch(self, project_id, url, error):
        """本机抓取失败后按 link_fetch 策略交给 DeepSeek 代抓；条件不满足时原样抛出本机错误。"""
        from backend.shared.llm.deepseek_tools import DeepSeekFetchError, fetch_markdown
        from .v2.policies import get
        from .v2.privacy import egress_allowed, is_private_project
        records = self.items.records
        policy = get('link_fetch')()
        if error.detail not in policy['fallback_on']:
            raise error
        key = self._personal_deepseek_key()
        # 链接在创建资料前抓取，此时还没有单条资料，资料级私密无从设置。
        allowed = links.remote_fetch_allowed(error.detail, policy=policy,
            personal_deepseek_key=key is not None,
            generation_egress_open=egress_allowed(records, self.models, project_id, 'generation'),
            private_project=is_private_project(records, project_id), private_source=False)
        if not allowed:
            raise error
        receipt_id = 'link-fetch-' + uuid4().hex
        receipt = {'id': receipt_id, 'at': _now(), 'project_id': project_id, 'url': url,
            'provider': 'deepseek', 'method': 'fetch', 'count': 1, 'status': 'dispatched', 'error_code': None}

        def write(payload, expected_revision):
            with records.begin() as tx:
                tx.put('v2_link_fetch_receipts', receipt_id, payload, expected_revision=expected_revision)
                tx.commit()
        # 先登记再发送，发送后更新结果；密钥不进回执。
        write(receipt, 0)
        try:
            result = await run_in_threadpool(fetch_markdown, url, key)
        except DeepSeekFetchError as failure:
            write({**receipt, 'status': 'failed', 'error_code': failure.code}, 1)
            if failure.code == 'link_fetch_failed':
                raise error from None
            raise HTTPException(502, failure.code) from None
        except BaseException:
            write({**receipt, 'status': 'failed', 'error_code': 'deepseek_fetch_request_failed'}, 1)
            raise
        write({**receipt, 'status': 'succeeded'}, 1)
        return links.remote_link_text(result.content, result.title)

    @_admitted
    async def add_file(self, project_id: str = Form("default"), file: UploadFile = File(...)):
        project_id = _project(project_id)
        name = _upload_name(file.filename)
        suffix = Path(name).suffix.lower()
        from .uploaded_media import MAX_VIDEO_BYTES, VIDEO_SUFFIXES
        is_video = suffix in VIDEO_SUFFIXES or (suffix == ".webm" and file.content_type == "video/webm")
        maximum = MAX_VIDEO_BYTES if is_video else _MAX_FILE
        if not is_video and suffix not in {".txt", ".md", ".csv", ".pdf", ".docx", ".mp3", ".wav", ".m4a", ".ogg", ".flac", ".webm", ".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff", ".webp"}:
            raise HTTPException(415, "unsupported_file_type")
        item_id = "workspace-" + uuid4().hex
        path = self.root / (item_id + suffix)
        kind = "video" if is_video else "audio" if suffix in {".mp3", ".wav", ".m4a", ".ogg", ".flac", ".webm"} else "image" if suffix in {".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff", ".webp"} else "file"
        created = False
        try:
            size = 0
            with path.open("xb") as output:
                created = True
                while chunk := await file.read(1024 * 1024):
                    size += len(chunk)
                    if size > maximum:
                        raise HTTPException(413, "file_size_invalid")
                    _check_intake_bytes(len(chunk))
                    await run_in_threadpool(output.write, chunk)
            if not size:
                raise HTTPException(413, "file_size_invalid")
            if suffix in {".txt", ".md", ".csv"}:
                try:
                    source_text = path.read_bytes().decode("utf-8-sig")
                except UnicodeDecodeError:
                    raise HTTPException(400, "text_file_encoding_invalid") from None
                content = _text(source_text, "source_text")
            elif kind in {"audio", "image", "video"}:
                content = ""
            else:
                try:
                    content = _text(await run_in_threadpool(BuiltinDocumentTextExtractor().extract, path,
                                    mimetypes.guess_type(name)[0] or "application/octet-stream"), "source_text")
                except LocalDocumentInputError as error:
                    if suffix == '.pdf' and error.code == 'document_text_empty':
                        content = ''
                    else:
                        raise HTTPException(400, error.code) from None
            payload = dict(id=item_id, project_id=project_id, input_kind=kind, title=name,
                           source_text=content, status="staged", draft=None, error=None,
                           document_id=None, created_at=_now(), original_path=str(path), original_name=name)
            self.items.create_upload(payload)
            return _public(payload)
        except BaseException:
            if created:
                path.unlink(missing_ok=True)
            raise

    @_admitted
    async def add_images(self, project_id, files):
        """One ordered image group, with the existing file budget shared by all."""
        project_id = _project(project_id)
        if not isinstance(files, list) or not files:
            raise HTTPException(400, 'image_group_invalid')
        names = [_upload_name(file.filename) for file in files]
        if any(Path(name).suffix.lower() not in {'.png', '.jpg', '.jpeg', '.bmp', '.tif', '.tiff', '.webp'} for name in names):
            raise HTTPException(415, 'unsupported_file_type')
        item_id = 'workspace-' + uuid4().hex
        paths, images, total = [], [], 0
        try:
            for ordinal, (file, name) in enumerate(zip(files, names), 1):
                path = self.root / f'{item_id}-{ordinal}{Path(name).suffix.lower()}'
                size = 0
                with path.open('xb') as output:
                    paths.append(path)
                    while chunk := await file.read(1024 * 1024):
                        total += len(chunk)
                        size += len(chunk)
                        if total > _MAX_FILE:
                            raise HTTPException(413, 'file_size_invalid')
                        _check_intake_bytes(len(chunk))
                        await run_in_threadpool(output.write, chunk)
                if not size:
                    raise HTTPException(413, 'file_size_invalid')
                images.append({'name': name, 'path': str(path)})
            payload = dict(id=item_id, project_id=project_id, input_kind='image', title=names[0],
                source_text='', status='staged', draft=None, error=None, document_id=None,
                created_at=_now(), original_path=str(paths[0]), original_name=names[0])
            self.items.create_upload(payload, images=images)
            return _public(payload)
        except BaseException:
            for path in paths:
                path.unlink(missing_ok=True)
            raise

    async def process(self, item_id: str, body: dict):
        if self.job_submitter is not None:
            return await self.job_submitter('intake',lambda:self._process(item_id,body))
        return await self._process(item_id,body)

    async def _process(self, item_id: str, body: dict):
        project_id = _project(body.get("project_id", "default"))
        self.items.processing_lease.recover_expired()
        current_row = self.items.item_for(item_id, project_id)
        if self.source_factory is not None and 'expected_revision' in body and (type(body['expected_revision']) is not int
                or body['expected_revision'] != current_row.revision):
            raise HTTPException(409, 'item_revision_conflicted')
        current = current_row.payload
        if current["status"] not in {"staged", "failed"}:
            raise HTTPException(409, "invalid_item_state")
        audio_checkpoint = None
        if current["input_kind"] in {"audio", "video"} and current.get("audio_transcription") is not None:
            audio_checkpoint = audio._validated_audio_transcription(current, self.runtime_root)
        generation_target = generation._remote_generation_target(self.models)
        if self.source_factory is None and current['input_kind'] == 'conversation':
            from backend.recognition import RecognitionConflict
            from core.storage_provider.record_lineage import RecordLineageError
            from .v2.conversation_shares import protect_conversation_archive
            from .v2.shared_projects import SharedProjectError
            try:
                protected = await run_in_threadpool(protect_conversation_archive, self.items.records, current_row)
            except (RecognitionConflict, RecordLineageError, SharedProjectError) as error:
                raise HTTPException(409, 'conversation_archive_binding_changed') from error
            if protected and generation_target:
                raise HTTPException(409, 'private_source_remote_blocked')
        from .v2.source_sections import paired_input
        xhs_binding = paired_input(self.items.records, current_row)
        xhs_capture, xhs_error = None, None
        if xhs_binding is not None:
            # Keep the existing generation ceiling before any public capture.
            if generation_target and not egress_allowed(self.items.records, self.models, project_id, 'generation'):
                raise HTTPException(409, 'private_project_remote_blocked' if is_private_project(
                    self.items.records, project_id) else 'remote_disabled')
            from .workspace_xhs_media import _capture_public_note
            from .platform_sessions import PlatformSessions
            try:
                xhs_capture = await run_in_threadpool(_capture_public_note, xhs_binding['request_url'],
                    platform_sessions=PlatformSessions(self.items.records, self.models.secrets))
            except Exception as error:
                xhs_error = error
            fresh = self.items.item_for(item_id, project_id)
            if fresh.revision != current_row.revision or paired_input(self.items.records, fresh) != xhs_binding:
                raise HTTPException(409, 'item_revision_conflicted')
        asr_target = (
            audio._remote_asr_target(self.runtime_root)
            if (current["input_kind"] in {"audio", "video"} and audio_checkpoint is None)
            or (current.get("platform") in {"bilibili", "xiaohongshu"} and not current.get("source_text"))
            or (xhs_capture is not None and xhs_capture.content_kind == 'video')
            else None
        )
        configuration = _authorization_snapshot(self.models, asr_target)
        authorization_models = SimpleNamespace(public=lambda: configuration)
        link_asr = (current['input_kind'] not in {'audio', 'video'}
            and (current.get('platform') in {'bilibili', 'xiaohongshu'}
                 or xhs_capture is not None and xhs_capture.content_kind == 'video'))
        for purpose, target in (("generation", generation_target), ("asr", asr_target)):
            # 链接先读取字幕或图文，实际转写沿同一次冻结目标逐次复核。
            if purpose == 'asr' and link_asr:
                continue
            if target and not egress_allowed(self.items.records, authorization_models, project_id, purpose):
                code = ("private_project_remote_blocked" if is_private_project(self.items.records, project_id)
                        else "remote_disabled")
                raise HTTPException(409, code)
        run_id = "workspace-run-" + uuid4().hex
        consent = (
            {"item_id": item_id, "project_id": project_id, "run_id": run_id,
             "consent_scope": "global_setting", "settings_revision": _settings_revision(configuration),
             "consented_at": _now(),
             "send_categories": (
                 (["model_instructions", "source_text"] if generation_target else [])
                 + (["audio_data", "audio_chunks", "provider_metadata"] if asr_target else [])
             ),
             "generation": generation_target, "asr": asr_target}
            if generation_target or asr_target else None
        )
        try:
            item = self.items.processing_lease.claim(item_id, project_id, current_row.revision, run_id,
                                          consent, {"status": "processing", "error": None})
        except ProcessingLeaseConflict as exc:
            raise HTTPException(409, exc.code) from None
        def validate_remote(kind: str) -> None:
            try:
                active = self.items.processing_lease.guard(item_id, project_id, run_id)
            except ProcessingLeaseConflict:
                raise ModelConfigurationError("remote_processing_target_changed") from None
            if (active.get("status") != "processing"
                    or active.get("processing_run_id") != run_id
                    or active.get("processing_consent") != consent):
                raise ModelConfigurationError("remote_processing_target_changed")
            actual = (
                generation._remote_generation_target(self.models) if kind == "generation"
                else audio._remote_asr_target(self.runtime_root)
            )
            expected = consent.get(kind) if isinstance(consent, dict) else None
            if actual != expected:
                raise ModelConfigurationError("remote_processing_target_changed")
            if actual is not None:
                current_configuration = _authorization_snapshot(self.models, actual if kind == "asr" else asr_target)
                current_models = SimpleNamespace(public=lambda: current_configuration)
                if kind == 'asr' and link_asr and is_private_project(self.items.records, project_id):
                    raise ModelConfigurationError('private_project_remote_blocked')
                if (not egress_allowed(self.items.records, current_models, project_id, kind)
                        or _settings_revision(current_configuration) != consent["settings_revision"]):
                    raise ModelConfigurationError("remote_processing_target_changed")
                from .source_egress import SourceEgressService
                from backend.recognition import WorkScope, RecognitionError
                try:
                    with self.items.records.begin() as reader:
                        row = reader.read("workspace_items",item_id)
                        authority = SourceEgressService(self.items.records, reader=reader)
                        snapshot = authority.snapshot(WorkScope("local-user",project_id),[
                            {"type":"original_item","id":item_id,"revision":row.revision}])
                        authority.require(snapshot,"generation")
                except RecognitionError:
                    raise ModelConfigurationError("private_source_remote_blocked") from None

        started = time.monotonic()
        stop_heartbeat = asyncio.Event()

        async def keep_lease_alive() -> None:
            retries = 0
            while not stop_heartbeat.is_set():
                try:
                    await asyncio.wait_for(stop_heartbeat.wait(), timeout=(
                        _PROCESSING_HEARTBEAT_RETRY_INTERVAL if retries else _PROCESSING_HEARTBEAT_INTERVAL
                    ))
                except asyncio.TimeoutError:
                    if stop_heartbeat.is_set():
                        return
                    try:
                        if not await _run_lease_operation(self.items.processing_lease.heartbeat, item_id, project_id, run_id):
                            return
                        retries = 0
                    except sqlite3.OperationalError as exc:
                        if not _sqlite_lock_contention(exc):
                            raise
                        if retries >= _PROCESSING_HEARTBEAT_MAX_RETRIES:
                            # No renewal occurred. Existing expiry/recovery and
                            # ownership checks still reject late results.
                            return
                        retries += 1

        heartbeat_task = asyncio.create_task(keep_lease_alive())
        correction_owner = None
        try:
            if xhs_error is not None:
                raise xhs_error
            item, source = await self.acquire_source(
                item, project_id, item_id, run_id, asr_target, audio_checkpoint, validate_remote,
                xhs_capture=xhs_capture, xhs_binding=xhs_binding,
            )
            image_draft = None
            if not source:
                from .v2.image_read import image_only_draft
                if item['input_kind'] == 'image':
                    image_draft = image_only_draft(self.items.records, self.items.item_for(item_id, project_id))
                if image_draft is None:
                    raise ValueError("source_text_empty")
            if len(source) > _MAX_TEXT:
                raise ValueError("source_text_too_large")
            if image_draft is not None:
                stop_heartbeat.set()
                await asyncio.wait_for(heartbeat_task, timeout=_PROCESSING_HEARTBEAT_DRAIN_TIMEOUT)
                return _public(self.items.update(item_id, project_id, {'processing'}, expected_run_id=run_id,
                    source_text='', draft=image_draft, title=image_draft['title'], status='ready',
                    processing_seconds=round(time.monotonic() - started, 2)))
            local_model = generation._is_local_model(self.models)
            validate_remote("generation")
            completion_options = {
                "max_tokens": 768 if local_model else 7000,
                "validate_current": lambda: validate_remote("generation"),
            }
            from .v2.organize_turns import OrganizeTurns
            arguments = dict(item_id=item_id, project_id=project_id, source=source,
                validate_current=completion_options["validate_current"], lease=self.items.processing_lease, run_id=run_id)
            organize = (self.source_factory.create(self, **arguments) if self.source_factory is not None else
                OrganizeTurns(root=self.runtime_root, records=self.items.records, models=self.models, **arguments))
            from .v2.material_analysis import selected_flow, run_analysis
            candidate_flow = selected_flow(organize)
            from .v2.transcript_correction import (
                TranscriptCorrection, ground_reading_draft, merge_metadata, reading_messages, save_draft,
            )
            correction_owner = TranscriptCorrection(organize, root=self.runtime_root)
            correction = await run_in_threadpool(correction_owner.run, candidate_flow=candidate_flow)
            if correction is not None:
                if correction.get('state') == 'completed':
                    organize.retain_stage_proofs(correction.get('stage_refs', []))
                completion_options['validate_current'] = correction_owner.guard
            if candidate_flow:
                draft, model_meta = await run_in_threadpool(run_analysis, organize,
                    original_title=item['title'], local_model=local_model)
            elif (item.get("platform") in {"bilibili", "xiaohongshu"} or item["input_kind"] == "video") and len(source) > 5000:
                draft, model_meta = await run_in_threadpool(
                    generation._complete_chunked_video_draft, source,
                    completion_options["validate_current"], local_model,
                    organize=organize,
                    message_builder=(lambda system, text, offset: reading_messages(correction, system, source,
                        start=offset, end=offset + len(text))) if correction is not None else None,
                    ground_draft=(lambda draft: ground_reading_draft(draft, source, correction))
                        if correction is not None else None,
                    stage_prefix=('asro-' + correction_owner.episode_id[-16:] + '-v1-')
                        if correction is not None else '',
                )
            else:
                def validate_output(response):
                    value = json.loads(generation._strip_fence(response))
                    if local_model:
                        value = generation._ground_local_draft(value, source)
                        value = ground_reading_draft(value, source, correction)
                    return generation._draft(value, source)
                stage = ('asro-' + correction_owner.episode_id[-16:] + '-v1') if correction is not None else None
                response, model_meta = await run_in_threadpool(organize.complete,
                    reading_messages(correction, generation._PROMPT, source),
                    **completion_options, stage=stage, validate_output=validate_output)
                result = json.loads(generation._strip_fence(response))
                if local_model:
                    result = generation._ground_local_draft(result, source)
                    result = ground_reading_draft(result, source, correction)
                draft = generation._draft(result, source)
            if correction is not None:
                correction_owner.guard()
                save_draft(organize, correction, draft, root=self.runtime_root)
                model_meta = merge_metadata(correction.get('metadata'), model_meta)
            # Stop future renewals and settle the current one before publishing.
            # A timeout fails this run; it never permits a late result to publish.
            stop_heartbeat.set()
            await asyncio.wait_for(heartbeat_task, timeout=_PROCESSING_HEARTBEAT_DRAIN_TIMEOUT)
            if self.source_factory is not None:
                return _public(self.source_factory.publish(organize, self, item_id=item_id,
                    project_id=project_id, run_id=run_id, source=source, draft=draft,
                    processing_seconds=round(time.monotonic() - started, 2), metadata=model_meta))
            from .transaction_records import TransactionRecords
            with self.items.records.begin() as tx:
                organize.validate_commit(tx)
                result = self.items.with_records(TransactionRecords(tx)).update(item_id, project_id,
                                  {"processing"}, expected_run_id=run_id,
                                  source_text=source, draft=draft,
                                  title=draft["title"], status="ready", processing_seconds=round(time.monotonic() - started, 2),
                                  model_usage=model_meta.get("usage", {}), model_name=model_meta.get("model", ""))
                tx.commit()
            return _public(result)
        except asyncio.CancelledError:
            await _run_lease_operation(self.items.processing_lease.interrupt, item_id, project_id, run_id)
            raise
        except Exception as exc:
            # Keep provider text and credentials out of the persisted/public error.
            safe_errors = {"source_text_empty", "source_text_too_large", "asr_unavailable", "audio_transcription_failed",
                           "media_asr_credentials_rejected", "media_asr_access_denied",
                           "vision_remote_disabled",
                           "remote_processing_target_changed", "private_source_remote_blocked", "audio_transcription_evidence_invalid",
                           "private_project_remote_blocked",
                           "model_output_incomplete", "model_output_missing_content", "model_response_invalid",
                           "material_analysis_budget_insufficient", "material_analysis_invalid",
                           "material_analysis_capacity_unavailable",
                           "material_analysis_quote_invalid", "material_analysis_binding_changed",
                           "transcript_correction_binding_changed",
                           "transcript_organization_budget_insufficient",
                           "fast_model_binding_changed",
                           "model_not_configured", "unsupported_media_url", "invalid_source",
                           "media_short_link_unavailable", "media_short_link_target_invalid",
                           "media_short_link_redirect_limit", "media_short_link_address_blocked",
                           "bilibili_metadata_unavailable", "bilibili_video_unavailable",
                           "bilibili_asr_unavailable", "bilibili_video_transcription_failed",
                           "xiaohongshu_page_unavailable", "xiaohongshu_metadata_unavailable",
                           "xiaohongshu_video_required", "xiaohongshu_video_unavailable",
                           "xiaohongshu_asr_unavailable", "xiaohongshu_video_transcription_failed",
                           "xiaohongshu_video_speech_unavailable"}
            code = str(exc) if isinstance(exc, (ValueError, ModelConfigurationError)) and str(exc) in safe_errors else "processing_failed"
            if isinstance(exc, ModelConfigurationError) and str(exc).startswith("model_request_failed"):
                code = "model_request_failed"
            paid = {}
            if correction_owner is not None and getattr(correction_owner, 'stage_keys', []):
                aggregate = correction_owner.usage_metadata()
                paid = {'model_usage': aggregate['usage'], 'model_name': aggregate['model']}
            self.items.update(item_id, project_id, {"processing"}, expected_run_id=run_id,
                   status="failed", error=code,
                   processing_seconds=round(time.monotonic() - started, 2), **paid)
            if code in {"remote_processing_target_changed", "audio_transcription_evidence_invalid",
                        "transcript_correction_binding_changed"}:
                raise HTTPException(409, code)
            return self.items.public_row(self.items.item_for(item_id, project_id))
        finally:
            stop_heartbeat.set()
            heartbeat_task.cancel()
            try:
                await heartbeat_task
            except asyncio.CancelledError:
                pass
