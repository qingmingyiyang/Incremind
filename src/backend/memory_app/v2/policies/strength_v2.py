from dataclasses import replace

from .strength import v1
from .types import StrengthInput, StrengthOutput


def v2(request: StrengthInput) -> StrengthOutput:
    if type(request.agent_count) is not int or request.agent_count < 0:
        raise ValueError('invalid_agent_use_count')
    return v1(replace(request, count=request.count + request.agent_count))
