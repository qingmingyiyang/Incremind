from datetime import datetime, timedelta, timezone

import pytest


def at(value):
    return datetime.fromisoformat(value)


def test_five_natural_weeks_cross_year_and_exact_boundaries():
    from backend.memory_app.v2.weekly.metrics import derive_weeks
    reference = at('2027-01-04T00:00:00+08:00')
    start = reference
    result = derive_weeks(reference, inputs=[start, start - timedelta(microseconds=1)],
        confirmed=[start - timedelta(days=7), start - timedelta(days=28), start - timedelta(days=35)], usage_enabled=True)
    assert [item['week_start'][:10] for item in result] == ['2027-01-04', '2026-12-28', '2026-12-21', '2026-12-14', '2026-12-07']
    assert [item['metrics']['inputs'] for item in result] == [1, 1, 0, 0, 0]
    assert [item['metrics']['confirmed'] for item in result] == [0, 1, 0, 0, 1]
    assert all(item['metrics']['used_methods'] == 0 and item['metrics']['median_days_to_first_use'] is None for item in result)


def test_first_use_is_global_and_targets_and_revisions_do_not_duplicate_skills():
    from backend.memory_app.v2.weekly.metrics import derive_weeks
    reference = at('2026-11-19T12:00:00+08:00')
    old = at('2026-11-15T20:00:00+08:00')
    first = at('2026-11-17T12:00:00+08:00')
    uses = [('already-used', old, old - timedelta(days=2)), ('already-used', first, first - timedelta(days=1)),
        ('new-one', first, first - timedelta(days=.5)), ('new-one', first + timedelta(hours=2), first - timedelta(days=.5)),
        ('new-two', first, first - timedelta(days=1.5))]
    result = derive_weeks(reference, uses=uses, usage_enabled=True)
    assert result[0]['metrics']['used_methods'] == 3
    assert result[0]['metrics']['median_days_to_first_use'] == 1
    assert result[1]['metrics']['used_methods'] == 1
    assert result[1]['metrics']['median_days_to_first_use'] == 2


def test_first_instant_keeps_all_target_source_origins_and_unknown_history():
    from backend.memory_app.v2.weekly.metrics import derive_weeks
    now = at('2026-11-19T00:00:00+00:00')
    uses = [('same-export', now, now - timedelta(days=1)), ('same-export', now, now - timedelta(days=3))]
    value = derive_weeks(now, uses=uses, usage_enabled=True)[0]['metrics']
    assert value['used_methods'] == 1 and value['median_days_to_first_use'] == 3
    unknown = derive_weeks(now, uses=[*uses, ('same-export', now, None)], usage_enabled=True)[0]['metrics']
    assert unknown['used_methods'] == 1 and unknown['median_days_to_first_use'] is None


@pytest.mark.parametrize('enabled,complete', [(False, True), (True, False)])
def test_disabled_or_unknown_usage_keeps_inputs_and_confirmations(enabled, complete):
    from backend.memory_app.v2.weekly.metrics import derive_weeks
    now = at('2026-11-19T00:00:00+00:00')
    value = derive_weeks(now, inputs=[now], confirmed=[now], usage_enabled=enabled, usage_complete=complete)[0]['metrics']
    assert value == {'inputs': 1, 'confirmed': 1, 'used_methods': None, 'median_days_to_first_use': None}


def test_unknown_dates_and_missing_history_do_not_become_zero_or_a_guessed_median():
    from backend.memory_app.v2.weekly.metrics import derive_weeks
    now = at('2026-11-19T00:00:00+00:00')
    value = derive_weeks(now, inputs=[None], confirmed=[None], uses=[
        ('known', now, now - timedelta(days=1)), ('unknown-source', now, None)], usage_enabled=True)[0]['metrics']
    assert value == {'inputs': None, 'confirmed': None, 'used_methods': 2, 'median_days_to_first_use': None}


def test_import_has_no_delay_sample_while_missing_recognition_history_stays_unknown():
    from backend.memory_app.v2.weekly.metrics import derive_weeks
    now = at('2026-11-19T00:00:00+00:00')
    uses = [('known', now, now - timedelta(days=1)), ('direct-import', now, None)]
    value = derive_weeks(now, uses=uses, imported_skills={'direct-import'}, usage_enabled=True)[0]['metrics']
    assert value['used_methods'] == 2 and value['median_days_to_first_use'] == 1
    broken = derive_weeks(now, uses=[*uses, ('unknown-source', now, None)],
        imported_skills={'direct-import'}, usage_enabled=True)[0]['metrics']
    assert broken['used_methods'] == 3 and broken['median_days_to_first_use'] is None


def test_future_facts_are_excluded_and_negative_delay_remains_unknown():
    from backend.memory_app.v2.weekly.metrics import derive_weeks
    now = at('2026-11-19T00:00:00+00:00')
    value = derive_weeks(now, inputs=[now + timedelta(hours=1)], confirmed=[now + timedelta(hours=1)],
        uses=[('later', now + timedelta(hours=1), now), ('invalid-order', now, now + timedelta(days=1))],
        usage_enabled=True)[0]['metrics']
    assert value == {'inputs': 0, 'confirmed': 0, 'used_methods': 1, 'median_days_to_first_use': None}


def test_naive_reference_is_rejected():
    from backend.memory_app.v2.weekly.metrics import derive_weeks
    with pytest.raises(ValueError, match='weekly_reference_requires_timezone'):
        derive_weeks(datetime(2026, 11, 19))
