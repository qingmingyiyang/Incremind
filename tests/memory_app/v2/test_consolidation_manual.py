from datetime import datetime, timezone, timedelta
from types import SimpleNamespace

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from backend.memory_app.v2.consolidation import Consolidation, install_consolidation_routes
from backend.memory_app.v2.jobs import install_job_routes
from backend.memory_app.v2.policies import override
from backend.recognition import RecognitionService
from core.document_engine import SQLiteDocumentRepository
from core.storage_provider import SQLiteStructuredRecordStore


@pytest.fixture
def env(tmp_path):
    records = SQLiteStructuredRecordStore(tmp_path / 'manual.sqlite3')
    service = RecognitionService(records)
    documents = SQLiteDocumentRepository(records)
    consolidation = Consolidation(records, service, documents)
    app = FastAPI()
    install_consolidation_routes(app, records=records, consolidation=consolidation)
    install_job_routes(app, records=records, service=service)
    with TestClient(app) as http:
        yield SimpleNamespace(records=records, service=service, documents=documents, http=http)


def test_running_project_reuses_job_and_other_project_has_independent_budget(env):
    callbacks = []
    conso = Consolidation(env.records, env.service, env.documents, None)
    with override(trigger='@2', consolidate='@2'):
        first = conso.request('alpha', callbacks.append)
        assert conso.request('alpha', callbacks.append) == first
        assert len(callbacks) == 1
        second = conso.request('beta', callbacks.append)
        assert second != first and len(callbacks) == 2
        assert conso.status('alpha')['running'] is True
        assert conso.status('beta')['job_id'] == second['job_id']
        callbacks[0]()
        assert conso.status('alpha')['limit'] is True
        assert conso.status('beta')['running'] is True
        with pytest.raises(HTTPException) as error:
            conso.request('alpha', callbacks.append)
        assert error.value.detail == 'consolidate_limit'
        callbacks[1]()
    assert [row.payload['status'] for row in env.records.list('v2_consolidation_runs')] == ['completed', 'completed']


def test_status_route_is_strictly_read_only_and_manual_returns_only_job_id(env):
    before = {name: env.records.list(name) for name in ('v2_consolidation_runs', 'v2_learning_accumulation', 'v2_memory_turn_keys')}
    response = env.http.get('/api/v2/library/consolidate?project_id=alpha')
    assert response.status_code == 200
    assert response.json() == {'score': 0, 'limit': False, 'running': False, 'job_id': None}
    assert {name: env.records.list(name) for name in before} == before
    with override(trigger='@2', consolidate='@2'):
        response = env.http.post('/api/v2/library/consolidate', json={'project_id': 'alpha'})
    assert response.status_code == 200 and set(response.json()) == {'job_id'}
    assert env.http.post('/api/v2/library/consolidate', json={'project_id': 'alpha', 'extra': True}).status_code == 400
    beta = env.http.post('/api/v2/library/consolidate', json={'project_id': 'beta'})
    assert beta.status_code == 200 and beta.json()['job_id'] != response.json()['job_id']
    assert env.http.get('/api/v2/library/consolidate?project_id=beta').json()['job_id'] is None
    items = env.http.get('/api/v2/jobs?project_id=alpha').json()['items']
    row = next(item for item in items if item['id'] == response.json()['job_id'])
    assert row['kind'] == 'task' and row['target'] == {'type': 'task', 'id': row['id']}
    assert not any(item['id'] == row['id'] for item in env.http.get('/api/v2/jobs?project_id=beta').json()['items'])


def test_stale_same_day_job_is_fenced_before_its_replacement_is_exposed(env):
    instant = [datetime(2026, 5, 1, 12, tzinfo=timezone.utc)]
    conso = Consolidation(env.records, env.service, env.documents, None, now=lambda: instant[0])
    callbacks = []
    with override(trigger='@2', consolidate='@2'):
        first = conso.request('alpha', callbacks.append)
        instant[0] += timedelta(seconds=601)
        second = conso.request('alpha', callbacks.append)
        assert first != second and len(callbacks) == 2
        assert conso.status('alpha')['job_id'] == second['job_id']
        assert env.records.read('v2_consolidation_jobs', first['job_id']).payload['status'] == 'failed'
