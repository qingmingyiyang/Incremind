from datetime import datetime
from decimal import Decimal

import pytest

from backend.shared.llm.model_capabilities import resolve_model_capabilities
from backend.shared.llm.model_prices import deepseek_tool_cost


def rates():
    return {'input_per_million': '2', 'output_per_million': '3', 'cache_read_per_million': '0.1'}


def calculate(usage, cache, price=None):
    from backend.shared.llm.model_prices import calculate_cost
    return calculate_cost(usage, cache, rates() if price is None else price)


def test_cache_reads_replace_full_input_price_without_double_counting():
    assert calculate({'input_tokens': 1000, 'output_tokens': 600},
        {'cache_read_input_tokens': 200, 'uncached_input_tokens': 800}) == Decimal('0.00342')


@pytest.mark.parametrize(('usage', 'cache', 'price'), [
    (None, None, rates()),
    ({'total_tokens': 1000}, None, rates()),
    ({'input_tokens': 1000}, {'cache_read_input_tokens': 0}, rates()),
    ({'input_tokens': 1000, 'output_tokens': 1}, None, rates()),
    ({'input_tokens': 1000, 'output_tokens': 1}, {'cache_read_input_tokens': 2000}, rates()),
    ({'input_tokens': 1000, 'output_tokens': 1}, {'cache_read_input_tokens': 200, 'uncached_input_tokens': 900}, rates()),
    ({'input_tokens': 1000, 'output_tokens': 1}, {'cache_read_input_tokens': 0, 'cache_write_input_tokens': 2}, rates()),
    ({'input_tokens': True, 'output_tokens': 1}, {'cache_read_input_tokens': 0}, rates()),
    ({'input_tokens': 1, 'output_tokens': 1, 'observed_only': True}, {'cache_read_input_tokens': 0}, rates()),
    ({'input_tokens': 1, 'output_tokens': 1, 'usage_status': 'partial'}, {'cache_read_input_tokens': 0}, rates()),
    ({'input_tokens': 1, 'output_tokens': 1, 'total_tokens': 3}, {'cache_read_input_tokens': 0}, rates()),
    ({'input_tokens': 0, 'output_tokens': 0}, [], rates()),
    ({'input_tokens': 1, 'output_tokens': 1}, {'cache_read_input_tokens': 0}, {'input_per_million': None}),
])
def test_unknown_partial_or_inconsistent_counters_and_prices_remain_unknown(usage, cache, price):
    assert calculate(usage, cache, price) is None


def test_reported_zero_is_zero_but_unknown_price_is_not_zero():
    assert calculate({'input_tokens': 0, 'output_tokens': 0}, None) == Decimal('0')
    assert calculate({'input_tokens': 0, 'output_tokens': 0}, None, {'input_per_million': None}) is None


@pytest.mark.parametrize(('at', 'expected'), [
    ('2026-10-08T08:59:59+08:00', '1'), ('2026-10-08T09:00:00+08:00', '2'),
    ('2026-10-08T12:00:00+08:00', '1'), ('2026-10-08T14:00:00+08:00', '2'),
    ('2026-10-08T18:00:00+08:00', '1'), ('2026-10-10T10:00:00+08:00', '1'),
    ('2026-10-05T10:00:00+08:00', '1'), ('2026-10-08T01:00:00Z', '2'),
])
def test_official_cny_rates_follow_beijing_hours_holidays_and_weekdays(at, expected):
    price = resolve_model_capabilities('openai', 'deepseek-flash', 'https://api.deepseek.com/v1').prices
    assert price.at(datetime.fromisoformat(at.replace('Z', '+00:00')))['input_per_million'] == expected


@pytest.mark.parametrize('model', ['deepseek-flash', 'deepseek-v4-flash', 'deepseek-v4-flash-vision-exp', 'deepseek-v4-pro'])
def test_only_current_documented_model_names_have_cny_declarations(model):
    price = resolve_model_capabilities('openai', model, 'https://api.deepseek.com').prices
    assert price.at(datetime.fromisoformat('2026-10-08T10:00:00+08:00'))['output_per_million'] == ('27' if model == 'deepseek-v4-pro' else '8')


@pytest.mark.parametrize(('model', 'url'), [
    ('deepseek-chat', 'https://api.deepseek.com'), ('deepseek-reasoner', 'https://api.deepseek.com'),
    ('deepseek-flash', 'https://proxy.invalid/v1'), ('deepseek-flash', 'https://api.deepseek.com.evil.invalid'),
    ('deepseek-flash', 'http://api.deepseek.com'), ('deepseek-flash', 'https://api.deepseek.com:8443'),
    ('deepseek-flash', 'https://api.deepseek.com/proxy'),
])
def test_proxy_unknown_and_old_names_do_not_borrow_official_rates(model, url):
    assert resolve_model_capabilities('openai', model, url).prices is None


@pytest.mark.parametrize('at', ['2026-09-01T10:00:00+08:00', '2027-01-08T10:00:00+08:00'])
def test_unverified_history_and_calendar_year_are_unknown(at):
    price = resolve_model_capabilities('openai', 'deepseek-flash', 'https://api.deepseek.com').prices
    assert price.at(datetime.fromisoformat(at)) is None


@pytest.mark.parametrize('value', ['-1', 'NaN', 'Infinity', True, {}, '1e20', '0.1234567'])
def test_manual_rates_are_bounded_finite_decimals(value):
    from backend.shared.llm.model_prices import validate_rates
    with pytest.raises(ValueError, match='model_price_invalid'):
        validate_rates({**rates(), 'input_per_million': value})


@pytest.mark.parametrize(('tool', 'quantity', 'expected'), [
    ('ocr', 6, '0.009'), ('ocr', 1000, '1.5'),
    ('asr', 120, '0.026'), ('asr', 3600, '0.78'),
    ('fetch', 3, '0.015'), ('fetch', 1000, '5'), ('fetch', 0, '0'),
])
def test_deepseek_tool_list_prices_use_the_actual_billing_units(tool, quantity, expected):
    assert deepseek_tool_cost(tool, quantity) == {'currency': 'CNY', 'amount': expected}


@pytest.mark.parametrize(('tool', 'quantity'), [('ocr', None), ('asr', True), ('fetch', -1), ('tts', 1)])
def test_unverified_tool_quantities_have_unknown_cost(tool, quantity):
    assert deepseek_tool_cost(tool, quantity) is None


def test_deepseek_receipts_use_durable_tool_units_without_counting_asr_twice(tmp_path):
    from backend.memory_app.rebuild_storage import build_rebuild_object_store
    from backend.memory_app.v2.receipt_history import ReceiptHistory
    from core.storage_provider import SQLiteStructuredRecordStore

    records = SQLiteStructuredRecordStore(tmp_path / 'records.sqlite3')
    store, _ = build_rebuild_object_store(tmp_path)
    at = '2026-11-14T08:00:00+00:00'
    for identifier, fields in (
        ('completed', {'status': 'completed', 'billed_seconds': 120}),
        ('uncertain', {'status': 'unknown', 'error_code': 'deepseek_asr_outcome_unknown'}),
        ('rejected', {'status': 'failed', 'error_code': 'deepseek_asr_bad_request'}),
    ):
        store.write('cloud_asr_dispatches', identifier, {'id': identifier, 'project_id': 'default',
            'source_id': 'source-workspace-run-example', 'provider': 'deepseek', 'model': 'deepseek-asr', 'created_at': at,
            'completed_at': at, **fields}, expected_revision=0)
    with records.begin() as tx:
        tx.put('workspace_items', 'original', {'project_id': 'default', 'remote_processing_receipts': [
            {'consented_at': at, 'run_id': 'workspace-run-example', 'asr': {'model': 'deepseek-asr'}},
            {'consented_at': at, 'run_id': 'workspace-run-retry', 'asr': {'model': 'deepseek-asr'}}]}, expected_revision=0)
        for identifier, status, error in (
            ('fetched', 'succeeded', None), ('missing', 'failed', 'link_fetch_failed'),
            ('uncertain-fetch', 'failed', 'deepseek_fetch_request_failed'),
        ):
            tx.put('v2_link_fetch_receipts', identifier, {'id': identifier, 'at': at, 'project_id': 'default',
                'provider': 'deepseek', 'method': 'fetch', 'count': 1, 'url': 'https://example.com/article',
                'status': status, 'error_code': error}, expected_revision=0)
        tx.commit()

    history = ReceiptHistory(records, tmp_path)
    rows = {row['origin']['record_id']: row for row in history.page(month='2026-11')['rows']}
    assert set(rows) == {'completed', 'rejected', 'uncertain', 'fetched', 'missing', 'uncertain-fetch'}
    assert rows['completed']['duration'] == 120
    assert rows['completed']['model_cost'] == {'currency': 'CNY', 'amount': '0.026'}
    assert rows['fetched']['model_cost'] == {'currency': 'CNY', 'amount': '0.005'}
    assert rows['rejected']['model_cost'] == rows['missing']['model_cost'] == {'currency': 'CNY', 'amount': '0'}
    assert rows['uncertain']['model_cost'] is rows['uncertain-fetch']['model_cost'] is None
    assert history.summary(month='2026-11')['cost'] == {'state': 'partial', 'known_count': 4, 'unknown_count': 2,
        'amounts': [{'currency': 'CNY', 'amount': '0.031'}]}


def test_ocr_cost_binds_to_the_single_successful_wire_and_leaves_other_attempts_unknown(tmp_path):
    from backend.memory_app.v2.receipt_history import _ocr_page_counts, _price_ocr_call, cost_totals, wire_costs
    from core.ai_kernel.sqlite_store import SQLiteAITurnStore

    store = SQLiteAITurnStore(tmp_path / 'ai-turns.sqlite3')
    for identity, url in (('ocr-real', 'https://api.deepseek.com/v1'), ('other', 'https://example.com/v1')):
        store.claim_turn({'turn_id': identity, 'session_id': identity, 'operation_id': identity,
                          'idempotency_key': identity, 'input': {'refs': []}})
        store.get_or_create_immutable_payload(identity, 'memory-model-route-v1', {'purpose': 'vision',
            'base_url': url, 'model': 'deepseek-flash', 'revision': 2, 'allow_remote': True})
        store.get_or_create_immutable_payload(identity, 'memory-generation-output-v1', {'metadata': {
            'model': 'deepseek-flash', 'configuration_revision': 2, 'usage': {'page_count': 6}}})

    assert _ocr_page_counts(tmp_path, ['ocr-real', 'other', 'absent']) == {'ocr-real': 6}
    calls = [{'wire_attempts': [{'status': 'consumer_cancelled', 'cost': None},
                                {'status': 'succeeded', 'cost': None}]}]
    assert _price_ocr_call(calls, 6) == 6
    assert calls[0]['cost'] is None
    assert cost_totals(wire_costs(calls)) == {'state': 'partial', 'known_count': 1, 'unknown_count': 1,
        'amounts': [{'currency': 'CNY', 'amount': '0.009'}]}
