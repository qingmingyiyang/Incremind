from copy import deepcopy
from datetime import datetime, timezone
from uuid import uuid4

from backend.recognition import RecognitionError, WorkScope
from backend.shared.secret_detection import contains_secret
from ...source_egress import SourceEgressService
from ..insights import insight_view, source_documents, source_experiences
from ..insight_validity import from_confirmation, read_validity
from ..policies import get, version
from ..privacy import external_egress_allowed
from ..skill_exports import COLLECTION as EXPORTS
from ..skill_package import validate_document
from .import_records import adoption_allowed, adoption_bindings, delivery_directory, import_source, path_available

COLLECTION = 'v2_skill_publications'
TARGETS = ('codex', 'claude')


def publication_rows(reader, owner):
    return [row for row in reader.list(COLLECTION)
        if row.payload.get('kind') == 'publication' and row.payload.get('owner_id') == owner]


class SkillPublications:
    def __init__(self, exports):
        self.exports = exports
        self.records, self.service, self.owner = exports.records, exports.service, exports.owner_id

    def _current_sources(self, reader, project, sources, scene, *, export_version, published=False, scope_version=None):
        result = []
        for source in sources:
            row = reader.read('recognitions', source['id'])
            if row is None:
                raise ValueError('skill_source_unavailable')
            descriptor = {'id': row.object_id, 'revision': row.revision}
            if not published:
                qualified = self.exports._sources(reader, project, [descriptor], scene,
                    scope_version=scope_version)
                result.extend({**item, 'number': source['number']} for item in qualified)
                continue
            scope = WorkScope(self.owner, project)
            if row.payload.get('scope') != {'user_id': self.owner, 'project_id': project}:
                raise ValueError('skill_source_unavailable')
            qualified = self.service._qualified_recognition(reader, row)
            view = insight_view(reader, scope, row.object_id, service=self.service, source_owner=self.records)
            # 自动遗忘只改变召回强弱，已经明确发布的正文保留。
            if view and view['recall_by'] == 'auto' and view['state'] == 'forgotten':
                view = {**view, 'state': qualified.effective_state}
            if (view is None or not qualified.authorized or not get('skill_export', version=export_version)(
                    view, scene=scene, validity=read_validity(reader, row.object_id),
                    reference=datetime.now(timezone.utc).isoformat(), scope_version=scope_version)):
                raise ValueError('skill_source_unavailable')
            result.append({**source, **descriptor, 'text': row.payload['content'],
                'conditions': view['conditions'], 'scene': view['scene'],
                'source_snapshot': SourceEgressService(self.records, reader=reader).snapshot(scope,
                    [{'type': 'recognition', **descriptor}])})
        authority = SourceEgressService(self.records, reader=reader)
        for source in result:
            try:
                authority.require(source['source_snapshot'], 'generation')
            except RecognitionError as error:
                raise ValueError('skill_source_private') from error
        return result

    def _render_sources(self, reader, project, sources):
        scope, result = WorkScope(self.owner, project), []
        for source in sources:
            marker = from_confirmation(reader, source['id'])
            if marker is None:
                raise ValueError('skill_source_unavailable')
            experiences = source_experiences(reader, scope, (), [source['id']], source_owner=self.records)
            documents = source_documents(reader, scope, (), [source['id']])
            materials = []
            for identity in sorted(documents):
                row = reader.read('documents', identity)
                materials.append({'title': row.payload['title'], 'received_at': row.payload['created_at']})
            if not documents:
                # 直接记住的文字也有原收入时间，标题取既有来源标题或编号。
                for row in experiences:
                    materials.append({'title': row.payload.get('title') or row.object_id,
                        'received_at': row.payload['created_at']})
            result.append({**source, 'confirmed_at': marker['valid_from'], 'materials': materials})
        return result

    def create(self, project, *, sources, scene=None):
        if scene is not None and (not isinstance(scene, str) or not scene.strip()):
            raise ValueError('invalid_skill_scene')
        if not isinstance(sources, list) or len(sources) != 1:
            raise ValueError('skill_source_unavailable')
        with self.records.begin() as tx:
            frozen = self.exports._sources(tx, project, sources, scene)
            reviewed = next((row for row in tx.list(EXPORTS)
                if row.payload.get('owner_id') == self.owner and row.payload.get('project_id') == project
                and row.payload.get('generation_turn_id') is not None and row.payload.get('reviewed') is True
                and row.payload.get('reviewed_by') == self.owner and row.payload.get('sources') == frozen
                and row.payload.get('scene') == scene), None)
            if reviewed is not None:
                updated = self._publish(tx, reviewed)
                result = self.exports._view(tx, updated)
                tx.commit()
                return result
            source = frozen[0]
            rendered = get('skill_render')(sources=self._render_sources(tx, project, frozen),
                target='codex', revision=1)
            document = validate_document({'name': rendered['name'],
                'description': '；'.join(source['conditions'])[:200], 'trigger': '；'.join(source['conditions']),
                'steps': [{'text': source['text'], 'sources': [1]}], 'validation': source['conditions']}, source_count=1)
            row = tx.put(EXPORTS, 'skill-export-' + uuid4().hex, {
                'owner_id': self.owner, 'project_id': project, 'scene': scene, 'sources': frozen,
                'document': document, 'document_origin': 'recognition',
                'reviewed': False, 'reviewed_by': None, 'exported_revision': None,
                'document_version': 1, 'generation_turn_id': None, 'generation_turn_ids': [],
                'policy_versions': {'skill_export': '@1', 'scope': version('scope')}}, expected_revision=0)
            updated = self._publish(tx, row)
            result = self.exports._view(tx, updated)
            tx.commit()
        return result

    def publish(self, project, identity, *, expected_revision, target=None):
        with self.records.begin() as tx:
            current = self.exports._row(tx, project, identity, expected_revision)
            if target is not None and current.payload.get('document_origin') != 'import' and not any(
                    row.payload['export_id'] == identity for row in adoption_bindings(tx, self.owner)):
                raise ValueError('invalid_skill_fields')
            row = self._publish(tx, current, target=target)
            result = self.exports._view(tx, row)
            tx.commit()
        return result

    def _publish(self, tx, current, *, target=None):
        project, identity = current.payload['project_id'], current.object_id
        imported = current.payload.get('document_origin') == 'import'
        if target is not None and target not in TARGETS:
            raise ValueError('invalid_skill_fields')
        automatic_document = current.payload.get('document_origin') == 'recognition'
        if not automatic_document and (not current.payload['reviewed']
                or current.payload['reviewed_by'] != self.owner):
            raise ValueError('skill_review_required')
        if not automatic_document and self.exports._changed(tx, current):
            raise ValueError('skill_sources_changed')
        original = import_source(tx, current, self.owner) if imported else None
        sources = [] if imported else self._current_sources(tx, project, current.payload['sources'], current.payload['scene'],
            scope_version=current.payload['policy_versions']['scope'],
            export_version=current.payload['policy_versions']['skill_export'])
        targets = [choice for choice in TARGETS if (target is None or target == choice)
            and external_egress_allowed(tx, project, choice) and adoption_allowed(tx, self.owner, identity, choice)]
        if not targets:
            raise ValueError('skill_publication_egress_disabled')
        rows = publication_rows(tx, self.owner)
        own = [row for row in rows if row.payload['export_id'] == identity]
        published_revision = max((row.payload['published_revision'] for row in own), default=0) + 1
        rendered_sources = [] if imported else self._render_sources(tx, project, sources)
        rendered = {target: {'name': original.payload['name'], 'content': original.payload['content']} if imported else get('skill_render')(sources=rendered_sources, target=target,
            revision=published_revision, document=None if automatic_document else current.payload['document'])
            for target in targets}
        if any(contains_secret(item['content']) for item in rendered.values()):
            raise ValueError('skill_source_private')
        for target in targets:
            other = [row for row in rows if row.payload['target'] == target
                and row.payload['status'] == 'published' and row.payload['export_id'] != identity]
            if len(other) >= 30:
                raise ValueError('skill_publication_limit')
            if any(row.payload['name'] == rendered[target]['name'] for row in other):
                raise ValueError('skill_publication_name_conflict')
            directory = delivery_directory(tx, self.owner, identity, target, rendered[target]['name'])
            if not path_available(tx, self.owner, identity, target, directory, rows):
                raise ValueError('skill_adoption_path_conflict')
        action = 'update' if any(row.payload['status'] == 'published' and row.payload['target'] in targets for row in own) else 'publish'
        receipt = self._receipt(tx, current, action, targets, sources, published_revision,
            [{'target': target, 'revision': published_revision, 'sources': [
                {'id': source['id'], 'revision': source['revision']} for source in sources],
                **rendered[target]} for target in targets])
        for target in targets:
            previous = next((row for row in own if row.payload['target'] == target), None)
            tx.put(COLLECTION, identity + '-' + target, {'kind': 'publication', 'owner_id': self.owner,
                'project_id': project, 'export_id': identity, 'target': target, 'status': 'published',
                'sources': deepcopy(sources), 'published_revision': published_revision,
                **({'source_type': 'import', 'import_source': {'id': current.payload['source_import_id'],
                    'revision': current.payload['source_import_revision']}} if imported else {}),
                'receipt_id': receipt, 'needs_update': False, 'policy_versions': {} if imported else {
                    **current.payload['policy_versions'], 'skill_render': version('skill_render')},
                **rendered[target]}, expected_revision=previous.revision if previous else 0)
        return tx.put(EXPORTS, identity, {**current.payload, 'sources': sources}, expected_revision=current.revision)

    def _receipt(self, tx, current, action, targets, sources, published_revision, deliveries):
        identity = 'skill-receipt-' + uuid4().hex
        imported = current.payload.get('document_origin') == 'import'
        origin = {'source_type': 'import', 'import_source': {'id': current.payload['source_import_id'],
            'revision': current.payload['source_import_revision']}} if imported else {}
        tx.put(COLLECTION, identity, {'kind': 'receipt', 'owner_id': self.owner,
            'project_id': current.payload['project_id'], 'export_id': current.object_id,
            'action': action, 'targets': list(targets), 'sources': [
                {'id': source['id'], 'revision': source['revision']} for source in sources],
            'published_revision': published_revision, 'deliveries': deepcopy(deliveries),
            **origin, 'policy_versions': {} if imported else {**current.payload['policy_versions'], 'skill_render': version('skill_render')},
            'at': datetime.now(timezone.utc).isoformat()}, expected_revision=0)
        return identity

    def revoke(self, project, identity, *, expected_revision):
        with self.records.begin() as tx:
            current = self.exports._row(tx, project, identity, expected_revision)
            rows = [row for row in publication_rows(tx, self.owner)
                if row.payload['export_id'] == identity and row.payload['status'] == 'published']
            if not rows:
                raise ValueError('skill_export_unavailable')
            sources = []
            for row in rows:
                for source in row.payload['sources']:
                    descriptor = {'id': source['id'], 'revision': source['revision']}
                    if descriptor not in sources:
                        sources.append(descriptor)
            receipt = self._receipt(tx, current, 'revoke', [row.payload['target'] for row in rows],
                sources, max(row.payload['published_revision'] for row in rows), [{
                    'target': row.payload['target'], 'revision': row.payload['published_revision'],
                    'name': row.payload['name'], 'content': row.payload['content'], 'sources': [
                        {'id': source['id'], 'revision': source['revision']} for source in row.payload['sources']]}
                    for row in rows])
            for row in rows:
                tx.put(COLLECTION, row.object_id, {**row.payload, 'status': 'revoked',
                    'receipt_id': receipt}, expected_revision=row.revision)
            updated = tx.put(EXPORTS, identity, dict(current.payload), expected_revision=current.revision)
            result = self.exports._view(tx, updated)
            tx.commit()
        return result

    def _published_privacy(self, reader, project, sources):
        scope = WorkScope(self.owner, project)
        authority = SourceEgressService(self.records, reader=reader)
        checked = set()
        for source in sources:
            snapshot = source['source_snapshot']
            if snapshot.get('scope') != {'user_id': self.owner, 'project_id': project}:
                raise ValueError('skill_source_private')
            authority.require(snapshot, 'generation')
            # 旧正文沿用旧来源闭包；当前认识更换来源不会授予旧来源新的外发资格。
            for node in snapshot['nodes']:
                key = (node['type'], node['id'])
                if key in checked:
                    continue
                checked.add(key)
                current = authority.policy(scope, *key)
                if not current['allowed_purposes']:
                    raise ValueError('skill_source_private')
                if 'incarnation' in node:
                    actual = authority.snapshot(scope, [{'type': key[0], 'id': key[1],
                        'revision': current['source_revision']}])
                    root = next(item for item in actual['nodes'] if (item['type'], item['id']) == key)
                    if root.get('incarnation') != node['incarnation']:
                        raise ValueError('skill_source_private')

    def manifest_items(self, tx):
        result = []
        for row in publication_rows(tx, self.owner):
            payload = row.payload
            if payload['status'] != 'published':
                continue
            eligible, changed = True, False
            try:
                draft = self.exports._row(tx, payload['project_id'], payload['export_id'])
                if draft.payload.get('document_origin') == 'import':
                    import_source(tx, draft, self.owner)
                else:
                    self._published_privacy(tx, payload['project_id'], payload['sources'])
                    sources = self._current_sources(tx, payload['project_id'], payload['sources'],
                        draft.payload['scene'], published=True, scope_version=payload['policy_versions']['scope'],
                        export_version=payload['policy_versions']['skill_export'])
                    changed = any(old['revision'] != new['revision'] for old, new in zip(payload['sources'], sources))
            except (RecognitionError, ValueError):
                eligible, changed = False, True
            if changed != payload['needs_update']:
                tx.put(COLLECTION, row.object_id, {**payload, 'needs_update': changed}, expected_revision=row.revision)
            if (eligible and external_egress_allowed(tx, payload['project_id'], payload['target'])
                    and adoption_allowed(tx, self.owner, payload['export_id'], payload['target'])):
                result.append({'export_id': payload['export_id'], 'project_id': payload['project_id'],
                    'name': payload['name'], 'target': payload['target'], 'revision': payload['published_revision'],
                    'content': payload['content'], 'needs_update': changed,
                    **({'source_import_id': draft.payload['source_import_id']}
                        if draft.payload.get('document_origin') == 'import' else {})})
        return result
