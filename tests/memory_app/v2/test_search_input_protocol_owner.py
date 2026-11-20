from copy import deepcopy

import pytest


def _input(producer):
    common = {'schema_version': 1, 'producer': producer, 'parent_turn_id': 'parent', 'question': '查询'}
    if producer == 'question':
        return {**common, 'key': 'parent', 'manifest_ref': 'sample-manifest'}
    if producer == 'task':
        return {**common, 'key': 'parent:task-search', 'manifest_ref': 'sample-manifest',
            'model_request_id': 'sample-model-request', 'step_id': 'sample-step'}
    return {**common, 'round': 1, 'key': 'parent:rag:1', 'input_ref': 'sample-input',
        'binding_ref': 'sample-binding', 'result_ref': 'sample-result',
        'model_request_id': 'sample-model-request', 'receipt_ref': 'sample-receipt'}


def test_protocol_has_core_owner_and_keeps_legacy_function_identity():
    from backend.memory_app.v2 import task_search_admission as owner
    from backend.memory_app.v2 import shared_search_input as legacy

    assert legacy.validate_search_input_value is owner.validate_search_input_value
    assert legacy.validate_search_input_shape is owner.validate_search_input_shape
    assert owner.validate_search_input_shape.__module__ == owner.__name__
    assert legacy.TASK_FIELDS is owner.FIELDS
    assert legacy._FIELDS is owner._FIELDS
    assert legacy._QUESTION_FIELDS is owner._QUESTION_FIELDS


@pytest.mark.parametrize('producer', ['question', 'task', 'rag-decision'])
def test_real_search_input_shapes_keep_parent_identity_and_leave_payload_unchanged(producer):
    from backend.memory_app.v2.task_search_admission import validate_search_input_shape, validate_search_input_value

    value = _input(producer)
    before = deepcopy(value)
    request = {'turn_id': 'search-child', 'desired_outcome': 'web.search', 'input': {'text': '查询'}}
    assert validate_search_input_value(value) is None
    assert validate_search_input_shape(request, value) is None
    assert value == before


@pytest.mark.parametrize('change', ['extra', 'boolean-version', 'self-parent', 'different-question'])
def test_invalid_protocol_shapes_preserve_recognition_conflict(change):
    from backend.recognition import RecognitionConflict
    from backend.memory_app.v2.task_search_admission import validate_search_input_shape

    value = _input('question')
    request = {'turn_id': 'search-child', 'desired_outcome': 'web.search', 'input': {'text': '查询'}}
    if change == 'extra':
        value['unknown'] = 'field'
    elif change == 'boolean-version':
        value['schema_version'] = True
    elif change == 'self-parent':
        request['turn_id'] = value['parent_turn_id']
    else:
        request['input']['text'] = '另一查询'
    with pytest.raises(RecognitionConflict, match='^shared_search_input_changed$'):
        validate_search_input_shape(request, value)
