"""Typed L0 bindings used by the existing source egress authority.

Workspace and imported Source IDs occupy different identity spaces. Only an
exact committed confirmation may alias them. No document body is rewritten.
"""
from collections.abc import Mapping
import re
from types import SimpleNamespace
from .contracts import RecognitionConflict, WorkScope
from backend.recognition.external_turn_facts import source_store
from core.storage_provider.record_lineage import verify_first_created

ORIGINAL_TYPES = ('original_item', 'original_source')
CONVERSATION_ARCHIVES = 'v2_conversation_share_archives'


class TurnMaterialRevisionConflict(RecognitionConflict):
    pass


def conversation_archive_item(reader, receipt, *, project, namespace=None):
    value = receipt.payload
    stored_namespace = value.get('namespace')
    if (receipt.revision != 1 or type(value.get('schema_version')) is not int or value['schema_version'] != 1
            or not isinstance(stored_namespace, str) or not stored_namespace
            or namespace is not None and stored_namespace != namespace
            or value.get('project_id') != project or value.get('share_id') != receipt.object_id):
        raise RecognitionConflict('conversation_archive_binding_changed')
    identity = value['item_id']
    row = reader.read('workspace_items', identity)
    if row is None:
        return None
    if (row.payload.get('id') != identity or row.payload.get('project_id') != project
            or row.payload.get('input_kind') != 'conversation'):
        raise RecognitionConflict('conversation_archive_binding_changed')
    verify_first_created(reader, value['birth'], collection='workspace_items', object_id=identity)
    return row


def is_conversation_archive(reader, project, identity, *, revision):
    copies = [copy for copy in reader.list(CONVERSATION_ARCHIVES) if copy.payload.get('item_id') == identity]
    if not copies:
        return False
    if len(copies) != 1:
        raise RecognitionConflict('conversation_archive_binding_changed')
    item = conversation_archive_item(reader, copies[0], project=project)
    if item is None or item.revision != revision:
        raise RecognitionConflict('conversation_archive_binding_changed')
    return True


def original_content_identity(reader, scope, identity, span=None, *, input_binding=None, windows=None):
    """Identity of an admitted original, separate from its processing state.

    SQLite items have no incarnation. An out-of-band identical delete/reinsert
    is outside this identity's guarantee; normal admissions have unique IDs and
    creation times. Generated titles and processing leases are not originals.
    """
    row = original(reader, scope, 'original_item', identity)
    payload = row.payload
    text = payload.get('source_text')
    if windows is not None or span is None:
        if (input_binding is not None or not isinstance(text, str) or not text
                or payload.get('status') not in {'ready', 'confirming', 'confirmed'}):
            raise RecognitionConflict('original body is unavailable')
        windows = [{'start': 0, 'end': len(text), 'text': text}] if windows is None else windows
        previous = 0
        if not isinstance(windows, (list, tuple)) or not windows:
            raise RecognitionConflict('original body windows are unavailable')
        for window in windows:
            if (not isinstance(window, Mapping) or set(window) != {'start', 'end', 'text'}
                    or type(window['start']) is not int or type(window['end']) is not int
                    or not previous <= window['start'] < window['end'] <= len(text)
                    or text[window['start']:window['end']] != window['text']):
                raise RecognitionConflict('original body coordinates changed')
            previous = window['end']
        coordinates = {'coordinate_space': 'workspace_source_windows_v1',
                       'windows': [dict(window) for window in windows]}
    elif not isinstance(text, str) or not isinstance(span, str) or not span:
        raise RecognitionConflict('original input span is unavailable')
    elif input_binding is None:
        if span not in text:
            raise RecognitionConflict('original input span is unavailable')
        start = text.index(span)
        coordinates = {'coordinate_space':'workspace_source_text_v1', 'start':start, 'end':start + len(span)}
    else:
        child = reader.read('v2_turns', input_binding['child_id'])
        parent = reader.read('v2_turns', input_binding['parent_id'])
        if (child is None or parent is None or child.payload.get('project_id') != scope.project_id
                or parent.payload.get('project_id') != scope.project_id
                or child.payload.get('parent_turn_id') != parent.object_id
                or child.payload.get('user_text') != span
                or child.payload.get('item_id') != identity
                or parent.payload.get('user_text') != input_binding['parent_text']
                or parent.payload['user_text'][input_binding['start']:input_binding['end']] != span):
            raise RecognitionConflict('original input turn coordinates changed')
        coordinates = {'coordinate_space':'child_turn_user_text_v1', 'input_binding':input_binding, 'span':span}
    fields = ('id', 'project_id', 'input_kind', 'created_at', 'source_text',
              'original_path', 'original_name', 'filename', 'url')
    scene = reader.read('v2_scene_assignments_item', identity)
    return {'identity':{field:payload.get(field) for field in fields},
            'scene':dict(scene.payload) if scene else None,
            **coordinates}


def original(reader, scope, kind, identity):
    if kind == 'original_item':
        row = reader.read('workspace_items', identity)
        if row is None or row.payload.get('project_id') != scope.project_id:
            raise RecognitionConflict('original is unavailable in this work scope')
        return SimpleNamespace(revision=row.revision, payload={**row.payload, 'scope':{
            'user_id':scope.user_id, 'project_id':scope.project_id}, 'state':'active'})
    store = source_store(reader)
    with store.locked('sources',identity):
        body = store.read('sources',identity)
        if not body or body.get('id') != identity or body.get('project_id','default') != scope.project_id:
            raise RecognitionConflict('original is unavailable in this work scope')
        provenance = None
        if body.get('identity_method') == 'workspace_confirmation':
            binding = alias(reader,scope,identity,body)
            parent = original(reader,scope,*binding)
            provenance = {'source_refs':[{'type':binding[0],'id':binding[1],'revision':parent.revision}]}
        return SimpleNamespace(revision=store.revision('sources',identity), payload={**body,
            'scope':{'user_id':scope.user_id,'project_id':scope.project_id},'state':'active',
            '_original_incarnation':store.incarnation('sources',identity),
            'provenance':provenance})


def alias(reader, scope, identity, body):
    if body.get('identity_method') != 'workspace_confirmation':
        return 'original_source',identity
    operation_id = body.get('confirmation_operation_id')
    operation = reader.read('workspace_confirmation_operations',operation_id) if isinstance(operation_id,str) else None
    item_id = body.get('workspace_item_id')
    item = reader.read('workspace_items',item_id) if isinstance(item_id,str) else None
    if (operation is None or item is None or operation.payload.get('state') != 'committed'
            or operation.payload.get('source_id') != identity
            or operation.payload.get('source_payload') != dict(body)
            or operation.payload.get('workspace_item_id') != item_id
            or item.payload.get('source_id') != identity
            or item.payload.get('document_id') != operation.payload.get('document_id')
            or item.payload.get('project_id') != scope.project_id
            or item.payload.get('status') != 'confirmed'):
        raise RecognitionConflict('original confirmation binding is unavailable')
    return 'original_item',item_id


def resolve(reader, scope, identity, *, kind=None):
    if kind == 'workspace':
        original(reader,scope,'original_item',identity)
        return 'original_item',identity
    store = source_store(reader)
    with store.locked('sources',identity):
        body = store.read('sources',identity)
        if kind == 'source':
            original(reader,scope,'original_source',identity)
            return 'original_source',identity
        item = reader.read('workspace_items',identity)
        if item and body:
            binding = alias(reader,scope,identity,body)
            if binding != ('original_item',identity):
                raise RecognitionConflict('original identity is ambiguous')
            return binding
        if body:
            original(reader,scope,'original_source',identity)
            return alias(reader,scope,identity,body)
        original(reader,scope,'original_item',identity)
        return 'original_item',identity


def all_originals(records):
    with records.begin() as reader:
        rows = [('original_item',row.object_id,row.payload) for row in reader.list('workspace_items')]
        for body in source_store(reader).list('sources'):
            identity=body.get('id')
            if not isinstance(identity,str):
                continue
            scope=WorkScope('local-user',body.get('project_id','default'))
            try:
                bound=resolve(reader,scope,identity,kind='source')
                rows.append((*bound,body))
            except RecognitionConflict:
                continue
    return rows
