import json

from backend.memory_app.workspace_generation import _draft
from backend.memory_app.document_recognition import ensure_document_experience
from backend.memory_app.v2.projects import create_named_project


async def seed_library(application, root):
    workspace = application.state.workspace_domains
    documents = application.state.recognition_documents
    service = application.state.recognition_service
    source = '界面验收使用独立资料，核对证据后写提纲。'

    def draft(title):
        return _draft({'title': title, 'summary': source, 'topics': [], 'facts': [], 'todos': [],
            'uncertainties': [], 'people': [], 'dates': [], 'suggestions': []}, source)

    async def document(project_id, title, markdown):
        item = workspace.items.create(project_id, 'text', title, source)
        ready = workspace.items.update(item['id'], project_id, {'staged'}, status='ready', draft=draft(title))
        saved = await workspace.review.confirm(item['id'], {'project_id': project_id, 'expected_revision': ready['revision']})
        current = documents.read(saved['document_id'])
        documents.save_user_edit(saved['document_id'], expected_revision=current['revision'], markdown=markdown)
        evidence, _ = ensure_document_experience(documents, service, project_id, saved['document_id'])
        return saved['document_id'], evidence

    document_id, experience_id = await document('default', '界面验收整理稿', '# 界面验收整理稿\n\n## 待办\n- 写提纲\n')
    private_project = create_named_project(application.state.recognition_records, '继承私密样例项目')
    inherited_document, inherited_experience = await document(private_project, '继承样例整理稿', '# 继承样例整理稿\n\n## 事实\n- 核对证据\n')
    failed = workspace.items.create('default', 'text', '界面验收失败原件', source)
    workspace.items.update(failed['id'], 'default', {'staged'}, status='failed', error='processing_failed')
    pending = workspace.items.create('default', 'text', '界面验收待核对原件', source)
    workspace.items.update(pending['id'], 'default', {'staged'}, status='ready', draft=draft(pending['title']))
    result = {'kind': 'owned-domain-samples', 'model_calls': 0, 'document_id': document_id,
        'experience_id': experience_id, 'private_project_id': private_project,
        'inherited_document_id': inherited_document, 'inherited_experience_id': inherited_experience,
        'experience_revision': application.state.recognition_records.read('recognition_experiences', experience_id).revision,
        'failed_item_id': failed['id'], 'ready_item_id': pending['id']}
    (root / 'app-fixture.json').write_text(json.dumps(result), encoding='utf-8')
    return result
