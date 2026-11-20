from pathlib import Path

from backend.memory_app.model_config import ModelConfiguration
from backend.memory_app.workspace import WorkspaceDomains
from backend.recognition import RecognitionService
from core.document_engine import SQLiteDocumentRepository
from core.storage_provider import SQLiteStructuredRecordStore
from tests.memory_app.v2.real_app_fixture import real_group_http


def test_workspace_composition_binds_the_injected_domain_owners(real_group_http):
    from backend.api.bootstrap import ApiContainer

    root, records, http = real_group_http
    state = http.app.state
    domains = state.workspace_domains
    documents = state.recognition_documents
    service = state.recognition_service
    models = state.recognition_models

    assert isinstance(state.container, ApiContainer)
    assert isinstance(domains, WorkspaceDomains)
    assert isinstance(records, SQLiteStructuredRecordStore)
    assert isinstance(documents, SQLiteDocumentRepository)
    assert isinstance(service, RecognitionService)
    assert isinstance(models, ModelConfiguration)
    assert state.recognition_runtime_root == root.resolve(strict=True)
    assert Path(state.container.root_dir).resolve(strict=True) == root
    assert models.root == root
    assert records.database_path == root / '.rebuild-data' / 'structured-records.sqlite3'
    assert state.recognition_records is records
    assert documents.records is records
    assert service.records is records
    assert models.records is records
    assert state.recognition_document_namespace == documents.namespace_id == 'default'
    assert domains.query.records is records
    assert domains.query.documents is documents
    assert domains.query.service is service
    assert domains.query.models is models
    assert domains.items.records is records
    assert domains.intake.items is domains.items
    assert domains.intake.models is models
    assert domains.intake.runtime_root == root
    assert domains.intake.root == domains.review.root == root / 'workspace'
    assert domains.review.documents is documents
    assert domains.review.service is service
