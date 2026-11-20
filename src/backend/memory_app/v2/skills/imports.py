from copy import deepcopy
from datetime import datetime, timezone
from pathlib import PurePosixPath
from uuid import NAMESPACE_URL, uuid4, uuid5

from backend.shared.secret_detection import contains_secret
from ..privacy import external_egress_allowed
from ..projects import create_named_project_in_transaction
from ..skill_exports import COLLECTION as EXPORTS
from .import_records import COLLECTION, adoption_allowed, adoption_bindings, adoption_for, adoption_path_matches, current_imports, delivery_directory, parse_upload, path_available, read_import
from .publications import COLLECTION as PUBLICATIONS, TARGETS, publication_rows


class SkillImports:
    def __init__(self, exports, publications):
        self.exports, self.publications = exports, publications
        self.records, self.owner = exports.records, exports.owner_id

    def _eligible(self, reader, original, target):
        return (external_egress_allowed(reader, original.payload['project_id'], target)
            and not contains_secret(original.payload['content']))

    def _publications(self, reader, original):
        item = original.payload
        rows = publication_rows(reader, self.owner)
        bindings = adoption_bindings(reader, self.owner)
        drafts = {row.object_id: row for row in reader.list(EXPORTS) if row.payload.get('owner_id') == self.owner}
        related = {row.object_id for row in drafts.values() if row.payload.get('source_import_id') == original.object_id}
        related.update(row.payload['export_id'] for row in bindings if row.payload['import_id'] == original.object_id)
        result = []
        for row in rows:
            value, draft = row.payload, drafts.get(row.payload['export_id'])
            if draft is None or (value['export_id'] not in related and not (
                    value['name'] == item['name'] and value['target'] == item['target'] and value['status'] == 'published')):
                continue
            relation = ('source' if draft.payload.get('source_import_id') == original.object_id else
                'adoption' if draft.object_id in related else 'candidate')
            binding = adoption_for(reader, self.owner, draft.object_id, value['target'])
            bound_id = binding.payload['import_id'] if binding else None
            eligible = self._eligible(reader, original, item['target']) and external_egress_allowed(
                reader, draft.payload['project_id'], item['target'])
            eligible = eligible and path_available(reader, self.owner, draft.object_id, item['target'],
                PurePosixPath(item['relative_path']).parent.as_posix(), rows)
            eligible = eligible and adoption_path_matches(reader, self.owner, draft.object_id,
                item['target'], item['relative_path'])
            published = {candidate.payload['target'] for candidate in rows
                if candidate.payload['export_id'] == draft.object_id and candidate.payload['status'] == 'published'}
            publish_targets = [target for target in TARGETS if target not in published
                and external_egress_allowed(reader, draft.payload['project_id'], target)
                and adoption_allowed(reader, self.owner, draft.object_id, target)
                and not any(other.payload['export_id'] != draft.object_id and other.payload['target'] == target
                    and other.payload['status'] == 'published' and other.payload['name'] == value['name'] for other in rows)
                and path_available(reader, self.owner, draft.object_id, target,
                    delivery_directory(reader, self.owner, draft.object_id, target, value['name']), rows)] if relation != 'candidate' else []
            project = reader.read('v2_projects', draft.payload['project_id'])
            source_id = draft.payload.get('source_import_id')
            if source_id:
                source_label = read_import(reader, source_id, self.owner).payload['relative_path']
            else:
                source_label = draft.payload['sources'][0]['text'].strip().splitlines()[0][:80]
            sync = [dict(state.payload) for state in reader.list('v2_skill_sync_states')
                if state.payload.get('kind') == 'report' and state.payload.get('target') == value['target']
                and state.payload.get('name') == value['name'] and state.payload.get('revision') == value['published_revision']
                and state.payload.get('owner_id') == self.owner]
            result.append({'export_id': draft.object_id, 'project_id': draft.payload['project_id'],
                'target': value['target'], 'expected_revision': draft.revision,
                'published_revision': value['published_revision'], 'status': value['status'],
                'source_import_id': source_id, 'relation': relation, 'adoption_import_id': bound_id,
                'publish_targets': publish_targets, 'can_revoke': relation != 'candidate' and bool(published),
                'can_adopt': eligible and item['target'] == value['target'] and bound_id != original.object_id,
                'source_label': source_label, 'project_label': project.payload['name'] if project else '项目',
                'sync_results': [{key: state[key] for key in ('device_id', 'result', 'directory_names', 'at', 'revision')}
                    for state in sync]})
        return sorted(result, key=lambda row: (row['export_id'], row['target']))

    def _list(self, reader):
        current = sorted(current_imports(reader, self.owner), key=lambda row: (row.payload['name'], row.payload['target'], row.payload['relative_path']))
        items, grouped = [], {}
        for row in current:
            value = {key: deepcopy(value) for key, value in row.payload.items() if key not in {'kind', 'owner_id', 'body'}}
            publications = self._publications(reader, row)
            rows = publication_rows(reader, self.owner)
            free = path_available(reader, self.owner, '', row.payload['target'],
                PurePosixPath(row.payload['relative_path']).parent.as_posix(), rows)
            items.append({'id': row.object_id, 'revision': row.revision, **value, 'publications': publications,
                'can_adopt': not publications and free and self._eligible(reader, row, row.payload['target'])})
            grouped.setdefault(row.payload['name'], []).append(row)
        groups, counts = [], {'total': len(grouped), 'duplicates': 0, 'conflicts': 0, 'single_side': 0}
        for name, rows in sorted(grouped.items()):
            targets = {row.payload['target'] for row in rows}
            state = 'single_side' if len(targets) == 1 else 'duplicate' if len({row.payload['body'].strip() for row in rows}) == 1 else 'conflict'
            counts[{'duplicate': 'duplicates', 'conflict': 'conflicts', 'single_side': 'single_side'}[state]] += 1
            groups.append({'name': name, 'state': state, 'imports': {target: [row.object_id for row in rows
                if row.payload['target'] == target] for target in TARGETS}})
        return {'project_id': current[0].payload['project_id'] if current else None, 'items': items, 'groups': groups, 'counts': counts}

    def list(self):
        with self.records.begin() as tx:
            return self._list(tx)

    def ingest(self, target, files):
        if target not in TARGETS or not isinstance(files, list) or not files:
            raise ValueError('invalid_skill_import')
        parsed = [parse_upload(path, raw) for path, raw in files]
        if len({item['relative_path'] for item in parsed}) != len(parsed):
            raise ValueError('invalid_skill_import')
        with self.records.begin() as tx:
            existing = current_imports(tx, self.owner)
            paths = {row.payload['relative_path'].casefold(): row.payload['relative_path'] for row in existing
                if row.payload['target'] == target}
            for item in parsed:
                key = item['relative_path'].casefold()
                if key in paths and paths[key] != item['relative_path']:
                    raise ValueError('invalid_skill_import')
                paths[key] = item['relative_path']
            project = existing[0].payload['project_id'] if existing else create_named_project_in_transaction(tx, '工作方法')
            for item in parsed:
                identity = 'skill-import-' + uuid4().hex
                tx.put(COLLECTION, identity, {'kind': 'import', 'owner_id': self.owner, 'project_id': project,
                    'target': target, **item, 'imported_at': datetime.now(timezone.utc).isoformat()}, expected_revision=0)
                pointer_id = 'skill-import-current-' + uuid5(NAMESPACE_URL, target + '/' + item['relative_path']).hex
                pointer = tx.read(COLLECTION, pointer_id)
                tx.put(COLLECTION, pointer_id, {'kind': 'current', 'owner_id': self.owner, 'import_id': identity},
                    expected_revision=pointer.revision if pointer else 0)
            result = self._list(tx)
            tx.commit()
        return result

    def adopt(self, identity, *, expected_revision, export_id=None, expected_export_revision=None):
        if (export_id is None) != (expected_export_revision is None):
            raise ValueError('invalid_skill_fields')
        with self.records.begin() as tx:
            original = read_import(tx, identity, self.owner, expected_revision)
            value, target = original.payload, original.payload['target']
            if not self._eligible(tx, original, target):
                raise ValueError('skill_publication_egress_disabled')
            if export_id is None:
                export_id = 'skill-export-' + uuid4().hex
                current = tx.put(EXPORTS, export_id, {'owner_id': self.owner, 'project_id': value['project_id'],
                    'scene': None, 'sources': [], 'document_origin': 'import', 'source_import_id': identity,
                    'source_import_revision': original.revision,
                    'document': {key: value[key] for key in ('name', 'description', 'content', 'body')},
                    'reviewed': True, 'reviewed_by': self.owner, 'exported_revision': None, 'document_version': 1,
                    'generation_turn_id': None, 'generation_turn_ids': [], 'policy_versions': {}}, expected_revision=0)
            else:
                found = tx.read(EXPORTS, export_id)
                if found is None or found.payload.get('owner_id') != self.owner:
                    raise ValueError('skill_export_unavailable')
                current = self.exports._row(tx, found.payload['project_id'], export_id, expected_export_revision)
                if current.payload['document']['name'] != value['name']:
                    raise ValueError('invalid_skill_import')
                if not external_egress_allowed(tx, current.payload['project_id'], target):
                    raise ValueError('skill_publication_egress_disabled')
                if not adoption_path_matches(tx, self.owner, export_id, target, value['relative_path']):
                    raise ValueError('skill_adoption_path_conflict')
            event_id = 'skill-adoption-' + uuid4().hex
            tx.put(COLLECTION, event_id, {'kind': 'adoption', 'owner_id': self.owner, 'import_id': identity,
                'import_revision': original.revision, 'export_id': export_id, 'target': target,
                'project_id': current.payload['project_id'], 'at': datetime.now(timezone.utc).isoformat()}, expected_revision=0)
            pointer_id = 'skill-adoption-current-' + export_id + '-' + target
            pointer = tx.read(COLLECTION, pointer_id)
            tx.put(COLLECTION, pointer_id, {'kind': 'adoption_pointer', 'owner_id': self.owner, 'adoption_id': event_id},
                expected_revision=pointer.revision if pointer else 0)
            updated = self.publications._publish(tx, current, target=target)
            publication = tx.read(PUBLICATIONS, export_id + '-' + target)
            tx.put(COLLECTION, 'skill-adoption-receipt-' + uuid4().hex, {'kind': 'adoption_receipt',
                'owner_id': self.owner, 'adoption_id': event_id, 'import_id': identity,
                'import_revision': original.revision, 'export_id': export_id, 'target': target,
                'export_revision_before': current.revision, 'export_revision': updated.revision,
                'publication_receipt_id': publication.payload['receipt_id']}, expected_revision=0)
            result = {'import_id': identity, 'export': self.exports._view(tx, updated)}
            tx.commit()
        return result
