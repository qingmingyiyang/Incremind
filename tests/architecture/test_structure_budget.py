from __future__ import annotations

import json

from tools import structure_audit as audit


def test_structure_stays_within_stage_k_budget():
    # 预算只允许下降：数字降了用 --lower-budget 写回，上调需要用户决定
    limits = json.loads(audit.budget_path().read_text(encoding="utf-8"))["limits"]
    result = audit.compare_budget(audit.measure_structure(), limits)

    assert not result["missing"], f"新增的度量需要写进 tools/structure_budget.json：{result['missing']}"
    assert not result["stale"], f"预算里有已经不存在的度量：{result['stale']}"
    assert not result["exceeded"], f"结构度量超过预算：{result['exceeded']}"


def test_tier_exception_budget_counts_only_the_two_capability_contracts(tmp_path):
    config = tmp_path / ".importlinter"
    config.write_text(
        "[importlinter:contract:core_must_not_import_experiments]\n"
        "ignore_imports =\n"
        "    app.first -> app.experimental\n"
        "    app.second -> app.experimental\n"
        "[importlinter:contract:support_must_not_import_experiments]\n"
        "ignore_imports =\n"
        "    app.support -> app.experimental\n"
        "[importlinter:contract:unrelated]\n"
        "ignore_imports =\n"
        "    app.other -> app.first\n",
        encoding="utf-8",
    )
    assert audit.count_tier_exceptions(config) == 3
    assert audit.lowered_limits({"tier_exceptions": 3}, {"tier_exceptions": 2}) == {"tier_exceptions": 2}
