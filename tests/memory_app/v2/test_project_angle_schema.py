import pytest
from pydantic import ValidationError

from backend.memory_app.v2.project_angles import AngleProposal


def _proposal():
    return {
        "label": "适用条件",
        "focus": "保留方法的适用范围",
        "kind": "extract",
        "refines": "terms",
        "triggers": ["条件", "范围"],
    }


def test_project_angle_schema_keeps_the_five_fields_and_strict_input():
    value = _proposal()
    assert AngleProposal.model_validate(value).model_dump(mode="json") == value
    assert set(AngleProposal.model_json_schema()["properties"]) == set(value)
    with pytest.raises(ValidationError):
        AngleProposal.model_validate({**value, "extra": "不接受的字段"})


@pytest.mark.parametrize("change", [
    {"label": "时间与地点"},
    {"label": "自定义\n角度"},
    {"triggers": ["Method", "method"]},
    {"triggers": []},
    {"focus": "x" * 41},
])
def test_project_angle_schema_keeps_reserved_labels_and_limits(change):
    with pytest.raises(ValidationError):
        AngleProposal.model_validate({**_proposal(), **change})
