"""版本化 CLI 启动请求；LaunchPlan 不是外发授权或沙箱证明。"""
from dataclasses import dataclass, field
import json
from pathlib import Path
import re
import ipaddress
from collections.abc import Mapping
from urllib.parse import urlsplit

from .external_workspace import validate_memory_mcp_config
from .policies import PINNED_VERSIONS, get


CODEX_NETWORK_ENV = ('HTTP_PROXY', 'HTTPS_PROXY', 'ALL_PROXY', 'NO_PROXY',
    'http_proxy', 'https_proxy', 'all_proxy', 'no_proxy', 'SSL_CERT_FILE', 'SSL_CERT_DIR', 'CODEX_CA_CERTIFICATE')


@dataclass(frozen=True)
class LaunchPlan:
    """运行器仍须核验版本探测、配置闭包、目录权限和实际 OS 隔离。"""
    executor: str
    adapter_version: str
    cli_version: str
    preset: str
    requested_commands: str
    command: tuple[str, ...]
    cwd: Path
    input_text: str = field(repr=False)
    environment_aliases: tuple[tuple[str, str], ...] = ()
    material_directory: Path | None = None
    input_policy: str | None = None
    stdin_text: str = field(default='', repr=False)
    public_environment: tuple[tuple[str, str], ...] = ()
    codex_api: tuple[tuple[str, str], ...] = ()


def _json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'))


def _path(value):
    return (isinstance(value, Path) and value.is_absolute() and '..' not in value.parts
        and '\x00' not in str(value))


def validate_codex_api(value):
    """可信宿主只选择官方 Terra，或同机原应用的透明代理。"""
    if not isinstance(value, Mapping) or set(value) != {'model', 'base_url'}:
        raise ValueError('external_adapter_model_invalid')
    if value['model'] != 'gpt-6.1-terra' or not isinstance(value['base_url'], str):
        raise ValueError('external_adapter_model_invalid')
    try:
        url = urlsplit(value['base_url'])
        port = url.port
        official = (url.scheme == 'https' and url.hostname == 'api.openai.com'
            and port in {None, 443} and url.path.rstrip('/') == '/v1')
        local = (url.scheme in {'http', 'https'} and ipaddress.ip_address(url.hostname).is_loopback
            and url.path.rstrip('/') == '/api/v2/external-agent/proxy/codex/v1') if not official else False
        if (not (official or local) or url.username or url.password or url.query or url.fragment
                or any(ord(char) <= 32 or ord(char) == 127 for char in value['base_url'])):
            raise ValueError
    except (ValueError, TypeError):
        raise ValueError('external_adapter_model_invalid') from None
    return {'model': value['model'], 'base_url': value['base_url'].rstrip('/')}


def build_launch_plan(executor, *, cli_version, executable, cwd, task, mcp_config,
        preset='workspace', commands='disabled', memory_endpoint=None, material_directory=None, codex_api=None):
    """仅构造固定 argv；任务进入 stdin，完整环境和权限准入留在 host。"""
    if (not isinstance(executor, str) or executor not in {'codex', 'claude-code', 'deepseek-harness'}
            or not _path(executable) or executable.suffix.lower() in {'.ps1','.cmd','.bat','.sh','.py','.js'}
            or not _path(cwd) or not isinstance(task, str) or not task.strip()
            or not isinstance(preset, str) or preset not in {'research','workspace','folder'}
            or not isinstance(commands, str) or commands not in {'disabled','sandboxed','explicit'}):
        raise ValueError('external_adapter_request_invalid')
    if executor == 'deepseek-harness' and (preset != 'workspace' or commands != 'disabled'):
        raise ValueError('external_adapter_commands_invalid')
    if preset == 'research' and commands != 'disabled':
        raise ValueError('external_adapter_commands_invalid')
    stdin_text, input_policy = task, None
    if material_directory is not None:
        if (preset != 'folder' or not _path(material_directory)
                or material_directory.parent != cwd / 'agent_workspaces'):
            raise ValueError('external_adapter_request_invalid')
        stdin_text = get('external_task_input', version=PINNED_VERSIONS['external_task_input']['version'])(task,
            material_directory.relative_to(cwd).as_posix())
        input_policy = 'external_task_input@1'
    version = re.fullmatch(r'([0-9]{1,10})\.([0-9]{1,10})\.([0-9]{1,10})', cli_version) if isinstance(cli_version, str) else None
    if ((executor != 'deepseek-harness' and version is None)
            or (executor == 'deepseek-harness' and cli_version != '0.1.5-rc.1') or (executor == 'codex' and cli_version != '0.156.1')
            or (executor == 'claude-code' and (version.group(1, 2) != ('2', '1')
                or int(version.group(3)) < 257))):
        raise ValueError('external_adapter_version_unsupported')
    # 复用任务目录 owner 的唯一 MCP 白名单，不在适配器复制来源校验。
    encoded = validate_memory_mcp_config(mcp_config, memory_endpoint=memory_endpoint)
    server = json.loads(encoded)['mcpServers']['chriptmas-memory']
    aliases = tuple(sorted((key, value[2:-1]) for key, value in server.get('env', {}).items()
        if key != 'CHRIPTMAS_MCP_BACKEND_URL'))
    public_environment = tuple((key, value) for key, value in server.get('env', {}).items()
        if key == 'CHRIPTMAS_MCP_BACKEND_URL')
    enabled = commands != 'disabled'
    if codex_api is not None:
        if executor != 'codex':
            raise ValueError('external_adapter_model_invalid')
        codex_api = validate_codex_api(codex_api)
    if executor == 'codex':
        config = [('approval_policy', 'never'), ('web_search', 'live'), ('notify', []),
            ('project_doc_max_bytes', 0),
            ('features.shell_tool', enabled), ('features.unified_exec', enabled)]
        if codex_api is not None:
            config.extend([('model', codex_api['model']), ('model_provider', 'chriptmas-managed'),
                ('cli_auth_credentials_store', 'ephemeral')])
            provider = {'name': 'Chriptmas managed API', 'base_url': codex_api['base_url'],
                'wire_api': 'responses', 'env_key': 'CODEX_API_KEY', 'requires_openai_auth': False,
                'supports_websockets': False, 'request_max_retries': 0, 'stream_max_retries': 0}
            config.extend(('model_providers.chriptmas-managed.' + key, value) for key, value in provider.items())
        config.extend(('features.' + feature, False) for feature in
            ('hooks','plugins','apps','multi_agent','shell_snapshot',
                'skill_mcp_dependency_install','code_mode_host'))
        if 'command' in server:
            mcp = {'command':server['command'], 'args':server['args'],
                'env_vars':[key for key, _ in (*aliases, *public_environment)]}
            # Codex 还会自动继承自定义 CA；逐项空覆盖使模型网络配置留在主进程。
            config.extend(('mcp_servers.chriptmas-memory.env.' + key, '')
                for key in ('CODEX_API_KEY', 'OPENAI_API_KEY', 'ANTHROPIC_API_KEY', 'DEEPSEEK_API_KEY', *CODEX_NETWORK_ENV))
        else:
            reference = server['headers']['Authorization'][7:]
            mcp = {'url':server['url'], 'bearer_token_env_var':reference[2:-1]}
        config.extend(('mcp_servers.chriptmas-memory.' + key, value) for key, value in mcp.items())
        command = [str(executable), 'exec', '--json', '--ephemeral', '--ignore-user-config',
            '--ignore-rules', '--strict-config', '--skip-git-repo-check', '-C', str(cwd),
            '--sandbox', 'read-only' if preset == 'research' else 'workspace-write']
        for key, value in config:
            command.extend(('-c', key + '=' + _json(value)))
        command.append('-')
    elif executor == 'deepseek-harness':
        command = [str(executable), '--profile', 'chriptmas-task']
    else:
        tools = ['Read','Glob','Grep','WebSearch']
        if preset != 'research':
            tools.extend(('Edit','Write'))
        if enabled:
            tools.append('Bash')
        denied = ['PowerShell','Monitor','NotebookEdit','Agent','Task','WebFetch']
        if not enabled:
            denied.insert(0, 'Bash')
        settings = {'disableAllHooks':True,
            'permissions':{'blockReadsOutsideWorkingDirectories':True}}
        allowed = tools + ['mcp__chriptmas-memory__' + name for name in
            ('projects','recall','methods','read','remember','propose_insight','report_use')]
        if 'command' in server:
            # 固定覆盖模型凭据，配合 subprocess scrub 防止 MCP 子进程继承。
            server.setdefault('env', {}).update({key: '' for key in
                ('CODEX_API_KEY', 'OPENAI_API_KEY', 'ANTHROPIC_API_KEY', 'DEEPSEEK_API_KEY')})
            encoded = _json({'mcpServers': {'chriptmas-memory': server}}).encode('utf-8')
        # --restricted 保留 managed 设置；host 必须额外拒绝未受控 managed 能力。
        command = [str(executable), '-p', '--restricted', '--no-session-persistence',
            '--no-chrome', '--output-format', 'stream-json',
            '--input-format', 'text', '--verbose', '--include-partial-messages',
            '--permission-mode', 'dontAsk', '--tools', ','.join(tools),
            '--allowedTools', ','.join(allowed), '--disallowedTools', ','.join(denied),
            '--strict-mcp-config', '--mcp-config', encoded.decode('utf-8'),
            '--settings', _json(settings)]
    return LaunchPlan(executor, executor + '@1', cli_version, preset, commands,
        tuple(command), cwd, task, aliases, material_directory, input_policy, stdin_text, public_environment,
        tuple(sorted(codex_api.items())) if codex_api is not None else ())
