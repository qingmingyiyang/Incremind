from copy import deepcopy

from .publications import COLLECTION, TARGETS


def _import_receipt(records, body, draft):
    from .import_records import read_import
    source = body['import_source']
    if (not isinstance(source, dict) or set(source) != {'id', 'revision'}
            or not isinstance(source['id'], str) or type(source['revision']) is not int or source['revision'] < 1
            or type(draft.payload.get('source_import_revision')) is not int
            or source['id'] != draft.payload.get('source_import_id')
            or source['revision'] != draft.payload.get('source_import_revision')
            or body['sources'] != [] or body['policy_versions'] != {}):
        raise ValueError('skill_publication_receipt_invalid')
    try:
        original = read_import(records, source['id'], body['owner_id'], source['revision'])
    except ValueError as error:
        if str(error) not in {'skill_import_unavailable', 'skill_revision_conflict'}:
            raise
        raise ValueError('skill_publication_receipt_invalid') from None
    value, document = original.payload, draft.payload['document']
    if (value['project_id'] != body['project_id'] or value['content'] != document['content']
            or value['name'] != document['name'] or not isinstance(value['content'], str)):
        raise ValueError('skill_publication_receipt_invalid')
    for delivery in body['deliveries']:
        if (not isinstance(delivery, dict) or set(delivery) != {'target', 'name', 'revision', 'content', 'sources'}
                or type(delivery['revision']) is not int or delivery['revision'] < 1
                or delivery['sources'] != [] or delivery['content'] != value['content']
                or delivery['name'] != value['name']):
            raise ValueError('skill_publication_receipt_invalid')


def publication_receipts(records):
    result = []
    for row in records.list(COLLECTION):
        body = row.payload
        if body.get('kind') != 'receipt':
            continue
        required = {'kind', 'owner_id', 'project_id', 'export_id', 'action', 'targets', 'sources',
            'published_revision', 'deliveries', 'policy_versions', 'at'}
        imported = body.get('source_type') == 'import'
        if imported:
            required |= {'source_type', 'import_source'}
        if (row.revision != 1 or set(body) != required or body['action'] not in {'publish', 'update', 'revoke'}
                or not isinstance(body['targets'], list) or not body['targets']
                or any(target not in TARGETS for target in body['targets'])
                or len(set(body['targets'])) != len(body['targets'])
                or not isinstance(body['sources'], list) or not imported and not body['sources']
                or type(body['published_revision']) is not int or body['published_revision'] < 1):
            raise ValueError('skill_publication_receipt_invalid')
        draft = records.read('v2_skill_exports', body['export_id'])
        if (draft is None or draft.payload.get('owner_id') != body['owner_id']
                or draft.payload.get('project_id') != body['project_id']
                or (draft.payload.get('document_origin') == 'import') != imported):
            raise ValueError('skill_publication_receipt_invalid')
        for source in body['sources']:
            if (not isinstance(source, dict) or set(source) != {'id', 'revision'}
                    or not isinstance(source['id'], str) or type(source['revision']) is not int
                    or source['revision'] < 1):
                raise ValueError('skill_publication_receipt_invalid')
        if (not isinstance(body['deliveries'], list)
                or [item.get('target') for item in body['deliveries']] != body['targets']):
            raise ValueError('skill_publication_receipt_invalid')
        if imported:
            _import_receipt(records, body, draft)
        result.append({'id': row.object_id, **deepcopy(dict(body))})
    return result
