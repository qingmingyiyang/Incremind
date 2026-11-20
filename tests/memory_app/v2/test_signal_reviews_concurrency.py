from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from threading import Barrier, Thread
from time import monotonic, sleep
import socket

import httpx
import pytest
import uvicorn
from fastapi import FastAPI

from backend.memory_app.v2.signal_reviews import install_signal_review_routes
from backend.recognition import RecognitionService
from core.document_engine import SQLiteDocumentRepository
from core.storage_provider import SQLiteStructuredRecordStore


@pytest.fixture
def live_reviews(tmp_path):
    records = SQLiteStructuredRecordStore(tmp_path / 'records.sqlite3')
    application = FastAPI()
    install_signal_review_routes(application, records=records,
        service=RecognitionService(records), documents=SQLiteDocumentRepository(records))
    listener = socket.socket()
    listener.bind(('127.0.0.1', 0))
    server = uvicorn.Server(uvicorn.Config(application, log_level='error'))
    thread = Thread(target=server.run, kwargs={'sockets': [listener]})
    thread.start()
    try:
        deadline = monotonic() + 20
        while not server.started:
            if not thread.is_alive() or monotonic() > deadline:
                raise RuntimeError('样例纠偏服务未就绪')
            sleep(0.05)
        with httpx.Client(base_url=f'http://127.0.0.1:{listener.getsockname()[1]}',
                          trust_env=False, timeout=30) as client:
            yield records, client
    finally:
        server.should_exit = True
        thread.join(20)
        listener.close()
        assert not thread.is_alive(), '样例纠偏服务未退出'


def parallel_reads(client, project):
    barrier = Barrier(2)
    def read(_):
        barrier.wait()
        response = client.get('/api/v2/library/signal-reviews', params={'project_id': project})
        return response.status_code, response.json()
    with ThreadPoolExecutor(max_workers=2) as executor:
        return list(executor.map(read, range(2)))


def test_parallel_first_reads_share_empty_projection(live_reviews):
    records, client = live_reviews
    outcomes = [parallel_reads(client, f'local-{number}') for number in range(30)]
    assert all(status == 200 and body == {'items': []}
               for pair in outcomes for status, body in pair), outcomes
    rows = records.list('v2_signal_reviews')
    assert len(rows) == 30
    assert all(row.revision == 1 and row.payload == {'items': [], 'settings_revision': 0} for row in rows)
    assert records.list('v2_signal_decisions') == ()
    assert not records.list('recognitions')
    assert not records.list('v2_skill_exports')


def test_parallel_reads_preserve_identity_and_explicit_decision_revision(live_reviews):
    records, client = live_reviews
    now = datetime.now(timezone.utc)
    with records.begin() as tx:
        for number in range(2):
            tx.put('v2_turns', f'local-ask-{number}', {
                'project_id': 'local-pair', 'intent': 'ask', 'by': 'user',
                'created_at': (now - timedelta(seconds=5 - number)).isoformat(),
                'user_text': '样例项目预算应该怎么处理',
                'receipt': {'ask': {'answer': '样例预算按项目归属。', 'citations': []}},
            }, expected_revision=0)
        tx.commit()
    first = parallel_reads(client, 'local-pair')
    assert all(status == 200 for status, _ in first), first
    assert first[0][1] == first[1][1]
    item = first[0][1]['items'][0]
    assert item['kind'] == 'reask' and item['revision'] == 1
    again = parallel_reads(client, 'local-pair')
    assert all(status == 200 and body == first[0][1] for status, body in again)
    assert records.read('v2_signal_reviews', 'local-pair').revision == 1
    assert not records.list('v2_signal_decisions')
    stale = client.post('/api/v2/library/signal-reviews/decide', json={
        'project_id': 'local-pair', 'items': [{'id': item['id'], 'action': 'dismiss', 'expected_revision': 2}],
    })
    assert stale.status_code == 409 and stale.json()['detail'] == 'signal_reviews_changed'
    assert not records.list('v2_signal_decisions')
    accepted = client.post('/api/v2/library/signal-reviews/decide', json={
        'project_id': 'local-pair', 'items': [{'id': item['id'], 'action': 'dismiss', 'expected_revision': 1}],
    })
    assert accepted.status_code == 200 and accepted.json() == {'items': [{'id': item['id'], 'state': 'dismissed'}]}
    assert len(records.list('v2_signal_decisions')) == 1
    assert parallel_reads(client, 'local-pair') == [(200, {'items': []}), (200, {'items': []})]
    assert not records.list('recognitions')
    assert not records.list('v2_correction_events')
    assert not records.list('v2_skill_exports')
