from copy import deepcopy
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse

from backend.recognition import RecognitionError
from core.storage_provider.sqlite_uow import begin_read
from ...transaction_records import TransactionRecords
from ...workspace_contracts import _project
from ..links import InsightLinks
from ..skill_exports import SkillExports
from ..skill_export_routes import _user_domain
from ..skills.publications import SkillPublications, publication_rows

GROUPS = ('pending', 'needs_update', 'conflicts', 'contradictions', 'unused', 'published')


class WeeklySummary:
    def __init__(self, library):
        self.library = library
        self.records, self.service = library.records, library.service
        self.exports = SkillExports(self.records, self.service, owner_id='local-user')
        self.publications = SkillPublications(self.exports)

    def _projects(self, reader):
        projects = {row.object_id for row in reader.list('v2_projects')
            if row.payload.get('scope_kind', 'personal') == 'personal'}
        for collection in ('recognition_candidates', 'recognitions'):
            for row in reader.list(collection):
                scope = row.payload.get('scope', {})
                if scope.get('user_id') == 'local-user' and isinstance(scope.get('project_id'), str):
                    projects.add(scope['project_id'])
        return sorted(projects)

    def _publication(self, reader, row):
        body = row.payload
        expected, changed, unavailable = None, False, None
        imported = body.get('source_type') == 'import'
        try:
            draft = self.exports._row(reader, body['project_id'], body['export_id'])
            expected = draft.revision
            if imported:
                if (draft.payload.get('document_origin') != 'import'
                        or body['import_source'] != {'id': draft.payload['source_import_id'],
                            'revision': draft.payload['source_import_revision']}):
                    raise ValueError('skill_source_unavailable')
            else:
                self.publications._published_privacy(reader, body['project_id'], body['sources'])
                current = self.publications._current_sources(reader, body['project_id'], body['sources'],
                    draft.payload['scene'], published=True, scope_version=body['policy_versions']['scope'],
                    export_version=body['policy_versions']['skill_export'])
                changed = any(old['revision'] != new['revision'] for old, new in zip(body['sources'], current))
        except RecognitionError:
            changed = True
            unavailable = 'skill_source_unavailable'
        except ValueError as error:
            if str(error) not in {'skill_export_unavailable', 'skill_source_private', 'skill_source_unavailable',
                    'skill_revision_conflict', 'skill_import_unavailable'}:
                raise
            changed = True
            unavailable = ('skill_source_unavailable' if str(error) in {
                'skill_revision_conflict', 'skill_import_unavailable'} else str(error))
        return {'export_id': body['export_id'], 'expected_revision': expected, 'target': body['target'],
            'name': body['name'], 'project_id': body['project_id'], 'status': body['status'],
            'published_revision': body['published_revision'], 'needs_update': changed,
            'unavailable_reason': unavailable,
            **({'source_import_id': body['import_source']['id']} if imported else {}),
            'source_recognitions': [{'id': source['id'], 'revision': source['revision']} for source in body['sources']]}

    def _source_view(self, views, project, source):
        current = views.get((project, source['id']))
        if current is not None:
            return deepcopy(current)
        # 认识不可读时只展示真实发布时保存的正文，明确其当前不可用。
        return {'id': source['id'], 'project_id': project, 'kind': 'recognition', 'state': None,
            'text': source['text'], 'conditions': list(source['conditions']), 'scene': source['scene'],
            'revision': source['revision'], 'namespace': self.library.namespace, 'available': False}

    def _published(self, reader, views):
        insights, associations = {}, []
        for row in publication_rows(reader, 'local-user'):
            body = row.payload
            if body['status'] != 'published':
                continue
            association = self._publication(reader, row)
            associations.append(association)
            for source in body['sources']:
                key = (body['project_id'], source['id'])
                if key not in insights:
                    insights[key] = {**self._source_view(views, body['project_id'], source),
                        'publications': [], 'usage_counts': {'codex': None, 'claude': None}}
                insights[key]['publications'].append(deepcopy(association))
        return list(insights.values()), associations

    def _conflicts(self, reader, associations, views):
        published = {}
        for item in associations:
            key = (item['project_id'], item['name'], item['target'])
            published.setdefault(key, []).append(item)
        grouped = {}
        for row in reader.list('v2_skill_sync_states'):
            body = row.payload
            if (body.get('kind') != 'report' or body.get('owner_id') != 'local-user'
                    or body.get('result') != 'conflict' or not body.get('directory_names')):
                continue
            for key, matches in published.items():
                if (body['name'], body['target']) != key[1:]:
                    continue
                project, name, target = key
                entry = grouped.setdefault(key, {'id': project + ':' + target + ':' + name,
                    'project_id': project, 'name': name, 'target': target, 'devices': {},
                    'publications': deepcopy(matches), 'recognitions': []})
                device = {'device_id': body['device_id'], 'revision': body['revision'], 'at': body['at']}
                previous = entry['devices'].get(body['device_id'])
                if previous is None or (device['at'] or '') > (previous['at'] or ''):
                    entry['devices'][body['device_id']] = device
        for key, entry in grouped.items():
            entry['devices'] = sorted(entry['devices'].values(), key=lambda item: item['device_id'])
            identities = {source['id'] for item in entry['publications'] for source in item['source_recognitions']}
            entry['recognitions'] = [deepcopy(views[(key[0], identity)]) for identity in sorted(identities)
                if (key[0], identity) in views]
        return [grouped[key] for key in sorted(grouped)]

    def _contradictions(self, reader, views):
        links = InsightLinks(TransactionRecords(reader), self.service, source_owner=self.records)
        pairs = {}
        for (project, identity), view in views.items():
            if view['kind'] != 'recognition' or view['state'] != 'active':
                continue
            for edge in links.list(project, identity):
                if edge['kind'] != 'refutes':
                    continue
                other = next((views[key] for key in ((project, edge['other_id']), ('me', edge['other_id']))
                    if key in views), None)
                if other is None:
                    continue
                left, right = sorted((view, other), key=lambda item: item['id'])
                key = (project, left['id'], right['id'])
                value = {**edge, 'project_id': project, 'left': deepcopy(left), 'right': deepcopy(right)}
                if key not in pairs or edge['state'] == 'active':
                    pairs[key] = value
        return [pairs[key] for key in sorted(pairs)]

    def get(self, project_id=None, scene=None, q='', *, reference=None):
        if scene is not None and project_id is None:
            raise ValueError('weekly_scene_requires_project')
        reference = datetime.now(timezone.utc) if reference is None else reference
        if not isinstance(reference, datetime) or reference.tzinfo is None:
            raise ValueError('weekly_reference_requires_timezone')
        with begin_read(self.records) as reader:
            views = {(project, item['id']): item for project in self._projects(reader)
                for item in self.library.insights(project, reader=reader)}
            published, associations = self._published(reader, views)
            from ..skills.use_summary import apply_usage
            usage_enabled, unused = apply_usage(reader, published, reference=reference)
            conflict_views = {**views, **{(item['project_id'], item['id']): item for item in published}}
            groups = {'pending': [deepcopy(item) for item in views.values() if item['state'] == 'pending'],
                'needs_update': [item for item in published if any(value['needs_update'] for value in item['publications'])],
                'conflicts': self._conflicts(reader, associations, conflict_views),
                'contradictions': self._contradictions(reader, views), 'unused': unused, 'published': published}
            from .metric_sources import derive_metrics
            weeks = derive_metrics(self.library, reader, reference=reference)
        overall = {key: len(groups[key]) for key in GROUPS}
        projects = {}
        for item in groups['pending']:
            projects[item['project_id']] = projects.get(item['project_id'], 0) + 1
        most_pending = min(projects, key=lambda key: (-projects[key], key)) if projects else None
        folded = q.casefold()

        def matches(item):
            return ((project_id is None or item['project_id'] == project_id)
                and (scene is None or item.get('scene') == scene)
                and folded in item.get('text', '').casefold())

        scoped = {}
        for key, rows in groups.items():
            if key == 'conflicts':
                scoped[key] = [item for item in rows if any(matches(value) for value in item['recognitions'])
                    or not item['recognitions'] and any(value.get('source_import_id') for value in item['publications'])
                    and (project_id is None or item['project_id'] == project_id)
                    and scene is None and folded in item['name'].casefold()]
            elif key == 'contradictions':
                scoped[key] = [item for item in rows if any(matches(item[value]) for value in ('left', 'right'))]
            else:
                scoped[key] = [item for item in rows if matches(item)]
        return {'groups': scoped, 'counts': {key: len(scoped[key]) for key in GROUPS},
            'overall_counts': overall, 'most_pending_project_id': most_pending,
            'usage_enabled': usage_enabled, 'metrics': weeks[0]['metrics'], 'weeks': weeks}


def install_weekly_routes(application, *, library, models):
    summary = WeeklySummary(library)

    def user_domain(request: Request):
        _user_domain(request, records=library.records, service=library.service, models=models)

    router = APIRouter(prefix='/api/v2/weekly', dependencies=[Depends(user_domain)])

    @router.get('/summary')
    def read(project_id: str | None = None, scene: str | None = None, q: str = ''):
        try:
            result = summary.get(_project(project_id) if project_id is not None else None, scene or None, q)
        except ValueError as error:
            if str(error) != 'weekly_scene_requires_project':
                raise
            raise HTTPException(400, 'weekly_scene_requires_project') from None
        return JSONResponse(result, headers={'Cache-Control': 'no-store'})

    application.include_router(router)
