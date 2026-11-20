from backend.memory_app.v2.policies import proxy_record
from backend.shared.secret_detection import REDACTED_SECRET


def test_recording_policy_keeps_the_redaction_protocol_marker():
    assert proxy_record.REDACTED_SECRET == REDACTED_SECRET
