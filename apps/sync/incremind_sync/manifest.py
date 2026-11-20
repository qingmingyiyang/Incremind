from io import TextIOWrapper
import json

from .errors import SyncError
from .protocol import parse_manifest


_ITEM_FIELDS = {'export_id', 'project_id', 'name', 'target', 'revision', 'content',
    'needs_update', 'source_import_id'}


def _unique_fields(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise SyncError('sync_manifest_invalid')
    return result


def _reject_constant(_value):
    raise SyncError('sync_response_invalid')


def read_manifest(response):
    try:
        with TextIOWrapper(response, encoding='utf-8', newline='') as stream:
            value = json.load(stream, object_pairs_hook=_unique_fields, parse_constant=_reject_constant)
    except (ValueError, RecursionError):
        raise SyncError('sync_response_invalid') from None
    parse_manifest(value)
    if set(value) != {'items', 'usage_enabled', 'adoptions'} or any(
            item.keys() - _ITEM_FIELDS for item in value['items']):
        raise SyncError('sync_manifest_invalid')
    return value
