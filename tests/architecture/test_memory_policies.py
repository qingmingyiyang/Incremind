"""Pure policy implementations cannot reach product infrastructure."""
import ast
import sys

from tests.architecture.test_model_calls_through_kernel import ROOT, BOUNDARY_EVIDENCE, verified_boundaries


def test_explicit_policy_pins_are_declared_for_their_callers():
    from backend.memory_app.v2 import policies

    pins = policies.PINNED_VERSIONS
    declared = set()
    for key, entry in pins.items():
        assert entry['reason'].strip(), key
        policies.get(entry['interface'], version=entry['version'])
        for module in entry['modules']:
            assert (ROOT / 'src' / (module.replace('.', '/') + '.py')).is_file(), module
            declared.add((module, key))
    used, violations = set(), []
    for path in (ROOT / 'src/backend').rglob('*.py'):
        if 'policies' in path.parts:
            continue
        tree = ast.parse(path.read_text(encoding='utf-8-sig'))
        aliases = {item.asname or item.name for node in ast.walk(tree)
            if isinstance(node, ast.ImportFrom) and (node.module or '').endswith('policies')
            for item in node.names if item.name == 'get'}
        module = '.'.join(path.relative_to(ROOT / 'src').with_suffix('').parts)
        for value in ast.walk(tree):
            if (isinstance(value, ast.Subscript) and isinstance(value.value, ast.Name)
                    and value.value.id == 'PINNED_VERSIONS'):
                key = ast.literal_eval(value.slice)
                assert (module, key) in declared, (module, key)
                used.add((module, key))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Name) or node.func.id not in aliases:
                continue
            selected = next((item.value for item in node.keywords if item.arg == 'version'), None)
            if selected is None:
                continue
            choices = (selected.body, selected.orelse) if isinstance(selected, ast.IfExp) else (selected,)
            if any(isinstance(value, ast.Constant) and isinstance(value.value, str)
                    and value.value.lstrip('@').isdigit() for value in choices):
                violations.append((module, node.lineno, ast.unparse(selected)))
            for value in ast.walk(selected):
                if (isinstance(value, ast.Subscript) and isinstance(value.value, ast.Name)
                        and value.value.id == 'PINNED_VERSIONS'):
                    key = ast.literal_eval(value.slice)
                    assert (module, key) in declared, (module, key)
                    assert ast.literal_eval(node.args[0]) == pins[key]['interface'], (module, key)
    assert violations == []
    assert used == declared


def test_each_registered_policy_declares_active_or_explicit_only_selection():
    from backend.memory_app.v2 import policies

    assert set(policies.ACTIVE).isdisjoint(policies.EXPLICIT_ONLY)
    assert set(policies._REGISTRY) == set(policies.ACTIVE) | policies.EXPLICIT_ONLY
    for interface in policies.ACTIVE:
        policies.get(interface)
    for interface in policies.EXPLICIT_ONLY:
        for selected in policies._REGISTRY[interface]:
            policies.get(interface, version=selected)


def test_policy_modules_import_only_their_own_package_or_standard_library():
    directory = ROOT / 'src/backend/memory_app/v2/policies'
    forbidden = []
    for path in directory.glob('*.py'):
        tree = ast.parse(path.read_text(encoding='utf-8-sig'))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                if node.level == 1:
                    continue
                modules = [node.module or '']
            elif isinstance(node, ast.Import):
                modules = [alias.name for alias in node.names]
            else:
                continue
            forbidden.extend((path.name, module) for module in modules
                if module.split('.')[0] not in sys.stdlib_module_names)
    assert forbidden == []


def test_product_runtime_evidence_requires_real_core_inheritance_and_forwarding():
    runtime_path = 'backend/memory_app/kernel/policy_runtime.py'
    affected = {key for key, evidence in BOUNDARY_EVIDENCE.items()
        if any(path == runtime_path for path, _ in evidence)}
    assert affected
    original = (ROOT / 'src' / runtime_path).read_text(encoding='utf-8-sig')
    for before, after in [
        ('from core.ai_kernel import SynchronousAIRuntime', 'from elsewhere import SynchronousAIRuntime'),
        ('class ProductPolicyRuntime(SynchronousAIRuntime)', 'class ProductPolicyRuntime(object)'),
        ('super().run_accepted_turn', 'unrelated_run'),
    ]:
        def source(path):
            return original.replace(before, after) if path == runtime_path else (ROOT / 'src' / path).read_text(encoding='utf-8-sig')
        verified = verified_boundaries(source)
        assert affected.isdisjoint(verified)
