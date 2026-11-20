from markdown_it import MarkdownIt
import pytest

from backend.memory_app.v2.policies import get
from backend.memory_app.v2.task_web_evidence import append_links, select, web_refs
from backend.recognition import RecognitionConflict
from core.ai_kernel.model_planner import _validate_decision


def test_only_the_selected_search_source_is_rendered_in_the_delivered_markdown():
    first = 'crp://session/task-a/product-task-web-source-v1-0'
    second = 'crp://session/task-a/product-task-web-source-v1-1'
    rows = get('search').results([
        {'url': 'https://example.org/unused', 'title': '甲', 'text': '没有采用的资料。'},
        {'url': 'https://example.org/used?q=汉字&view=raw', 'title': '乙', 'text': '采用的资料。'},
    ])
    binding = {'rows': {first: rows[0], second: rows[1]}}
    decision = _validate_decision({'type': 'complete', 'summary': '整理结论。', 'evidence_refs': [second]}, set())

    selection = select(binding, decision['evidence_refs'])
    delivered = append_links(decision['summary'], binding, selection)
    anchors = [node.attrGet('href') for token in MarkdownIt().parse(delivered)
               for node in token.children or () if node.type == 'link_open']

    assert selection == [second]
    assert anchors == ['https://example.org/used?q=%E6%B1%89%E5%AD%97&view=raw']
    assert '整理结论。' in delivered
    assert append_links(decision['summary'], binding, []) == decision['summary']


def test_search_ordinal_cannot_be_invented_duplicated_or_borrowed_from_another_task():
    allowed = 'crp://session/task-a/product-task-web-source-v1-0'
    binding = {'rows': {allowed: {'url': 'https://example.org/used'}}}
    foreign = 'crp://session/task-b/product-task-web-source-v1-0'
    unknown = 'crp://session/task-a/product-task-web-source-v1-2'

    for references in ([foreign], [unknown], [allowed, allowed]):
        with pytest.raises(RecognitionConflict, match='task_web_citation_unavailable'):
            select(binding, references)
    with pytest.raises(RecognitionConflict, match='task_web_citation_unavailable'):
        select(None, [allowed])
    assert web_refs(['https://example.org/used', 'crp://default/documents/doc-a']) == []
