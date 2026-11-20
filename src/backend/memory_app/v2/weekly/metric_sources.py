from datetime import datetime, timezone

from backend.recognition import RecognitionError, WorkScope
from backend.recognition.experience_origins import ExperienceOriginError, read_experience_origin
from backend.recognition.external_turn_facts import source_store
from backend.recognition.material_logical_scope import material_scope_visible
from ...original_sources import document_roots, resolve
from ...transaction_records import TransactionRecords
from ..insight_validity import from_confirmation
from ..skills.preferences import preferences
from ..skills.use_history import UseHistory, event_time
from ..skills.uses import COLLECTION
from .metrics import derive_weeks


def timestamp(value):
    if not isinstance(value, str):
        return None
    try:
        result = datetime.fromisoformat(value.replace('Z', '+00:00'))
    except ValueError:
        return None
    return result.astimezone(timezone.utc) if result.tzinfo is not None else None


class _Reader(TransactionRecords):
    def list_matching(self, collection, **fields):
        return tuple(row for row in self.list(collection)
            if all(row.payload.get(key) == value for key, value in fields.items()))


class MetricSources:
    def __init__(self, library, reader):
        self.library, self.reader = library, reader
        self.namespace = library.documents.namespace_id
        self.received = {}
        self.originals = self._originals()
        self.versions = {}
        for row in reader.list('recognition_versions'):
            body = row.payload
            snapshot = body.get('snapshot', {})
            identity, revision = body.get('recognition_id'), body.get('recognition_revision')
            if (row.revision == 1 and row.object_id == f"{identity}~v{body.get('version')}"
                    and snapshot.get('id') == identity and snapshot.get('version') == body.get('version')):
                self.versions[identity, revision] = snapshot

    def personal(self, project):
        if not isinstance(project, str) or not project:
            return False
        row = self.reader.read('v2_projects', project)
        return row is None or row.payload.get('scope_kind', 'personal') == 'personal'

    def visible(self, kind, identity, project):
        return self.personal(project) and material_scope_visible(self.reader, material_type=kind,
            identity=identity, project_id=project, namespace_id=self.namespace, logical_scope_kind='personal')

    def _originals(self):
        result = {}
        for row in self.reader.list('workspace_items'):
            project = row.payload.get('project_id')
            if self.visible('workspace_item', row.object_id, project):
                result['original_item', row.object_id] = (project, timestamp(row.payload.get('created_at')))
        for body in source_store(self.reader).list('sources'):
            identity, project = body.get('id'), body.get('project_id', 'default')
            if not isinstance(identity, str) or not self.visible('original_source', identity, project):
                continue
            try:
                key = resolve(self.reader, WorkScope('local-user', project), identity)
            except RecognitionError:
                continue
            # 同一次投喂的确认来源是原件别名，保留投喂时刻。
            if key not in result:
                result[key] = (project, timestamp(body.get('created_at')))
        return result

    def confirmations(self):
        result = []
        for row in self.reader.list('recognitions'):
            scope = row.payload.get('scope', {})
            if scope.get('user_id') != 'local-user' or not self.personal(scope.get('project_id')):
                continue
            confirmation = from_confirmation(self.reader, row.object_id)
            if confirmation is not None:
                result.append(timestamp(confirmation['valid_from']))
        return result

    def _recognition(self, project, identity, revision, visited):
        key = ('recognition', identity, revision)
        self._visit(visited, key)
        current = self.reader.read('recognitions', identity)
        payload = (current.payload if current is not None and current.revision == revision
            else self.versions.get((identity, revision)))
        if payload is None or payload.get('scope') != {'user_id': 'local-user', 'project_id': project}:
            return None
        dates = []
        for kind, ids_field, revisions_field in (('experience', 'source_experience_ids', 'source_experience_revisions'),
                ('recognition', 'source_recognition_ids', 'source_recognition_revisions')):
            revisions = payload.get(revisions_field, {})
            for source in payload.get(ids_field, []):
                source_revision = revisions.get(source)
                if type(source_revision) is not int:
                    return None
                values = (self._experience if kind == 'experience' else self._recognition)(
                    project, source, source_revision, set(visited))
                if values is None:
                    return None
                dates.extend(values)
        return dates or None

    @staticmethod
    def _visit(visited, key):
        if key in visited or len(visited) >= 256:
            raise RecognitionError('weekly_source_history_unavailable')
        visited.add(key)

    def _experience(self, project, identity, revision, visited):
        self._visit(visited, ('experience', identity, revision))
        row = self.reader.read('recognition_experiences', identity)
        if (row is None or row.revision != revision
                or row.payload.get('scope') != {'user_id': 'local-user', 'project_id': project}):
            return None
        origin = read_experience_origin(self.reader, row)
        if origin is not None:
            marker, original = origin
            return self._experience(marker.payload['source_project_id'], original.object_id,
                marker.payload['source_revision'], visited)
        dates = []
        for ref in row.payload.get('provenance', {}).get('source_refs', []):
            kind, identity, revision = ref.get('type'), ref.get('id'), ref.get('revision')
            if type(revision) is not int:
                return None
            if kind == 'document':
                values = self._document(project, identity, revision, set(visited))
            elif kind in {'experience', 'recognition'}:
                values = (self._experience if kind == 'experience' else self._recognition)(
                    project, identity, revision, set(visited))
            else:
                return None
            if values is None:
                return None
            dates.extend(values)
        return dates or None

    def _document(self, project, identity, revision, visited):
        self._visit(visited, ('document', identity, revision))
        row = self.reader.read('document_revisions', f'{identity}~r{revision}')
        document = self.reader.read('documents', identity)
        if (row is None or document is None or document.payload.get('project_id') != project
                or row.payload.get('document_id') != identity or row.payload.get('revision') != revision
                or not self.visible('document', identity, project)):
            return None
        refs = row.payload.get('source_snapshot', {}).get('source_refs')
        roots = document_roots(self.reader, WorkScope('local-user', project), refs)
        dates = []
        for kind, identity, version in roots:
            if kind == 'experience':
                values = self._experience(project, identity, version, set(visited))
                if values is None:
                    return None
                dates.extend(values)
            else:
                key = (resolve(self.reader, WorkScope('local-user', project), identity)
                    if kind == 'original_source' else (kind, identity))
                original = self.originals.get(key)
                if original is None or original[0] != project or original[1] is None:
                    return None
                dates.append(original[1])
        return dates or None

    def received_at(self, interval):
        if interval.get('source_type') == 'import':
            return None
        key = (interval['project_id'], tuple(sorted((source['id'], source['revision']) for source in interval['sources'])))
        if key not in self.received:
            self.received[key] = self._received_at(interval)
        return self.received[key]

    def _received_at(self, interval):
        dates = []
        try:
            for source in interval['sources']:
                values = self._recognition(interval['project_id'], source['id'], source['revision'], set())
                if values is None:
                    return None
                dates.extend(values)
        except (RecognitionError, ExperienceOriginError):
            return None
        return min(dates) if dates else None


def derive_metrics(library, reader, *, reference=None):
    reader = _Reader(reader)
    sources = MetricSources(library, reader)
    enabled = preferences(reader)['usage_enabled']
    uses, imported, complete = [], set(), True
    if enabled:
        history = UseHistory(reader)
        complete = history.valid
        for row in reader.list(COLLECTION):
            if row.revision != 1 or set(row.payload) != {'name', 'time', 'target'}:
                raise ValueError('skill_use_binding_invalid')
            interval = history.resolve(row.payload)
            if interval is None:
                complete = False
            elif sources.personal(interval['project_id']):
                uses.append((interval['export_id'], event_time(row.payload['time']), sources.received_at(interval)))
                if interval.get('source_type') == 'import':
                    imported.add(interval['export_id'])
    return derive_weeks(reference if reference is not None else datetime.now(timezone.utc),
        inputs=[at for _, at in sources.originals.values()], confirmed=sources.confirmations(),
        uses=uses, imported_skills=imported, usage_enabled=enabled, usage_complete=complete)
