from backend.memory_app.v2.policies import get, override, version


def test_strength_active_version_is_the_verified_external_usage_candidate():
    assert version('strength') == '@2'
    assert get('strength') is get('strength', version='@2')
    with override(strength='@1'):
        assert get('strength') is get('strength', version='@1')
