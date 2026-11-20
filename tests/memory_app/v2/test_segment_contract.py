import pytest

from backend.memory_app import backup_archive, workspace_contracts
from backend.memory_app.v2 import material_origins, shared_projects


def test_segment_and_error_have_one_stable_owner():
    assert shared_projects.segment is workspace_contracts.segment
    assert backup_archive.segment is workspace_contracts.segment
    assert material_origins.segment is workspace_contracts.segment
    assert shared_projects.SharedProjectError is workspace_contracts.SharedProjectError


@pytest.mark.parametrize('value', ['a', 'Z9', 'A_0.-~', 'shared-alpha', 'a' * 128])
def test_segment_preserves_every_valid_identifier(value):
    for validate in (workspace_contracts.segment, shared_projects.segment,
                     backup_archive.segment, material_origins.segment):
        assert validate(value) is value


@pytest.mark.parametrize('value', [None, True, False, 0, 12, {}, [], b'alpha', '', '.', '..',
    'a' * 129, ' leading', 'trailing ', 'a/b', 'a\\b', 'a%2Fb', 'a?b', 'a#b', '甲', 'a\n', 'a\x00'])
def test_segment_preserves_strict_rejection_and_error_identity(value):
    for validate in (workspace_contracts.segment, shared_projects.segment,
                     backup_archive.segment, material_origins.segment):
        with pytest.raises(workspace_contracts.SharedProjectError) as caught:
            validate(value)
        assert type(caught.value) is shared_projects.SharedProjectError
        assert caught.value.args == ('shared_identity_invalid',)
        assert caught.value.status == 400
        assert caught.value.operation_id is None


def test_shared_error_preserves_status_operation_and_value_error_contract():
    error = shared_projects.SharedProjectError('shared_forbidden', status=403, operation_id='operation-1')
    assert isinstance(error, ValueError)
    assert error.args == ('shared_forbidden',)
    assert error.status == 403
    assert error.operation_id == 'operation-1'


def test_member_identifier_keeps_the_combined_length_boundary():
    assert shared_projects.member_id('a' * 63, 'b' * 63) == 'a' * 63 + '--' + 'b' * 63
    with pytest.raises(workspace_contracts.SharedProjectError, match='shared_identity_invalid'):
        shared_projects.member_id('a' * 64, 'b' * 63)


def lease_payload():
    return {'project_id': 'shared-alpha', 'actor_user_id': 'user-alpha', 'device_id': 'device-alpha',
        'device_revision': 1, 'project_revision': 1, 'member_revision': 0, 'account_revision': 1,
        'data_namespace': 'namespace-alpha', 'root_identity': [1, 2]}


def test_material_lease_accepts_the_actual_identifier_contract():
    lease = material_origins.SharedProjectLease.from_payload(lease_payload())
    assert lease.namespace == 'shared/shared-alpha/namespace-alpha'
    assert lease.root_identity == (1, 2)
    assert lease.payload() == lease_payload()


@pytest.mark.parametrize('field', ['project_id', 'actor_user_id', 'device_id', 'data_namespace'])
def test_material_lease_preserves_the_original_shared_error(field):
    payload = lease_payload()
    payload[field] = '../outside'
    with pytest.raises(shared_projects.SharedProjectError, match='shared_identity_invalid') as caught:
        material_origins.SharedProjectLease.from_payload(payload)
    assert type(caught.value) is workspace_contracts.SharedProjectError
    assert caught.value.status == 400
