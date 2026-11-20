import pytest
import yaml

from backend.memory_app.v2.policies import get


@pytest.mark.parametrize('target', ['codex', 'claude'])
def test_portable_skill_render_uses_confirmed_facts_and_safe_frontmatter(target):
    source = {'id': '8A:B_C-01234567', 'revision': 3, 'text': '先核实约束，再组织交付。',
        'conditions': ['准备交付: 核查来源', '含换行\n条件'], 'confirmed_at': '2026-11-18T00:00:00+00:00',
        'materials': [{'title': '含冒号: 的材料', 'received_at': '2026-11-17T00:00:00+00:00'}]}
    result = get('skill_render')(sources=[source], target=target, revision=2)
    assert result == get('skill_render')(sources=[source], target=target, revision=2)
    assert result['name'] == 'incremind-8abc0123'
    header = yaml.safe_load(result['content'].split('---', 2)[1])
    assert set(header) == {'name', 'description'}
    assert header['name'] == result['name'] and len(header['name']) <= 64
    assert 0 < len(header['description']) <= 200
    assert '\n' not in header['description']
    assert all(value in result['content'] for value in [source['text'], '含冒号: 的材料',
        '2026-11-17', '2026-11-18'])
    assert result['content'].endswith('<!-- managed-by: incremind; revision: 2 -->\n')


def test_render_retains_explicitly_reviewed_draft_name_and_text():
    source = {'id': 'recognition-123', 'revision': 1, 'text': '来源正文', 'conditions': ['条件'],
        'confirmed_at': '2026-11-18', 'materials': []}
    document = {'name': 'reviewed-method', 'description': '原草稿描述', 'trigger': '审阅过的触发条件',
        'steps': [{'text': '审阅过的步骤', 'sources': [1]}], 'validation': ['审阅过的核验条件']}
    result = get('skill_render')(sources=[source], target='codex', revision=1, document=document)
    assert result['name'] == document['name']
    assert all(value in result['content'] for value in ['来源正文', '审阅过的步骤', '审阅过的核验条件'])


def test_render_description_respects_two_hundred_character_budget():
    source = {'id': 'A12345678', 'revision': 1, 'text': '正文', 'conditions': ['条' * 300],
        'confirmed_at': '2026-11-18', 'materials': []}
    result = get('skill_render')(sources=[source], target='claude', revision=1)
    assert len(yaml.safe_load(result['content'].split('---', 2)[1])['description']) == 200
