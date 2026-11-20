from argparse import ArgumentParser

import pytest

from backend.memory_app.v2.agentic_rag import _local_search_rows, _memory_lookup
from backend.memory_app.v2.policies import get, override, parse_overrides
from backend.recognition import WorkScope
from core.search_and_recall.evidence_windows import EvidenceWindow, query_terms


def source(text, *, kind='source', layer='L0', conditions=(), **extra):
    return {'kind': kind, 'layer': layer, 'excerpt': text,
            'windows': (EvidenceWindow(0, len(text), text),) if text else (),
            'entry': {'conditions': conditions}, **extra}


def may_search(policy, question, rows, *, time_scope=None, detail=False):
    assess = getattr(policy, 'local_answer', None)
    return assess is None or not assess(question, rows, reference='2026-11-14T00:00:00Z',
        time_scope=time_scope, detail=detail, ladder=get('ladder', version='@15'), terms_for=query_terms)


@pytest.mark.parametrize(('question', 'rows', 'expect'), [
    ('API retry limit?', [source('API retry limit is three.')], False),
    ('API retry limit?', [source('API retry limit?')], True),
    ('API retry limit?', [source('API retry limit is three.', kind='search')], True),
    ('API retry limit?', [source('API retry limit is three.', persona=True)], True),
    ('API retry limit?', [source('API retry limit is three.', situation_pack=True)], True),
    ('API retry limit?', [source('API retry limit is three.', inspiration=True)], True),
    ('API retry limit?', [source('', title='API retry limit is three.')], True),
    ('API retry limit?', [source('API retry limit is three.', stale=True)], True),
    ('API retry limit?', [source('API retry limit is three.', kind='recognition', layer='L3', conditions=('test environment',))], True),
    ('API retry limit? Cache duration?', [source('API retry limit is three.')], True),
    ('API retry limit?', [source('API retry limit is three.', kind='recognition', layer='L3')], False),
    ('当前开放？', [source('当前开放。')], True),
    ('当前开放？', [source('当前开放。', conditions=('2026年',))], False),
    ('当前开放？', [source('当前开放。', conditions=('2025年',))], True),
    ('当前开放？', [source('当前开放。', conditions=('2027年',))], True),
    ('当前开放？', [source('当前开放。', conditions=('适用期：2026年十月到2027年三月',))], False),
    ('Current retry limit?', [source('Current retry limit is three.')], True),
])
def test_only_actual_in_scope_evidence_can_displace_web_search(question, rows, expect):
    assert may_search(get('search', version='@2'), question, rows) is expect
    assert may_search(get('search', version='@1'), question, rows) is True


def test_question_requiring_detail_needs_body_or_original():
    current = get('search', version='@2')
    row = source('API retry limit is three.', kind='recognition', layer='L3')
    assert may_search(current, 'API retry limit?', [row], detail=True)
    assert not may_search(current, 'API retry limit?', [source('API retry limit is three.')], detail=True)


def test_candidate_bound_to_requested_historical_time_suffices_when_its_end_has_passed():
    policy = get('search', version='@2')
    scope = {'mode': 'interval', 'start': '2025-01-01T00:00:00Z', 'end': '2026-01-01T00:00:00Z'}
    row = source('API retry limit is three.', kind='recognition', layer='L3', stale=True,
        validity={'valid_from': '2025-01-01T00:00:00Z', 'valid_until': '2026-01-01T00:00:00Z'}, time_scope=scope)
    assert not may_search(policy, 'API retry limit?', [row], time_scope=scope)
    assert may_search(policy, 'API retry limit?', [{**row, 'time_scope': {}}], time_scope=scope)


def test_wire_contract_is_unchanged_and_v2_does_not_require_time_words():
    from backend.memory_app.v2.policies.types import EnoughInput

    current, previous = get('search', version='@2'), get('search', version='@1')
    assert current.parameters() == previous.parameters()
    assert current.messages('API retry limit?') == previous.messages('API retry limit?')
    no_local = EnoughInput('', 0, False, ())
    assert current('API retry limit?', no_local, candidates=[])
    assert not previous('API retry limit?', no_local, candidates=[])


def test_new_ask_freezes_policy_and_replay_can_select_old_version():
    from backend.memory_app.v2.policies.pipelines import versions_for_turn

    assert versions_for_turn('project.answer')['search'] == '@2'
    with override(search='@1'):
        assert versions_for_turn('project.answer')['search'] == '@1'


def test_gate_uses_only_windows_frozen_for_this_round():
    local = {**source('API retry limit is three.'), 'id': 'observed', 'scope': WorkScope('local-user', 'home')}
    shorter = {**local, 'windows': (EvidenceWindow(0, 3, 'API'),)}
    plan = {'policy_versions': {'search': '@2', 'ladder': '@15', 'retrieve': '@9'}, 'chosen': [local],
            '_rag': {'task_text': 'API retry limit?', 'observed': [local]}}
    assert list(_local_search_rows(plan, [])) == []
    assert list(_local_search_rows(plan, [shorter])) == []
    assert next(_local_search_rows(plan, [local])) == [local]
    assert list(_local_search_rows({**plan, 'policy_versions': {'search': '@1'}}, [local])) == []


def test_historical_question_can_use_historically_valid_frozen_window():
    scope = {'mode': 'past', 'start': None, 'end': '2026-01-01T00:00:00Z', 'query': 'API retry limit?'}
    local = source('API retry limit is three.', kind='recognition', layer='L3', stale=True,
        id='historical', scope=WorkScope('local-user', 'home'), time_scope=scope,
        validity={'valid_from': '2025-01-01T00:00:00Z', 'valid_until': '2026-01-01T00:00:00Z'})
    plan = {'policy_versions': {'search': '@2', 'ladder': '@15', 'retrieve': '@9'}, 'chosen': [local],
            'time_scope': scope, '_rag': {'task_text': '当时 API retry limit?', 'observed': [local]}}
    assert next(_local_search_rows(plan, [local])) == [local]


def test_first_web_proposal_checks_original_question_locally_before_using_web():
    question = 'API retry limit?'
    plan = {'policy_versions': {'search': '@2'}, '_rag': {'steps': [], 'observed': []}}
    proposal = {'action': 'search', 'source': 'web', 'query': 'vendor latest retries', 'depth': 'original'}
    assert _memory_lookup(plan, proposal, question, web_available=True) == (question, 'original')
    assert _memory_lookup(plan, proposal, question, web_available=False) is None
    assert _memory_lookup({**plan, 'policy_versions': {'search': '@1'}}, proposal, question, web_available=True) is None

    # 有真实结果或已检索到空集合，都属于本轮确实执行过本地检查。
    plan['_rag']['steps'].append({'result': {'lookup_query': question, 'items': []}})
    assert _memory_lookup(plan, proposal, question, web_available=True) == (question, 'original')
    plan['_rag']['steps'].append({'result': {'lookup_query': question, 'items': [], 'local_layers_checked': True}})
    assert _memory_lookup(plan, proposal, question, web_available=True) is None
    memory = {**proposal, 'source': 'memory'}
    assert _memory_lookup(plan, memory, question, web_available=False) == (memory['query'], 'original')


def main():
    parser = ArgumentParser()
    parser.add_argument('--policy', action='append', default=[])
    args = parser.parse_args()
    rows = [source('API retry limit is three.')]
    question = 'API retry limit?'
    with override(**parse_overrides(args.policy)):
        policy = get('search')
        print({'observed_local': may_search(policy, question, rows), 'no_local': may_search(policy, question, [])})


if __name__ == '__main__':
    main()
