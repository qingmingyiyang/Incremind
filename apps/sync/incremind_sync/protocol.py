from dataclasses import dataclass, field
from pathlib import PurePosixPath, PureWindowsPath
import re

from .errors import SyncError


TARGETS = ('codex', 'claude')
NAME = re.compile(r'[a-z0-9]+(?:-[a-z0-9]+)*\Z')
IDENTITY = re.compile(r'[A-Za-z0-9][A-Za-z0-9._~-]{0,127}\Z')


@dataclass(frozen=True)
class Skill:
    export_id: str
    project_id: str
    name: str
    target: str
    revision: int
    content: str = field(repr=False)
    source_import_id: str | None = None


@dataclass(frozen=True)
class Adoption:
    import_id: str
    export_id: str
    target: str
    name: str
    project_id: str
    revision: int
    relative_path: str
    original_content: str = field(repr=False)


@dataclass(frozen=True)
class Manifest:
    items: tuple[Skill, ...]
    usage_enabled: bool
    adoptions: tuple[Adoption, ...]


def valid_name(value):
    return isinstance(value, str) and len(value) <= 64 and NAME.fullmatch(value) is not None


def valid_directory(value):
    if not isinstance(value, str) or not value or len(value) > 1024 or '\\' in value:
        return False
    try:
        value.encode('utf-8')
    except UnicodeEncodeError:
        return False
    parts = value.split('/')
    return (not PureWindowsPath(value).drive and not PurePosixPath(value).is_absolute()
        and all(part.casefold() not in {'', '.', '..', '.incremind-managed'} and len(part) <= 255
            and not part.casefold().startswith('.incremind-sync-') and not part.endswith((' ', '.'))
            and not PureWindowsPath(part).is_reserved()
            and not any(ord(char) < 32 or char in '<>:"|?*' for char in part) for part in parts))


def _content(value):
    if not isinstance(value, str) or not value:
        return False
    try:
        value.encode('utf-8')
    except UnicodeEncodeError:
        return False
    return True


def parse_manifest(value):
    if (not isinstance(value, dict) or not isinstance(value.get('items'), list)
            or type(value.get('usage_enabled')) is not bool or not isinstance(value.get('adoptions'), list)):
        raise SyncError('sync_manifest_invalid')
    items, seen = [], set()
    counts = {target: 0 for target in TARGETS}
    for item in value['items']:
        if (not isinstance(item, dict) or not isinstance(item.get('target'), str)
                or item['target'] not in TARGETS or not valid_name(item.get('name'))
                or type(item.get('revision')) is not int or item['revision'] < 1
                or not isinstance(item.get('export_id'), str) or IDENTITY.fullmatch(item['export_id']) is None
                or not isinstance(item.get('project_id'), str) or IDENTITY.fullmatch(item['project_id']) is None
                or not _content(item.get('content'))
                or 'source_import_id' in item and (not isinstance(item['source_import_id'], str)
                    or IDENTITY.fullmatch(item['source_import_id']) is None)
                or type(item.get('needs_update')) is not bool):
            raise SyncError('sync_manifest_invalid')
        identity = item['target'], item['name']
        counts[item['target']] += 1
        if identity in seen or counts[item['target']] > 30:
            raise SyncError('sync_manifest_invalid')
        seen.add(identity)
        items.append(Skill(**{key: item[key] for key in (
            'export_id', 'project_id', 'name', 'target', 'revision', 'content')},
            source_import_id=item.get('source_import_id')))
    by_identity = {(item.target, item.name): item for item in items}
    adoptions, adopted = [], set()
    for directive in value['adoptions']:
        if (not isinstance(directive, dict) or set(directive) != {'import_id', 'export_id', 'target',
                'name', 'project_id', 'revision', 'relative_path', 'original_content'}
                or not isinstance(directive['import_id'], str) or IDENTITY.fullmatch(directive['import_id']) is None
                or not isinstance(directive['target'], str) or not valid_name(directive['name'])
                or type(directive['revision']) is not int or not _content(directive['original_content'])
                or not isinstance(directive['relative_path'], str)
                or not directive['relative_path'].endswith('/SKILL.md')
                or not valid_directory(directive['relative_path'][:-9])):
            raise SyncError('sync_manifest_invalid')
        identity = directive['target'], directive['name']
        item = by_identity.get(identity)
        if (identity in adopted or item is None or any(directive[key] != getattr(item, key)
                for key in ('export_id', 'project_id', 'revision'))):
            raise SyncError('sync_manifest_invalid')
        adopted.add(identity)
        adoptions.append(Adoption(**directive))
    destinations = {identity: PureWindowsPath(item.name) for identity, item in by_identity.items()}
    for directive in adoptions:
        destinations[directive.target, directive.name] = PureWindowsPath(directive.relative_path).parent
    for identity, path in destinations.items():
        if any(identity != other and identity[0] == other[0]
                and (path.is_relative_to(candidate) or candidate.is_relative_to(path))
                for other, candidate in destinations.items()):
            raise SyncError('sync_manifest_invalid')
    return Manifest(tuple(items), value['usage_enabled'], tuple(adoptions))
