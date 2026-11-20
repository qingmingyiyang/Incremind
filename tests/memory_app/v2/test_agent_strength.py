from datetime import datetime, timedelta, timezone

import pytest

from backend.memory_app.v2.policies import get, override
from backend.memory_app.v2.policies.types import StrengthInput
from backend.shared.memory_sidecars import decayed_score, half_life_days


@pytest.mark.parametrize('count', [0, 1, 5, 30])
@pytest.mark.parametrize('project', ['alpha', 'me'])
@pytest.mark.parametrize('score', [None, 0, 1, 2])
@pytest.mark.parametrize('days', [0, 30, 90, 365, -30])
def test_zero_external_use_matches_frozen_strength_v1_exactly(count, project, score, days):
    now = datetime(2026, 11, 18, tzinfo=timezone.utc)
    request = StrengthInput(count, project, score, now - timedelta(days=days), now)
    assert get('strength', version='@2')(request) == get('strength', version='@1')(request)


@pytest.mark.parametrize('agent_count', [1, 5, 30])
def test_candidate_counts_each_real_use_once(agent_count):
    now = datetime(2026, 11, 18, tzinfo=timezone.utc)
    request = StrengthInput(5, 'alpha', 1.0, now - timedelta(days=90), now, agent_count=agent_count)
    actual = get('strength', version='@2')(request)
    expected = get('strength', version='@1')(StrengthInput(5 + agent_count, 'alpha', 1.0,
        now - timedelta(days=90), now))
    assert actual == expected
    assert actual.half_life_days > get('strength', version='@1')(request).half_life_days
    with override(strength='@2'):
        assert decayed_score({'count': 5 + agent_count, 'agent_count': agent_count,
            'project_id': 'alpha', 'score': 1.0, 'updated_at': (now - timedelta(days=90)).isoformat()}, now) == actual.score


@pytest.mark.parametrize('invalid_time', ['invalid', '', None])
def test_legacy_invalid_time_wrapper_is_unchanged_without_external_events(invalid_time):
    now = datetime(2026, 11, 18, tzinfo=timezone.utc)
    payload = {'count': 5, 'project_id': 'me', 'score': 2.0, 'updated_at': invalid_time}
    with override(strength='@1'):
        old = (decayed_score(payload, now), half_life_days(5, 'me'))
    with override(strength='@2'):
        assert (decayed_score(payload, now), half_life_days(5, 'me')) == old
