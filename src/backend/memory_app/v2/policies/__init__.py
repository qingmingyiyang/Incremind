"""Versioned decision registry with evaluation-local overrides."""
from contextlib import contextmanager
from contextvars import ContextVar
import re
from threading import RLock

ACTIVE = {
    'steer': '@2',
    'watch': '@1',
    'rerank': '@2',
    'vector': '@1',
    'ladder': '@15',
    'retry': '@2',
    'image_read': '@1',
    'organize': '@1',
    'material_analysis': '@1',
    'context_preparation': '@3',
    'place': '@2',
    'extract': '@5',
    'route': '@5',
    'agent_data': '@4',
    'scope': '@2',
    'retrieve': '@9',
    'rank': '@4',
    'angle_route': '@1',
    'project_angle_learning': '@1',
    'strength': '@2',
    'forget': '@1',
    'enough': '@1',
    'compose': '@37',
    'situation_pack': '@1',
    'trigger': '@2',
    'consolidate': '@3',
    'handoff': '@1',
    'reask': '@1',
    'outcome_correction': '@1',
    'review': '@1',
    'elsewhere': '@1',
    'gap': '@1',
    'search': '@2',
    'continuation': '@2',
    'style': '@1',
    'evidence_pick': '@1',
    'link_fetch': '@1',
    'skill_render': '@1',
}

# 显式版本保留既有协议和历史产物的解释规则，独立于 ACTIVE 的切换。
PINNED_VERSIONS = {
    'constraint_scope': {
        'interface': 'constraint_scope', 'version': '@1',
        'modules': ('backend.memory_app.answer_effective',
            'backend.memory_app.v2.automatic_constraint_input',
            'backend.memory_app.v2.project_constraint_input',
            'backend.memory_app.v2.project_constraints',
            'backend.memory_app.v2.shared_project_constraint_input'),
        'reason': '约束输入与答案采用同一版适用范围和提示词协议。',
    },
    'restore_preview': {
        'interface': 'restore_preview', 'version': '@1',
        'modules': ('backend.memory_app.runtime_restore_preview',),
        'reason': '恢复预览读取既有备份的检查规则。',
    },
    'inspiration_schedule': {
        'interface': 'inspiration_schedule', 'version': '@1',
        'modules': ('backend.memory_app.server_inspirations', 'backend.memory_app.v2.automatic_inspirations'),
        'reason': '保留已有灵感日程的计算语义。',
    },
    'compose_sources': {
        'interface': 'compose', 'version': '@34',
        'modules': ('backend.memory_app.v2.answer_evidence',),
        'reason': '日期证据协议使用第 34 版来源格式。',
    },
    'compose_legacy_sources': {
        'interface': 'compose', 'version': '@16',
        'modules': ('backend.memory_app.v2.answer_evidence',),
        'reason': '旧版证据协议继续使用第 16 版来源格式。',
    },
    'compose_first_fact_errors': {
        'interface': 'compose', 'version': '@25',
        'modules': ('backend.memory_app.v2.answer_evidence',),
        'reason': '首轮事实校验保留第 25 版软错误码集合。',
    },
    'compose_review': {
        'interface': 'compose', 'version': '@32',
        'modules': ('backend.memory_app.v2.answer_evidence', 'backend.memory_app.v2.gaps'),
        'reason': '复核队列和语气分句采用同一版产物协议。',
    },
    'compose_evidence_answer': {
        'interface': 'compose', 'version': '@36',
        'modules': ('backend.memory_app.v2.evidence_answer',),
        'reason': '证据答案的渲染参数与第 36 版输出格式配套。',
    },
    'compose_publication': {
        'interface': 'compose', 'version': '@37',
        'modules': ('backend.memory_app.v2.marked_answer',),
        'reason': '未核实答案的发布标记使用第 37 版原因码与文案。',
    },
    'backup_archive': {
        'interface': 'backup_archive', 'version': '@1',
        'modules': ('backend.memory_app.v2.backup_transfers', 'backend.memory_app.v2.shared_backup'),
        'reason': '个人和共享备份使用同一版归档限制。',
    },
    'backup_schedule': {
        'interface': 'backup_schedule', 'version': '@1',
        'modules': ('backend.memory_app.v2.backup_schedule',),
        'reason': '备份计划的设置和周期记录保留首版格式。',
    },
    'inspiration_extraction': {
        'interface': 'extract', 'version': '@7',
        'modules': ('backend.memory_app.v2.inspiration_extraction',),
        'reason': '灵感提炼的结构化输出和重建检查使用第 7 版协议。',
    },
    'transcript_correction': {
        'interface': 'transcript_correction', 'version': '@1',
        'modules': ('backend.memory_app.v2.transcript_correction',),
        'reason': '转写校对的坐标与发布记录保留首版格式。',
    },
    'context_preparation': {
        'interface': 'context_preparation', 'version': '@1',
        'modules': ('backend.memory_app.v2.context_preparation',
            'backend.memory_app.v2.material_analysis_fallback'),
        'reason': '材料准备与兼容路径保留首版分段和容量规则。',
    },
    'external_task_input': {
        'interface': 'external_task_input', 'version': '@1',
        'modules': ('backend.memory_app.v2.external_adapters',),
        'reason': '外部执行器的标准输入格式由现有适配器约定。',
    },
    'proxy_context': {
        'interface': 'proxy_context', 'version': '@1',
        'modules': ('backend.memory_app.v2.external_proxy_handoff',),
        'reason': '代理交接继续使用现有上下文协议。',
    },
    'proxy_record': {
        'interface': 'proxy_record', 'version': '@1',
        'modules': ('backend.memory_app.v2.external_proxy_recording',),
        'reason': '代理记录继续解析首版事件格式。',
    },
    'insight_validity': {
        'interface': 'retrieve', 'version': '@3',
        'modules': ('backend.memory_app.v2.insight_validity',),
        'reason': '认识有效期的检查依赖第 3 版 validity 操作。',
    },
    'material_analysis': {
        'interface': 'material_analysis', 'version': '@1',
        'modules': ('backend.memory_app.v2.material_analysis',),
        'reason': '首版材料解析服务与首版结构化输出模型配套。',
    },
    'native_mcp_auth': {
        'interface': 'native_mcp_auth', 'version': '@1',
        'modules': ('backend.memory_app.v2.native_mcp', 'backend.memory_app.v2.native_mcp_auth',
            'backend.memory_app.v2.native_mcp_human'),
        'reason': '本机 MCP 的验证、人工审批和请求大小共享同一版约束。',
    },
    'stale': {
        'interface': 'stale', 'version': '@1',
        'modules': ('backend.memory_app.v2.outcome_freshness', 'backend.memory_app.v2.shared_task_redo'),
        'reason': '成果更新与共享重做使用同一版变更判定。',
    },
    'outcome_update': {
        'interface': 'outcome_update', 'version': '@1',
        'modules': ('backend.memory_app.v2.outcome_freshness',),
        'reason': '成果更新读取现有当前上下文判定规则。',
    },
    'attachment_context': {
        'interface': 'attachment_context', 'version': '@1',
        'modules': ('backend.memory_app.v2.part_context',),
        'reason': '附件上下文的协议前缀与现有解析器配套。',
    },
    'project_angle_gap': {
        'interface': 'gap', 'version': '@1',
        'modules': ('backend.memory_app.v2.project_angles',),
        'reason': '项目角度关联使用首版 related 操作。',
    },
    'route_correction_plan': {
        'interface': 'route_correction', 'version': '@2',
        'modules': ('backend.memory_app.v2.route_corrections',),
        'reason': '路由纠正的划分校验使用第 2 版协议。',
    },
    'route_correction_examples': {
        'interface': 'route_correction', 'version': '@1',
        'modules': ('backend.memory_app.v2.route_examples',),
        'reason': '路由示例读取首版示例选择规则。',
    },
    'route_agent_data': {
        'interface': 'agent_data', 'version': '@1',
        'modules': ('backend.memory_app.v2.route',),
        'reason': '路由检测保留首版数据指令识别语义。',
    },
    'archive_copy': {
        'interface': 'archive_copy', 'version': '@1',
        'modules': ('backend.memory_app.v2.shared_backup_import',),
        'reason': '共享备份导入使用现有复制与私密继承协议。',
    },
    'handoff_projects': {
        'interface': 'handoff', 'version': '@3',
        'modules': ('backend.memory_app.v2.shared_mcp_context',),
        'reason': '共享项目上下文目录与第 3 版交接格式配套。',
    },
    'handoff_materials': {
        'interface': 'handoff', 'version': '@4',
        'modules': ('backend.memory_app.v2.shared_mcp_materials',),
        'reason': '共享材料交接与第 4 版条目格式配套。',
    },
    'skill_export': {
        'interface': 'skill_export', 'version': '@1',
        'modules': ('backend.memory_app.v2.skill_exports',),
        'reason': '技能来源的资格检查与现有导出草稿协议配套。',
    },
    'steer_consolidation': {
        'interface': 'consolidate', 'version': '@3',
        'modules': ('backend.memory_app.v2.steer_learning', 'backend.memory_app.v2.steer_learning_sources'),
        'reason': '纠偏学习的事件、适用条件与接受规则共享第 3 版协议。',
    },
    'steer_tasks': {
        'interface': 'steer', 'version': '@2',
        'modules': ('backend.memory_app.v2.task_steer',),
        'reason': '任务纠偏依赖第 2 版分工和绑定检查。',
    },
    'route_requires_model': {
        'interface': 'route', 'version': '@3',
        'modules': ('backend.memory_app.v2.workbench',),
        'reason': '工作台入口使用第 3 版模型路由检测。',
    },
    'route_dependency_timeout': {
        'interface': 'route', 'version': '@2',
        'modules': ('backend.memory_app.v2.workbench',),
        'reason': '旧路由策略缺少超时属性时使用既有第 2 版默认值。',
    },
    'steer_ask': {
        'interface': 'steer', 'version': '@1',
        'modules': ('backend.memory_app.v2.workbench',),
        'reason': '工作台提问入口保留首版纠偏处理。',
    },
}

# 这些接口由配套协议显式选版，禁止从 ACTIVE 隐式选择。
EXPLICIT_ONLY = {
    'archive_copy', 'attachment_context', 'backup_archive', 'backup_schedule',
    'constraint_scope', 'external_task_input', 'external_task_output',
    'inspiration_schedule', 'native_mcp_auth', 'nudge', 'outcome_update',
    'proxy_context', 'proxy_record', 'remind', 'restore_preview',
    'route_correction', 'shared_consolidation', 'skill_author', 'skill_export',
    'stale', 'transcript_correction',
}
_REGISTRY = {}
_LOCK = RLock()
_OVERRIDES = ContextVar('memory_policy_overrides', default={})
_NAME = re.compile(r'^[a-z][a-z0-9_]*$')
_VERSION = re.compile(r'^@[1-9][0-9]*$')


def _version(value):
    if isinstance(value, str) and value.isascii() and value.isdigit():
        value = '@' + value
    if not isinstance(value, str) or not _VERSION.fullmatch(value):
        raise ValueError('invalid_policy_version')
    return value


def register(interface, version):
    """Register once; replacement requires a new version, never mutation."""
    if not isinstance(interface, str) or not _NAME.fullmatch(interface):
        raise ValueError('invalid_policy_interface')
    selected = _version(version)

    def install(implementation):
        if not callable(implementation):
            raise ValueError('invalid_policy_implementation')
        with _LOCK:
            versions = _REGISTRY.setdefault(interface, {})
            if selected in versions:
                raise ValueError('policy_already_registered')
            versions[selected] = implementation
        return implementation
    return install


def _selected_version(interface):
    selected = _OVERRIDES.get().get(interface, ACTIVE.get(interface))
    if selected is None:
        raise ValueError('unknown_policy_interface')
    selected = _version(selected)
    if selected not in _REGISTRY.get(interface, {}):
        raise ValueError('unknown_policy_version')
    return selected


def version(interface):
    return _selected_version(interface)


def get(interface, *, version=None):
    selected = _version(version) if version is not None else _selected_version(interface)
    try:
        return _REGISTRY[interface][selected]
    except (KeyError, TypeError) as error:
        raise ValueError('unknown_policy_version') from error


@contextmanager
def override(**selections):
    # Resolve the whole batch before setting a context so bad input is atomic.
    selections = {name: _version(value) for name, value in selections.items()}
    for name, selected in selections.items():
        get(name, version=selected)
    token = _OVERRIDES.set({**_OVERRIDES.get(), **selections})
    try:
        yield
    finally:
        _OVERRIDES.reset(token)


def parse_overrides(options):
    """Parse repeated CLI selections; the last selection of an interface wins."""
    selections = {}
    for option in options or ():
        name, separator, selected = option.partition('=')
        if not separator or not name or not selected:
            raise ValueError('policy must be INTERFACE=VERSION')
        get(name, version=selected)
        selections[name] = _version(selected)
    return selections


# Static imports of pure policy modules keep the complete registry available
# without importing a store, application, model gateway, or service instance.
from . import organize, place, extract, route, scope, retrieve, rank, strength, forget, enough, compose, trigger, consolidate, image_read, handoff, retry
from . import extract_comments
from . import extract_material
from . import extract_inspiration
from . import material_analysis
from . import material_analysis_fallback, context_preparation
from . import material_analysis_nullable
from . import material_analysis_dialogue, material_angles, material_topics
from . import situation_pack
from . import outcome_correction
from . import agent_data
from . import transcript_correction
from . import angle_route
from . import project_angle_learning
register('transcript_correction', '@1')(transcript_correction.v1)
register('angle_route', '@1')(angle_route.v1)
register('project_angle_learning', '@1')(project_angle_learning.v1)

for _module in (organize, place, extract, route, scope, retrieve, rank, strength,
                forget, enough, compose, trigger, consolidate, image_read, handoff):
    register(_module.__name__.rsplit('.', 1)[-1], '@1')(_module.v1)

register('scope', '@2')(scope.v2)
from . import strength_v2
register('strength', '@2')(strength_v2.v2)
register('route', '@2')(route.v2)
register('route', '@3')(route.v3)
register('route', '@4')(route.v4)
register('route', '@5')(route.v5)
from . import route_correction
register('route_correction', '@1')(route_correction.v1)
register('route_correction', '@2')(route_correction.v2)
register('organize', '@2')(organize.v1)
register('material_analysis', '@1')(material_analysis.v1)
register('material_analysis', '@2')(material_analysis_fallback.v2)
register('material_analysis', '@3')(material_analysis_nullable.v3)
register('material_analysis', '@4')(material_analysis_dialogue.v4)
register('material_analysis', '@5')(material_analysis_dialogue.v5)
register('material_analysis', '@6')(material_angles.v6)
register('material_analysis', '@7')(material_topics.v7)
register('situation_pack', '@1')(situation_pack.v1)
register('context_preparation', '@1')(context_preparation.v1)
register('context_preparation', '@2')(context_preparation.v2)
register('context_preparation', '@3')(context_preparation.v3)
register('rank', '@2')(rank.v2)
register('rank', '@3')(rank.v3)
register('handoff', '@2')(handoff.v2)
register('handoff', '@3')(handoff.v3)
register('handoff', '@4')(handoff.v4)
register('extract', '@2')(extract.v2)
register('extract', '@3')(extract_comments.v3)
register('extract', '@4')(extract_comments.v4)
register('extract', '@5')(extract_comments.v5)
register('extract', '@6')(extract_material.v6)
register('extract', '@7')(extract_inspiration.v7)
register('extract', '@8')(extract_material.v8)
register('trigger', '@2')(trigger.v2)
register('consolidate', '@2')(consolidate.v2)
from . import consolidate_steer
register('consolidate', '@3')(consolidate_steer.v3)
register('retry', '@1')(retry.decide)
register('retry', '@2')(retry.v2)
register('retry', '@3')(retry.v3)

from . import inspiration_schedule
register('inspiration_schedule', '@1')(inspiration_schedule.v1)
from . import shared_consolidation
register('shared_consolidation', '@1')(shared_consolidation.v1)

from . import reask
register('reask', '@1')(reask.v1)
register('outcome_correction', '@1')(outcome_correction.v1)

from . import review
register('review', '@1')(review.v1)
from . import elsewhere
register('elsewhere', '@1')(elsewhere.v1)

from . import gap
register('gap', '@1')(gap.v1)

from . import search
register('search', '@1')(search.v1)
register('search', '@2')(search.v2)
register('place', '@2')(place.v2)

from . import continuation, style
register('continuation', '@1')(continuation.v1)
register('continuation', '@2')(continuation.v2)
register('style', '@1')(style.v1)

from . import nudge
register('remind', '@1')(nudge.remind_v1)
register('nudge', '@1')(nudge.v1)
register('nudge', '@2')(nudge.v2)

from . import external_task_input
register('external_task_input', '@1')(external_task_input.v1)

from . import external_task_output
register('external_task_output', '@1')(external_task_output.v1)

from . import attachment_context
register('attachment_context', '@1')(attachment_context.v1)

from . import proxy_context
register('proxy_context', '@1')(proxy_context.v1)

from . import proxy_record
register('proxy_record', '@1')(proxy_record.v1)

from . import skill_export
from . import skill_author
from . import skill_render

from . import vector
register('vector', '@1')(vector.v1)

from . import ladder
register('ladder', '@1')(ladder.v1)
register('ladder', '@2')(ladder.v2)
register('ladder', '@3')(ladder.v3)
register('ladder', '@4')(ladder.v4)

from . import rerank
register('rerank', '@1')(rerank.v1)

from . import evidence_pick
register('evidence_pick', '@1')(evidence_pick.v1)

from . import steer, stale, outcome_update
register('steer', '@1')(steer.v1)
register('steer', '@2')(steer.v2)
register('stale', '@1')(stale.v1)
register('outcome_update', '@1')(outcome_update.v1)

from . import watch
register('watch', '@1')(watch.v1)

from . import constraint_scope
register('constraint_scope', '@1')(constraint_scope.v1)

from . import backup_schedule, backup_archive
register('backup_schedule', '@1')(backup_schedule.v1)
register('backup_archive', '@1')(backup_archive.v1)

from . import native_mcp_auth_v1
register('native_mcp_auth', '@1')(native_mcp_auth_v1.native_mcp_auth)

from . import restore_preview
register('restore_preview', '@1')(restore_preview.v1)

from . import archive_copy
register('archive_copy', '@1')(archive_copy.v1)

from . import link_fetch
register('link_fetch', '@1')(link_fetch.v1)
