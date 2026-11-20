import json

from backend.recognition import WorkScope
from app_data import seed_library


async def seed_routing(application, root):
    samples = await seed_library(application, root)
    items = application.state.workspace_domains.items
    application.state.recognition_service.propose(scope=WorkScope('local-user', 'default'),
        content='写作前先核对证据。', source_experience_ids=[samples['experience_id']])
    application.state.memory_backup.fail('owned-router-backup', automatic=False)
    processing = items.create('default', 'text', '真实轮询中的原件', '这是隔离样例正文。')
    other = items.create(samples['private_project_id'], 'text', '另一项目真实原件', '这是另一项目的隔离正文。')
    items.update(other['id'], samples['private_project_id'], {'staged'}, status='failed', error='processing_failed')
    samples.update(backup_job_id='owned-router-backup', processing_item_id=processing['id'],
        other_item_id=other['id'])
    (root / 'app-fixture.json').write_text(json.dumps(samples), encoding='utf-8')
    return samples
