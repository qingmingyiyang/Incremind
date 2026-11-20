import json

import pytest
from fastapi import HTTPException

from backend.memory_app import workspace_links
from backend.memory_app.v2 import policies
from backend.memory_app.v2.receipt_history import ReceiptHistory
from backend.memory_app.workspace_contracts import _MAX_TEXT
from backend.shared.llm.deepseek_tools import (
    DeepSeekFetchError, classify_fetch_error, generation_deepseek_secret_ref, parse_fetch_response,
)
from core.storage_provider import SQLiteStructuredRecordStore

# 官方 Fetch 文档的响应与错误原文。
OFFICIAL_RESPONSE = '{"title": "Example article", "content": "# Example article\\n\\nArticle content."}'
OFFICIAL_ERROR = ('{"error": {"message": "\'count\' must be between 1 and 50", '
                  '"type": "invalid_request_error", "param": null, "code": "invalid_request_error"}}')
POLICY = policies.get('link_fetch')()
OPEN = dict(personal_deepseek_key=True, generation_egress_open=True, private_project=False, private_source=False)


def test_policy_v1_has_the_two_registered_items():
    assert policies.version('link_fetch') == '@1'
    assert POLICY == {'remote_fallback': True,
        'fallback_on': ('link_fetch_failed', 'link_redirect_disallowed', 'unsupported_link_type')}


@pytest.mark.parametrize('case,expected', [
    # 策略维度
    (dict(policy={**POLICY, 'remote_fallback': False}), False),
    (dict(policy={**POLICY, 'fallback_on': ('link_fetch_failed',)}, error_code='unsupported_link_type'), False),
    # 错误码维度
    (dict(error_code='link_fetch_failed'), True),
    (dict(error_code='link_redirect_disallowed'), True),
    (dict(error_code='unsupported_link_type'), True),
    (dict(error_code='invalid_url'), False),
    (dict(error_code='url_address_blocked'), False),
    (dict(error_code='link_too_large'), False),
    # 外发开关维度
    (dict(generation_egress_open=False), False),
    # 私密维度
    (dict(private_project=True), False),
    (dict(private_source=True), False),
    (dict(private_project=True, private_source=True), False),
    # 连接维度
    (dict(personal_deepseek_key=False), False),
])
def test_remote_fetch_decision_across_five_dimensions(case, expected):
    arguments = {'policy': POLICY, 'error_code': 'link_fetch_failed', **OPEN, **case}
    code = arguments.pop('error_code')
    assert workspace_links.remote_fetch_allowed(code, **arguments) is expected


def test_remote_fetch_decision_rejects_non_boolean_facts():
    with pytest.raises(ValueError, match='link_fetch_decision_input_invalid'):
        workspace_links.remote_fetch_allowed('link_fetch_failed', policy=POLICY, **{**OPEN, 'private_project': None})


def test_fetch_response_from_official_text():
    result = parse_fetch_response(OFFICIAL_RESPONSE)
    assert result.title == 'Example article'
    assert result.content == '# Example article\n\nArticle content.'
    # 官方：title 缺失时为空字符串。
    assert parse_fetch_response('{"content": "正文"}').title == ''


@pytest.mark.parametrize('body', ['', 'not json', '[]', '{"title": "t"}', '{"content": 3}',
                                  '{"content": "x", "title": 3}'])
def test_fetch_response_shape_errors_are_fixed_codes(body):
    with pytest.raises(DeepSeekFetchError) as error:
        parse_fetch_response(body)
    assert error.value.code == 'deepseek_fetch_response_invalid' and error.value.retryable is False


def test_fetch_response_without_body_text_is_a_failed_fetch():
    with pytest.raises(DeepSeekFetchError) as error:
        parse_fetch_response('{"title": "t", "content": " \\n"}')
    assert error.value.code == 'link_fetch_failed'


@pytest.mark.parametrize('status,code,retryable', [
    (400, 'deepseek_fetch_bad_request', False), (401, 'deepseek_fetch_unauthorized', False),
    (402, 'deepseek_fetch_insufficient_balance', False),
    (403, 'link_fetch_failed', False), (404, 'link_fetch_failed', False),
    (408, 'deepseek_fetch_timeout', True), (413, 'deepseek_fetch_request_too_large', False),
    (429, 'deepseek_fetch_rate_limited', True), (500, 'deepseek_fetch_server_error', True),
    (504, 'deepseek_fetch_server_error', True), (418, 'deepseek_fetch_request_failed', False),
])
def test_fetch_errors_follow_the_official_status_table(status, code, retryable):
    assert classify_fetch_error(status) == (code, retryable)
    # 官方错误体只用于识别格式，错误码不含服务文案。
    assert 'count' not in json.dumps(classify_fetch_error(status))
    assert json.loads(OFFICIAL_ERROR)['error']['code'] == 'invalid_request_error'


def test_remote_markdown_uses_the_source_text_limit():
    text, title = workspace_links.remote_link_text('# 标题\n\n' + '字' * (_MAX_TEXT + 500), '  文章标题  ')
    assert len(text) == _MAX_TEXT and title == '文章标题'
    assert workspace_links.remote_link_text('正文', '')[1] is None
    assert workspace_links.remote_link_text('正文', 'x' * 300)[1] == 'x' * 200
    with pytest.raises(HTTPException) as error:
        workspace_links.remote_link_text('   ', 't')
    assert error.value.detail == 'invalid_source_text'


@pytest.mark.parametrize('payload,expected', [
    ({'provider': 'openai', 'base_url': 'https://api.deepseek.com', 'secret_ref': 'ref-1'}, 'ref-1'),
    ({'provider': 'openai', 'base_url': 'https://api.deepseek.com/v1', 'secret_ref': 'ref-2'}, 'ref-2'),
    ({'provider': 'openai', 'base_url': 'https://api.example.com/v1', 'secret_ref': 'ref-3'}, None),
    ({'provider': 'openai', 'base_url': 'https://api.deepseek.com'}, None),
    ({'provider': 'openai', 'base_url': 'https://api.deepseek.com', 'secret_ref': ''}, None),
    ({'provider': 'anthropic', 'base_url': 'https://api.deepseek.com', 'secret_ref': 'ref-4'}, None),
])
def test_generation_deepseek_secret_ref(payload, expected):
    assert generation_deepseek_secret_ref(payload) == expected


def test_fetch_receipt_names_the_address_and_the_proxy(tmp_path):
    records = SQLiteStructuredRecordStore(tmp_path / 'records.sqlite3')
    url = 'https://example.com/article?id=1'
    with records.begin() as tx:
        tx.put('v2_link_fetch_receipts', 'link-fetch-one', {'id': 'link-fetch-one', 'at': '2026-11-14T08:00:00+00:00',
            'project_id': 'default', 'url': url, 'provider': 'deepseek', 'method': 'fetch', 'count': 1,
            'status': 'succeeded', 'error_code': None}, expected_revision=0)
        tx.commit()
    history = ReceiptHistory(records, tmp_path)
    page = history.page(month=None)
    row = next(row for row in page['rows'] if row['origin']['kind'] == 'link_fetch')
    assert row['purpose'] == '代抓链接' and row['purpose_id'] == 'fetch'
    assert row['model'] == 'DeepSeek 代抓' and row['items'] == 1
    detail = history.detail(row['id'])
    assert detail['materials'] == [{'type': 'link', 'id': url, 'revision': None, 'project_id': 'default',
        'availability': 'available', 'reason': None, 'title': url, 'current_private': False}]
    assert detail['excluded'] == [] and detail['status'] == 'recorded'
    # 模型记录范围只列有模型调用的回执。
    assert history.detail(row['id'], scope='models') is None
