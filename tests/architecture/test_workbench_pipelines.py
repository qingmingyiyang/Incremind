import ast
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
V2 = ROOT / 'src/backend/memory_app/v2'


def _module(name):
    return ast.parse((V2 / name).read_text(encoding='utf-8'))


def test_remember_pipeline_owns_background_processing():
    owner = next((node for node in _module('auto_confirm.py').body
        if isinstance(node, ast.ClassDef) and node.name == 'RememberPipeline'), None)
    assert owner is not None
    assert {'related', 'process_locked', 'process', 'start'} <= {
        node.name for node in owner.body if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))}
    installer = next(node for node in _module('workbench.py').body
        if isinstance(node, ast.FunctionDef) and node.name == 'install_workbench_routes')
    assert not {'related', 'process_locked', 'process', 'start'} & {
        node.name for node in installer.body if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))}


def test_remember_pipeline_dependencies_are_readonly():
    owner = next((node for node in _module('auto_confirm.py').body
        if isinstance(node, ast.ClassDef) and node.name == 'RememberPipeline'), None)
    assert owner is not None
    assert any(isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == 'dataclass'
        and any(argument.arg == 'frozen' and isinstance(argument.value, ast.Constant)
            and argument.value.value is True for argument in node.keywords)
        for node in owner.decorator_list)


def test_workbench_route_methods_and_paths_are_preserved():
    installer = next(node for node in _module('workbench.py').body
        if isinstance(node, ast.FunctionDef) and node.name == 'install_workbench_routes')
    routes = []
    for function in installer.body:
        for decorator in getattr(function, 'decorator_list', []):
            if (isinstance(decorator, ast.Call) and isinstance(decorator.func, ast.Attribute)
                    and isinstance(decorator.func.value, ast.Name) and decorator.func.value.id == 'router'):
                routes.append((decorator.func.attr.upper(), decorator.args[0].value))
    assert routes == [
        ('POST', '/files'), ('GET', '/items/{item_id}/images'), ('GET', '/items/{item_id}/images/{ordinal}'),
        ('POST', '/turns'), ('POST', '/turns/{turn_id}/stop'), ('POST', '/turns/{turn_id}/save-outcome'),
        ('POST', '/turns/{turn_id}/lexicon-action'), ('POST', '/turns/{turn_id}/continue'),
        ('GET', '/threads'), ('GET', '/turns/{turn_id}/stream'), ('GET', '/threads/{thread_id}'),
        ('GET', '/turns/{turn_id}/division'), ('PATCH', '/turns/{turn_id}/division'),
        ('DELETE', '/turns/{turn_id}/division'), ('POST', '/turns/{turn_id}/redo'),
        ('GET', '/remember-commands/{key}'), ('POST', '/turns/{turn_id}/retry'),
    ]


def test_do_pipeline_owns_research_and_redo():
    owner = next((node for node in _module('do.py').body
        if isinstance(node, ast.ClassDef) and node.name == 'DoPipeline'), None)
    assert owner is not None
    moved = {'observe_task', 'task_service', 'complete_route_example', 'research_process',
        'research_process_measured', 'start_research', 'execute_redo'}
    assert moved <= {node.name for node in owner.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))}
    installer = next(node for node in _module('workbench.py').body
        if isinstance(node, ast.FunctionDef) and node.name == 'install_workbench_routes')
    assert not moved & {node.name for node in installer.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))}
    assert any(isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == 'dataclass'
        and any(argument.arg == 'frozen' and isinstance(argument.value, ast.Constant)
            and argument.value.value is True for argument in node.keywords)
        for node in owner.decorator_list)


def test_read_models_own_turn_projection_and_stream_delivery():
    owner = next((node for node in _module('workbench_stream.py').body
        if isinstance(node, ast.ClassDef) and node.name == 'WorkbenchReadModels'), None)
    assert owner is not None
    moved = {'view_unscoped', 'view', 'stream_scope_for_turn', 'uncommitted_answer_visible',
        'shared_answer_delivery_visible', 'stream_answer_part', 'public_task_stream'}
    assert moved <= {node.name for node in owner.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))}
    installer = next(node for node in _module('workbench.py').body
        if isinstance(node, ast.FunctionDef) and node.name == 'install_workbench_routes')
    assert not moved & {node.name for node in installer.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))}


def test_read_models_own_thread_and_image_handling():
    owner = next(node for node in _module('workbench_stream.py').body
        if isinstance(node, ast.ClassDef) and node.name == 'WorkbenchReadModels')
    assert {'project_for_tag', 'image_attachments', 'list_images', 'download_image',
        'threads', 'turn_stream', 'thread'} <= {node.name for node in owner.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))}


def test_intent_preparation_keeps_its_domain_owner():
    owners = {('auto_confirm.py', 'RememberPipeline'): {'prepare_remember', 'prepare_inspiration', 'execute_favorites'},
        ('do.py', 'DoPipeline'): {'prepare_do', 'prepare_update', 'division', 'change_division',
            'delete_division', 'redo_division', 'decide_lexicon', 'classify_correction_do'},
        ('workbench.py', 'WorkbenchPipeline'): {'prepare_ask', 'continue_answer', 'save_answer_outcome'}}
    for (filename, name), methods in owners.items():
        owner = next((node for node in _module(filename).body
            if isinstance(node, ast.ClassDef) and node.name == name), None)
        assert owner is not None, name
        assert methods <= {node.name for node in owner.body
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))}


def test_workbench_installer_and_module_fit_their_limits():
    source = (V2 / 'workbench.py').read_text(encoding='utf-8')
    installer = next(node for node in ast.parse(source).body
        if isinstance(node, ast.FunctionDef) and node.name == 'install_workbench_routes')
    assert installer.end_lineno - installer.lineno + 1 <= 300
    assert len(source.splitlines()) <= 1500


def test_file_routes_precede_workbench_extension_registration():
    installer = next(node for node in _module('workbench.py').body
        if isinstance(node, ast.FunctionDef) and node.name == 'install_workbench_routes')
    functions = {node.name: index for index, node in enumerate(installer.body)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))}
    registrations = {}
    for index, node in enumerate(installer.body):
        value = node.value if isinstance(node, (ast.Expr, ast.Assign)) else None
        if isinstance(value, ast.Call):
            name = value.func.id if isinstance(value.func, ast.Name) else getattr(value.func, 'attr', '')
            if name in {'install_commands', 'install_share_capture', 'install_route_correction_routes'}:
                registrations[name] = index
    assert set(registrations) == {'install_commands', 'install_share_capture', 'install_route_correction_routes'}
    assert functions['upload'] < functions['list_images'] < functions['download_image']
    assert functions['download_image'] < registrations['install_commands'] < registrations['install_share_capture']
    assert registrations['install_share_capture'] < registrations['install_route_correction_routes'] < functions['create']
