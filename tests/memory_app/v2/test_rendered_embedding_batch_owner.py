from copy import deepcopy
from dataclasses import replace

import pytest


def test_batch_has_stable_retrieval_owner_and_preserves_legacy_identity():
    from backend.recognition_retrieval.service import RenderedEmbeddingBatch
    from backend.memory_app.v2.shared_rendered_preparation import RenderedEmbeddingBatch as LegacyBatch

    assert LegacyBatch is RenderedEmbeddingBatch
    assert RenderedEmbeddingBatch.__module__ == 'backend.recognition_retrieval.service'


def test_batch_uses_real_cache_and_normalized_entries_without_changing_inputs(tmp_path):
    from backend.recognition_retrieval.service import RenderedEmbeddingBatch, SQLiteEmbeddingCache, _entry

    entries = [{'id': identity, 'revision': 1, 'project_id': 'alpha',
        'content': '  同文片段\n\n', 'source_refs': []} for identity in ('entry-a', 'entry-b')]
    before = deepcopy(entries)
    cache = SQLiteEmbeddingCache(str(tmp_path / 'cache.sqlite3'))
    try:
        cache.write(model_id='sample-cache', entry=_entry(entries[0]), vector=(1.0,))
        batch = RenderedEmbeddingBatch(entries)
        for raw in entries:
            entry = _entry(raw)
            batch.observe(entry, cache.read(model_id='sample-cache', entry=entry))
        assert batch.missing_ids == ('entry-b',)
        assert entries == before
        assert cache.read(model_id='sample-cache', entry=_entry(entries[0])) == (1.0,)
    finally:
        cache.close()


def test_batch_rejects_duplicate_normalized_ids():
    from backend.recognition import RecognitionConflict
    from backend.recognition_retrieval.service import RenderedEmbeddingBatch

    entry = {'id': 'entry-a', 'revision': 1, 'project_id': 'alpha', 'content': '正文'}
    with pytest.raises(RecognitionConflict, match='^shared_rendered_input_batch_changed$'):
        RenderedEmbeddingBatch([entry, {**entry, 'id': ' entry-a '}])


@pytest.mark.parametrize('change', [{'revision': 2}, {'content': '更新正文'}])
def test_batch_rejects_revision_or_body_drift(change):
    from backend.recognition import RecognitionConflict
    from backend.recognition_retrieval.service import RenderedEmbeddingBatch, _entry

    raw = {'id': 'entry-a', 'revision': 1, 'project_id': 'alpha', 'content': '正文'}
    batch = RenderedEmbeddingBatch([raw])
    with pytest.raises(RecognitionConflict, match='^shared_rendered_input_batch_changed$'):
        batch.observe(replace(_entry(raw), **change), None)


def test_batch_rejects_repeated_observation():
    from backend.recognition import RecognitionConflict
    from backend.recognition_retrieval.service import RenderedEmbeddingBatch, _entry

    raw = {'id': 'entry-a', 'revision': 1, 'project_id': 'alpha', 'content': '正文'}
    batch = RenderedEmbeddingBatch([raw])
    batch.observe(_entry(raw), None)
    with pytest.raises(RecognitionConflict, match='^shared_rendered_input_batch_changed$'):
        batch.observe(_entry(raw), None)
    assert batch.missing_ids == ('entry-a',)
