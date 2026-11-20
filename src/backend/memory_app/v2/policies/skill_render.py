import json
import re

from . import register


def v1(*, sources, target, revision, document=None):
    if target not in {'codex', 'claude'} or not sources or type(revision) is not int or revision < 1:
        raise ValueError('invalid_skill_document')
    name = (document['name'] if document is not None else
        'incremind-' + re.sub('[^a-zA-Z0-9]', '', sources[0]['id'])[:8].lower())
    description = '；'.join(' '.join(condition.split()) for source in sources
        for condition in source['conditions'])[:200]
    header = json.dumps({'name': name, 'description': description}, ensure_ascii=False)
    # 两边共用标准字段；目标参数保留在策略契约中供后续版本区分。
    lines = ['---', header, '---', '', '# ' + name, '']
    if document is not None:
        lines.extend(['## 触发条件', document['trigger'], '', '## 执行步骤'])
        lines.extend(str(index) + '. ' + step['text'] for index, step in enumerate(document['steps'], 1))
        lines.extend(['', '## 核验条件', *('- ' + value for value in document['validation']), ''])
    for source in sources:
        lines.extend(['## 认识', source['text'], '', '## 适用条件',
            *('- ' + value for value in source['conditions']), '', '## 来源'])
        for material in source['materials']:
            lines.append('- ' + material['title'] + ' · 收入日期：' + material['received_at'])
        lines.extend(['确认日期：' + source['confirmed_at'], ''])
    lines.extend(['<!-- managed-by: incremind; revision: ' + str(revision) + ' -->', ''])
    return {'name': name, 'content': '\n'.join(lines)}


register('skill_render', '@1')(v1)
