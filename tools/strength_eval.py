import argparse
from dataclasses import asdict
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path

# 策略登记表的既有间接导入可能读取价格表，离线入口明确使用本地内置表。
os.environ['LITELLM_LOCAL_MODEL_COST_MAP'] = 'True'

from backend.memory_app.v2.policies import get, override, parse_overrides
from backend.memory_app.v2.policies.types import StrengthInput


def compare_strength(cases, selections):
    if not isinstance(cases, list) or len(selections) != 2:
        raise ValueError('strength_comparison_requires_two_policies')
    choices = [parse_overrides([selection]) for selection in selections]
    if any(set(choice) != {'strength'} for choice in choices):
        raise ValueError('strength_comparison_requires_strength')
    rows = []
    for case in cases:
        if not isinstance(case, dict) or set(case) != {'count', 'agent_count', 'project_id', 'score', 'days'}:
            raise ValueError('invalid_strength_case')
        now = datetime(2026, 11, 18, tzinfo=timezone.utc)
        request = StrengthInput(case['count'], case['project_id'], case['score'],
            now - timedelta(days=case['days']), now, agent_count=case['agent_count'])
        outputs = []
        for choice in choices:
            with override(**choice):
                outputs.append(asdict(get('strength')(request)))
        if case['agent_count'] == 0 and outputs[0] != outputs[1]:
            raise ValueError('strength_zero_event_regression')
        rows.append({'input': case, 'old': outputs[0], 'candidate': outputs[1], 'equal': outputs[0] == outputs[1]})
    return {'policies': selections, 'cases': rows,
        'zero_event_cases': sum(row['input']['agent_count'] == 0 for row in rows),
        'external_event_cases': sum(row['input']['agent_count'] > 0 for row in rows)}


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('--strength-cases', required=True, type=Path)
    parser.add_argument('--policy', action='append', default=[])
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args(argv)
    result = compare_strength(json.loads(args.strength_cases.read_text(encoding='utf-8')), args.policy)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open('x', encoding='utf-8', newline='\n') as stream:
        stream.write(json.dumps(result, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps({'cases': len(result['cases']), 'zero_event_cases': result['zero_event_cases'],
        'external_event_cases': result['external_event_cases']}))
