from pathlib import PurePosixPath
import re

import frontmatter
from frontmatter.default_handlers import YAMLHandler
from yaml import YAMLError

from core.external_extension_runtime.secure_archive import _safe_member_path
from backend.shared.secret_detection import contains_secret
from ..privacy import external_egress_allowed


COLLECTION = 'v2_skill_imports'
_UNSET = object()


def relative_path(value, *, skill=False):
    try:
        safe = _safe_member_path(value, directory=False)
    except (ValueError, TypeError):
        raise ValueError('invalid_skill_import') from None
    if safe != value or value.endswith('/'):
        raise ValueError('invalid_skill_import')
    parts = PurePosixPath(safe).parts
    if any(part.casefold() == '.incremind-managed' or part.casefold().startswith('.incremind-sync-') for part in parts):
        raise ValueError('invalid_skill_import')
    if skill and (len(parts) < 2 or parts[-1] != 'SKILL.md'):
        raise ValueError('invalid_skill_import')
    return safe


def parse_upload(path, raw):
    path = relative_path(path, skill=True)
    try:
        content = raw.decode('utf-8')
        metadata, body = frontmatter.parse(raw.decode('utf-8-sig'), handler=YAMLHandler())
    except (UnicodeError, YAMLError, TypeError, ValueError):
        raise ValueError('invalid_skill_import') from None
    name, description = metadata.get('name'), metadata.get('description')
    if (not isinstance(name, str) or len(name) > 64 or re.fullmatch(r'[a-z0-9]+(?:-[a-z0-9]+)*', name) is None
            or not isinstance(description, str) or not description.strip() or len(description) > 1024
            or not body or '\x00' in content):
        raise ValueError('invalid_skill_import')
    return {'relative_path': path, 'content': content, 'body': body, 'name': name,
        'description': description, 'size': len(raw)}


def read_import(reader, identity, owner, expected_revision=_UNSET):
    row = reader.read(COLLECTION, identity) if isinstance(identity, str) else None
    if row is None or row.payload.get('kind') != 'import' or row.payload.get('owner_id') != owner:
        raise ValueError('skill_import_unavailable')
    if expected_revision is not _UNSET and (type(expected_revision) is not int or row.revision != expected_revision):
        raise ValueError('skill_revision_conflict')
    return row


def import_source(reader, draft, owner):
    row = read_import(reader, draft.payload['source_import_id'], owner, draft.payload['source_import_revision'])
    if (row.payload['project_id'] != draft.payload['project_id']
            or row.payload['content'] != draft.payload['document']['content']
            or row.payload['name'] != draft.payload['document']['name']):
        raise ValueError('skill_source_unavailable')
    if contains_secret(row.payload['content']):
        raise ValueError('skill_source_private')
    return row


def current_imports(reader, owner):
    pointers = [row.payload['import_id'] for row in reader.list(COLLECTION)
        if row.payload.get('kind') == 'current' and row.payload.get('owner_id') == owner]
    return [read_import(reader, identity, owner) for identity in pointers]


def adoption_bindings(reader, owner):
    result = []
    for pointer in reader.list(COLLECTION):
        if pointer.payload.get('kind') != 'adoption_pointer' or pointer.payload.get('owner_id') != owner:
            continue
        row = reader.read(COLLECTION, pointer.payload['adoption_id'])
        if row is None or row.payload.get('kind') != 'adoption' or row.payload.get('owner_id') != owner:
            raise ValueError('skill_source_unavailable')
        result.append(row)
    return result


def adoption_for(reader, owner, export_id, target):
    return next((row for row in adoption_bindings(reader, owner)
        if row.payload['export_id'] == export_id and row.payload['target'] == target), None)


def adoption_allowed(reader, owner, export_id, target):
    binding = adoption_for(reader, owner, export_id, target)
    if binding is None:
        return True
    original = read_import(reader, binding.payload['import_id'], owner, binding.payload['import_revision'])
    try:
        relative_path(original.payload['relative_path'], skill=True)
    except ValueError:
        return False
    return external_egress_allowed(reader, original.payload['project_id'], target) and not contains_secret(original.payload['content'])


def adoption_path_matches(reader, owner, export_id, target, path):
    binding = adoption_for(reader, owner, export_id, target)
    if binding is None:
        return True
    original = read_import(reader, binding.payload['import_id'], owner, binding.payload['import_revision'])
    return original.payload['relative_path'] == path


def manifest_adoptions(reader, owner, items):
    result = []
    for item in items:
        binding = adoption_for(reader, owner, item['export_id'], item['target'])
        if binding is None:
            continue
        original = read_import(reader, binding.payload['import_id'], owner, binding.payload['import_revision'])
        result.append({'import_id': original.object_id, 'export_id': item['export_id'], 'target': item['target'],
            'name': item['name'], 'project_id': item['project_id'], 'revision': item['revision'],
            'relative_path': original.payload['relative_path'], 'original_content': original.payload['content']})
    return result


def report_directories(reader, owner, target, name):
    result = {name}
    for row in reader.list(COLLECTION):
        if (row.payload.get('kind') != 'adoption' or row.payload.get('owner_id') != owner
                or row.payload.get('target') != target):
            continue
        original = read_import(reader, row.payload['import_id'], owner)
        if original.payload['name'] == name:
            result.add(PurePosixPath(original.payload['relative_path']).parent.as_posix())
    return result


def delivery_directory(reader, owner, export_id, target, name):
    binding = adoption_for(reader, owner, export_id, target)
    if binding is None:
        return name
    original = read_import(reader, binding.payload['import_id'], owner)
    return PurePosixPath(original.payload['relative_path']).parent.as_posix()


def path_available(reader, owner, export_id, target, directory, rows):
    try:
        relative_path(directory)
    except ValueError:
        return False
    expected = PurePosixPath(directory.casefold())
    for row in rows:
        body = row.payload
        if body['export_id'] == export_id or body['target'] != target or body['status'] != 'published':
            continue
        other = PurePosixPath(delivery_directory(reader, owner, body['export_id'], target, body['name']).casefold())
        if expected.is_relative_to(other) or other.is_relative_to(expected):
            return False
    return True
