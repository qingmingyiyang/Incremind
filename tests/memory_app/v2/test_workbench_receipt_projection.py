from copy import deepcopy
from importlib import import_module

import pytest


def _projection():
    return import_module('backend.memory_app.v2.workbench_receipts')


def test_stopped_shared_answer_preserves_the_compatibility_owner():
    projection = _projection()
    workbench = import_module('backend.memory_app.v2.workbench')
    assert workbench._shared_stopped_ask is projection._shared_stopped_ask
    receipt = _ask_turn()['receipt']['ask']
    result = projection._shared_stopped_ask(receipt, partial='保留部分回答')
    assert result['answer'] is None
    assert result['partial'] == '保留部分回答'
    assert result['interruption'] == 'stopped'
    assert result['citations'] == []
    assert result['model_usage'] == receipt['model_usage']
    assert result['model_cost'] == receipt['model_cost']
    assert 'extra_private' not in result


def _ask_turn():
    return {'id': 'turn-a', 'intent': 'ask', 'receipt': {'ask': {
        'answer': '保留回答', 'partial': '保留部分回答', 'interruption': 'stopped',
        'error': 'interrupted', 'no_match': False, 'model_usage': {'total_tokens': 3},
        'model_cost': {'amount': '0.01'}, 'citations': [{'n': 1, 'id': 'source-a'}],
        'layers': {'insight': 1}, 'trace': [{'id': 'source-a'}],
        'egress_receipt_id': 'egress-a', 'excluded_sources': [{'id': 'source-b'}],
        'context': {'entries': [{'id': 'source-a'}]}, 'search': {'id': 'search-a'},
        'elsewhere': [{'id': 'project-b'}], 'extra_private': '来源正文',
    }}}


def test_receipt_sources_are_detected_for_ask_multi_and_task():
    projection = _projection()
    ask = _ask_turn()
    task = {'intent': 'do', 'receipt': {'do': {'context': {'feedback': []}}}}
    recalled = {'intent': 'do', 'receipt': {'do': {'experts': [{'recalled': ['source-a']}]}}}
    multi = {'intent': 'multi', 'receipt': {'parts': [ask]}}
    assert projection.has_receipt_sources(ask) is True
    assert projection.has_receipt_sources(task) is True
    assert projection.has_receipt_sources(recalled) is True
    assert projection.has_receipt_sources(multi) is True


def test_empty_receipts_and_unrelated_task_fields_have_no_sources():
    projection = _projection()
    empty_context = import_module('backend.memory_app.workspace_contracts')._empty_ask_context()
    ask = {'intent': 'ask', 'receipt': {'ask': {'context': empty_context,
        'layers': {'insight': 0, 'source': 0}, 'citations': [], 'trace': []}}}
    task = {'intent': 'do', 'receipt': {'do': {'context': {'count': 2},
        'experts': [{'recalled': [], 'name': 'worker'}]}}}
    assert projection.has_receipt_sources(ask) is False
    assert projection.has_receipt_sources(task) is False
    assert projection.has_receipt_sources({'intent': 'multi', 'receipt': {'parts': [ask]}}) is False
    assert projection.has_receipt_sources(None) is False


def test_ask_projection_preserves_result_and_removes_all_source_fields():
    projection = _projection()
    original = _ask_turn()
    before = deepcopy(original)
    result = projection._without_sources(original)
    assert result == {'id': 'turn-a', 'intent': 'ask', 'receipt': {'ask': {
        'answer': '保留回答', 'partial': '保留部分回答', 'interruption': 'stopped',
        'error': 'interrupted', 'no_match': False, 'model_usage': {'total_tokens': 3},
        'model_cost': {'amount': '0.01'}, 'citations': [],
        'layers': {'insight': 0, 'summary': 0, 'note': 0, 'source': 0, 'persona': 0},
        'trace': [], 'egress_receipt_id': None, 'excluded_sources': [],
        'context': None, 'sources_available': False,
    }}}
    assert original == before
    assert projection.has_receipt_sources(result) is False


def test_multi_projection_changes_only_ask_parts_with_sources():
    projection = _projection()
    ask = _ask_turn()
    plain = {'intent': 'ask', 'receipt': {'ask': {'answer': '无来源回答'}}}
    task = {'intent': 'do', 'receipt': {'do': {'context': {'entries': ['source-a']}}}}
    original = {'id': 'multi-a', 'intent': 'multi', 'receipt': {'parts': [ask, plain, task]}}
    before = deepcopy(original)
    result = projection._without_sources(original)
    assert result['id'] == original['id']
    assert result['intent'] == 'multi'
    assert result['receipt']['parts'][0] == projection._without_sources(ask)
    assert result['receipt']['parts'][1] is plain
    assert result['receipt']['parts'][2] is task
    assert original == before


def test_task_projection_preserves_output_and_removes_recalled_context():
    projection = _projection()
    original = {'id': 'task-a', 'intent': 'do', 'receipt': {'do': {
        'document_id': 'document-a', 'state': 'done', 'output': {'text': '保留成果'},
        'division': [{'name': 'a', 'recalled': [{'id': 'source-a'}], 'state': 'done'}],
        'experts': ({'name': 'b', 'recalled': ['source-b']}, 'plain'),
        'context': {'entries': ['source-a'], 'feedback': ['feedback-a'], 'count': 2},
    }}}
    before = deepcopy(original)
    result = projection._without_sources(original)
    assert result == {'id': 'task-a', 'intent': 'do', 'receipt': {'do': {
        'document_id': 'document-a', 'state': 'done', 'output': {'text': '保留成果'},
        'division': [{'name': 'a', 'state': 'done'}],
        'experts': [{'name': 'b'}, 'plain'], 'context': {'count': 2},
    }}}
    assert original == before
    assert projection.has_receipt_sources(result) is False


def test_receipt_projection_keeps_existing_invalid_input_exception():
    projection = _projection()
    with pytest.raises(KeyError, match='intent'):
        projection._without_sources({})


def test_shared_delivery_reuses_the_same_receipt_functions():
    projection = _projection()
    shared = import_module('backend.memory_app.v2.shared_task_receipt_access')
    for name in ('_receipt', '_parts', '_has_ask_sources', 'has_receipt_sources',
            '_without_ask_sources', '_without_sources'):
        assert getattr(shared, name) is getattr(projection, name)
    assert shared.SharedReceiptDelivery.__module__ == shared.__name__
